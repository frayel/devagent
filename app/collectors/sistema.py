"""Estado do fluxo de desenvolvimento e do deploy, para a página /sistema (spec 082).

Lê o GitHub (workflows, PRs, issues, commits) e a API do Render num laço em
segundo plano e guarda o resultado em memória. A página só lê esse retrato: visita nenhuma dispara requisição (PRODUTO.md, seção 5).

Variáveis de ambiente, todas opcionais:
    GITHUB_TOKEN        token só de leitura; sem ele o GitHub limita a 60
                        consultas por hora e o retrato é refeito a cada 20 min
    RENDER_API_KEY      liga a leitura do último deploy no Render
    RENDER_SERVICE_ID   id do serviço; o Render já define esta variável
    RENDER_GIT_COMMIT   commit em produção; o Render já define esta variável
    MONITOR_SISTEMA     0 desliga o laço
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import subprocess
import tomllib
from datetime import datetime, timezone, date
from app.banco import ler_snapshot, gravar_snapshot
from pathlib import Path
from typing import Any

import httpx

from app.collectors.utils import USER_AGENT, _enforce_rate_limit

logger = logging.getLogger(__name__)

RAIZ = Path(__file__).resolve().parent.parent.parent
GITHUB = "https://api.github.com"
RENDER = "https://api.render.com/v1"
TIMEOUT = 10.0
INTERVALO_COM_TOKEN = 5 * 60
INTERVALO_SEM_TOKEN = 20 * 60

CRON = re.compile(r"""^\s*-\s*cron:\s*["']([^"']+)["']""", re.MULTILINE)
NOME = re.compile(r"""^name:\s*["']?(.+?)["']?\s*$""", re.MULTILINE)

# Último retrato. Cada parte é None até a primeira leitura bem-sucedida; o
# erro da parte fica em <parte>_erro.
retrato: dict[str, Any] = {
    "atualizado_em": None,
    "github": None,
    "github_erro": None,
    "render": None,
    "render_erro": None,
}


class SemRepositorio(Exception):
    pass


def monitor_ligado() -> bool:
    if "PYTEST_CURRENT_TEST" in os.environ:
        return False
    return os.environ.get("MONITOR_SISTEMA", "1") not in {"0", "false", "False"}


def repositorio() -> str:
    """owner/nome do repositório, de devagent.toml (GITHUB_REPOSITORY tem precedência)."""
    do_ambiente = os.environ.get("GITHUB_REPOSITORY", "").strip()
    if do_ambiente:
        return do_ambiente
    try:
        with open(RAIZ / "devagent.toml", "rb") as f:
            return str(tomllib.load(f)["projeto"]["repositorio"])
    except (OSError, KeyError, tomllib.TOMLDecodeError) as e:
        raise SemRepositorio("repositório não encontrado em devagent.toml") from e


def commit_em_producao() -> str | None:
    """O Render define RENDER_GIT_COMMIT; fora dele, o HEAD do checkout local."""
    sha = os.environ.get("RENDER_GIT_COMMIT", "").strip()
    if sha:
        return sha
    try:
        saida = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=RAIZ,
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return saida.stdout.strip() or None


def workflows_do_repositorio(raiz: Path = RAIZ) -> list[dict[str, Any]]:
    """Workflows versionados: arquivo, nome e agendamentos cron."""
    saida = []
    for arquivo in sorted((raiz / ".github" / "workflows").glob("*.y*ml")):
        texto = arquivo.read_text(encoding="utf-8")
        nome = NOME.search(texto)
        saida.append(
            {
                "arquivo": arquivo.name,
                "caminho": f".github/workflows/{arquivo.name}",
                "nome": nome.group(1) if nome else arquivo.stem,
                "crons": CRON.findall(texto),
            }
        )
    return saida


# --------------------------------------------------------------------------
# GitHub
# --------------------------------------------------------------------------


# O repositório é público: issue ou PR de estranho não entra na página de saúde,
# que o agente lê no primeiro comando de cada sessão (devagent/confianca.py).
_ASSOCIACOES_CONFIAVEIS = frozenset({"OWNER", "MEMBER", "COLLABORATOR"})


def _de_quem_manda(item: dict[str, Any]) -> bool:
    if str(item.get("author_association") or "").upper() in _ASSOCIACOES_CONFIAVEIS:
        return True
    return (item.get("user") or {}).get("type") == "Bot"


def _get_github(client: httpx.Client, caminho: str) -> Any:
    _enforce_rate_limit("api.github.com")
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": USER_AGENT,
        "X-GitHub-Api-Version": "2022-11-28",
    }
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    resposta = client.get(f"{GITHUB}{caminho}", headers=headers, timeout=TIMEOUT)
    restante = resposta.headers.get("x-ratelimit-remaining")
    if restante is not None:
        _limite["restante"] = int(restante)
        _limite["total"] = int(resposta.headers.get("x-ratelimit-limit", "0"))
    if resposta.status_code in (403, 429) and restante == "0":
        raise RuntimeError("limite da API do GitHub esgotado")
    resposta.raise_for_status()
    return resposta.json()


_limite: dict[str, int] = {}


def _primeira_linha(texto: str | None) -> str:
    linhas = (texto or "").strip().splitlines()
    return linhas[0] if linhas else ""


def _run(r: dict[str, Any]) -> dict[str, Any]:
    return {
        "nome": r.get("name"),
        "caminho": r.get("path", "").split("@")[0],
        "evento": r.get("event"),
        "status": r.get("status"),
        "conclusao": r.get("conclusion"),
        "criado_em": r.get("created_at"),
        "url": r.get("html_url"),
        "branch": r.get("head_branch"),
        # Quem disparou: `github-actions[bot]` é outro workflow (o deploy-check
        # dispara a auditoria depois de cada deploy), não uma pessoa.
        "ator": ((r.get("triggering_actor") or r.get("actor")) or {}).get("login"),
    }


def ler_github(client: httpx.Client) -> dict[str, Any]:
    repo = repositorio()
    workflows = workflows_do_repositorio()
    runs = [
        _run(r)
        for r in _get_github(client, f"/repos/{repo}/actions/runs?per_page=100")[
            "workflow_runs"
        ]
    ]
    vistos = {r["caminho"] for r in runs}

    ultimo_agendado: dict[str, dict[str, Any] | None] = {}
    for wf in workflows:
        base = f"/repos/{repo}/actions/workflows/{wf['arquivo']}/runs?per_page=1"
        if wf["caminho"] not in vistos:
            achados = _get_github(client, base)["workflow_runs"]
            runs += [_run(r) for r in achados]
        if wf["crons"]:
            achados = _get_github(client, base + "&event=schedule")["workflow_runs"]
            ultimo_agendado[wf["caminho"]] = _run(achados[0]) if achados else None

    prs = [
        {
            "numero": p["number"],
            "titulo": p["title"],
            "criado_em": p["created_at"],
            "url": p["html_url"],
            "autor": (p.get("user") or {}).get("login"),
            "rascunho": p.get("draft", False),
        }
        for p in _get_github(client, f"/repos/{repo}/pulls?state=open&per_page=50")
        if _de_quem_manda(p)
    ]
    issues = [
        {
            "numero": i["number"],
            "titulo": i["title"],
            "criado_em": i["created_at"],
            "url": i["html_url"],
            "labels": [lb["name"] for lb in i.get("labels", [])],
        }
        for i in _get_github(client, f"/repos/{repo}/issues?state=open&per_page=100")
        if "pull_request" not in i and _de_quem_manda(i)
    ]
    head = _get_github(client, f"/repos/{repo}/commits/main")
    main = {
        "sha": head["sha"],
        "data": head["commit"]["committer"]["date"],
        "mensagem": _primeira_linha(head["commit"]["message"]),
        "url": head.get("html_url"),
    }

    producao: dict[str, Any] | None = None
    sha = commit_em_producao()
    if sha:
        if sha == main["sha"]:
            producao = {**main, "atras": 0}
        else:
            comp = _get_github(client, f"/repos/{repo}/compare/{sha}...main")
            base_commit = comp.get("base_commit") or {}
            dados = base_commit.get("commit") or {}
            producao = {
                "sha": sha,
                "data": (dados.get("committer") or {}).get("date"),
                "mensagem": _primeira_linha(dados.get("message")),
                "url": base_commit.get("html_url"),
                "atras": int(comp.get("ahead_by", 0)),
            }

    return {
        "repositorio": repo,
        "workflows": workflows,
        "runs": runs,
        "ultimo_agendado": ultimo_agendado,
        "prs": prs,
        "issues": issues,
        "main": main,
        "producao": producao,
        "limite": dict(_limite),
        "com_token": bool(os.environ.get("GITHUB_TOKEN", "").strip()),
    }


# --------------------------------------------------------------------------
# Render
# --------------------------------------------------------------------------


def ler_render(client: httpx.Client) -> dict[str, Any] | None:
    chave = os.environ.get("RENDER_API_KEY", "").strip()
    servico = os.environ.get("RENDER_SERVICE_ID", "").strip()
    if not (chave and servico):
        return None
    _enforce_rate_limit("api.render.com")
    resposta = client.get(
        f"{RENDER}/services/{servico}/deploys?limit=1",
        headers={"Authorization": f"Bearer {chave}", "Accept": "application/json"},
        timeout=TIMEOUT,
    )
    resposta.raise_for_status()
    itens = resposta.json()
    if not itens:
        return {"deploy": None}
    d = itens[0].get("deploy", itens[0])
    commit = d.get("commit") or {}
    return {
        "deploy": {
            "status": d.get("status"),
            "criado_em": d.get("createdAt"),
            "terminado_em": d.get("finishedAt"),
            "sha": commit.get("id"),
            "mensagem": _primeira_linha(commit.get("message")),
        }
    }


# --------------------------------------------------------------------------
# Laço
# --------------------------------------------------------------------------


def _erro(e: Exception) -> str:
    if isinstance(e, httpx.HTTPStatusError):
        return f"HTTP {e.response.status_code}"
    return str(e)[:200] or type(e).__name__


_alertas_desde: dict[str, str] = {}


def inicializar_alertas():
    global _alertas_desde
    try:
        payload = ler_snapshot("sistema_alertas")
        if payload and isinstance(payload, dict):
            _alertas_desde = payload
    except Exception as e:
        logger.error(f"Erro ao ler snapshots de alertas: {e}")


inicializar_alertas()


# Grupos que o monitor enxerga com dados reais (GitHub). Os outros dependem do
# estado desta instância (banco, coleta, integrações) e são acompanhados por
# estado_do_sistema(): o monitor os montava com dados vazios, marcava todas as
# integrações como inativas e o "desde" de 09/11 ficou preso nelas.
GRUPOS_DO_MONITOR = frozenset({"Fluxo de desenvolvimento", "Workflows do GitHub"})


def atualizar_alertas(itens: list, grupos: frozenset[str] | set[str] | None = None):
    """Atualiza desde quando cada item está em alerta.

    Com `grupos`, só os itens desses grupos são reavaliados; as entradas dos
    outros grupos ficam como estão.
    """
    global _alertas_desde
    agora = datetime.now(timezone.utc).isoformat()
    novos_alertas = {
        chave: desde
        for chave, desde in _alertas_desde.items()
        if grupos is not None and chave.split("/", 1)[0] not in grupos
    }
    for g in itens:
        if grupos is not None and g["titulo"] not in grupos:
            continue
        for i in g.get("itens", []):
            if i.get("nivel") in ("atencao", "problema", "inativo"):
                chave = f"{g['titulo']}/{i['nome']}"
                if chave in _alertas_desde:
                    novos_alertas[chave] = _alertas_desde[chave]
                else:
                    novos_alertas[chave] = agora

    mudou = _alertas_desde != novos_alertas
    _alertas_desde = novos_alertas
    if mudou:
        try:
            gravar_snapshot(
                "sistema_alertas", date.today(), "ativo", "sistema", _alertas_desde
            )
        except Exception as e:
            logger.error(f"Erro ao gravar snapshots de alertas: {e}")


def atualizar(client: httpx.Client | None = None) -> None:
    """Refaz o retrato. Falha de uma parte não apaga o retrato anterior dela."""
    proprio = client is None
    client = client or httpx.Client()
    try:
        for parte, leitor in (
            ("github", ler_github),
            ("render", ler_render),
        ):
            try:
                retrato[parte] = leitor(client)
                retrato[f"{parte}_erro"] = None
            except Exception as e:  # noqa: BLE001 - a página mostra o erro
                logger.warning("Monitor do sistema: %s falhou (%s)", parte, _erro(e))
                retrato[f"{parte}_erro"] = _erro(e)
        retrato["atualizado_em"] = datetime.now(timezone.utc).isoformat()
        from app.services.sistema import montar

        try:
            res = montar(
                agora=datetime.now(timezone.utc),
                inicio=datetime.now(timezone.utc),
                remoto=retrato,
                sha_local=None,
                banco={"tipo": "sqlite"},
                coleta_ligada=False,
                estado_coleta={},
                intervalo_coleta=datetime.now() - datetime.now(),
                vazios={},
                horas_vazios=0,
                tempos={},
                historico_pregoes=[],
                fontes={},
                pausa_mt5=None,
                prontas=[],
                monitor_ligado=False,
            )
            atualizar_alertas(res.get("grupos", []), GRUPOS_DO_MONITOR)
        except Exception as e:
            logger.error(f"Erro ao atualizar alertas_desde no monitor: {e}")
        retrato["_alertas_desde"] = _alertas_desde
    finally:
        if proprio:
            client.close()


def intervalo() -> int:
    if os.environ.get("GITHUB_TOKEN", "").strip():
        return INTERVALO_COM_TOKEN
    return INTERVALO_SEM_TOKEN


async def laco_do_monitor() -> None:
    while True:
        await asyncio.to_thread(atualizar)
        await asyncio.sleep(intervalo())
