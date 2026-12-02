"""Página de sistema (spec 082): níveis, cron, registro das fontes e rotas."""

from datetime import datetime, timedelta, timezone

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from app.collectors import registro_fontes
from app.collectors import sistema as monitor
from app.collectors.utils import fetch_with_retry
from app.main import app as fastapi_app
from app.services import sistema as s
from app.services.cron import Cron

AGORA = datetime(2026, 10, 19, 15, 0, tzinfo=timezone.utc)  # segunda, 12h BRT
client = TestClient(fastapi_app)


def iso(delta: timedelta) -> str:
    return (AGORA - delta).isoformat().replace("+00:00", "Z")


@pytest.fixture(autouse=True)
def _limpo(monkeypatch):
    registro_fontes.limpar()
    for chave in list(monitor.retrato):
        monitor.retrato[chave] = None
    monkeypatch.setattr(monitor, "_enforce_rate_limit", lambda _d: None)
    yield
    registro_fontes.limpar()


# --------------------------------------------------------------------------
# Cron
# --------------------------------------------------------------------------


def test_cron_do_pregao_dispara_nos_minutos_e_horas_certos():
    cron = Cron("7,37 13-21 * * 1-5")
    disparos = cron.disparos(
        datetime(2026, 10, 19, 12, 0, tzinfo=timezone.utc),
        datetime(2026, 10, 19, 14, 0, tzinfo=timezone.utc),
    )
    assert [d.strftime("%H:%M") for d in disparos] == ["13:07", "13:37"]


def test_cron_dia_da_semana_respeita_domingo_como_0_e_7():
    sabado = datetime(2026, 10, 17, 14, 41, tzinfo=timezone.utc)
    domingo = datetime(2026, 10, 18, 14, 41, tzinfo=timezone.utc)
    segunda = datetime(2026, 10, 19, 14, 41, tzinfo=timezone.utc)
    fim_de_semana = Cron("41 14 * * 0,6")
    assert fim_de_semana.casa(sabado) and fim_de_semana.casa(domingo)
    assert not fim_de_semana.casa(segunda)
    assert Cron("41 14 * * 7").casa(domingo)


def test_cron_com_passo_e_invalido():
    assert Cron("17 */6 * * *").casa(datetime(2026, 1, 1, 18, 17))
    assert not Cron("17 */6 * * *").casa(datetime(2026, 1, 1, 19, 17))
    with pytest.raises(ValueError):
        Cron("61 * * * *")
    with pytest.raises(ValueError):
        Cron("* * *")


def test_disparos_perdidos_desconta_a_hora_de_folga():
    crons = ["53 * * * *"]
    agendado = {"criado_em": iso(timedelta(hours=4, minutes=30))}  # 10:30 UTC
    # Esperados 10:53, 11:53, 12:53, 13:53; 14:53 ainda está na folga de 1 h.
    assert s.disparos_perdidos(crons, agendado, AGORA) == 4
    recente = {"criado_em": iso(timedelta(minutes=50))}
    assert s.disparos_perdidos(crons, recente, AGORA) == 0


def test_workflows_do_repositorio_le_os_crons_dos_arquivos():
    workflows = {w["arquivo"]: w for w in monitor.workflows_do_repositorio()}
    # O jules.yml saiu do repositório com o legado do Jules (ADR 032).
    assert "jules.yml" not in workflows
    assert workflows["ci.yml"]["crons"] == []
    assert len(workflows["auditoria-producao.yml"]["crons"]) == 3
    assert workflows["ci.yml"]["nome"] == "CI"


# --------------------------------------------------------------------------
# Integrações (registro das fontes)
# --------------------------------------------------------------------------


@respx.mock
def test_fetch_with_retry_registra_sucesso_e_falha():
    respx.get("https://generativelanguage.googleapis.com/v1beta/models/a?key=abc").mock(
        return_value=httpx.Response(200, json={})
    )
    respx.get("https://generativelanguage.googleapis.com/v1beta/models/b?key=abc").mock(
        return_value=httpx.Response(404)
    )
    fetch_with_retry(
        "https://generativelanguage.googleapis.com/v1beta/models/a?key=abc"
    )
    with pytest.raises(httpx.HTTPStatusError):
        fetch_with_retry(
            "https://generativelanguage.googleapis.com/v1beta/models/b?key=abc"
        )
    gemini = registro_fontes.fontes()["Gemini"]
    assert (gemini.sucessos, gemini.falhas) == (1, 1)
    assert gemini.ultimo_erro.startswith("HTTP 404 em")


def test_registro_mascara_segredo_no_erro():
    registro_fontes.falha(
        "Gemini",
        "falhou em https://generativelanguage.googleapis.com/v1beta/models?key=segredo123",
    )
    assert "segredo123" not in (registro_fontes.fontes()["Gemini"].ultimo_erro or "")


def _fonte(resultados: list[bool]) -> registro_fontes.Fonte:
    f = registro_fontes.Fonte("Yahoo Finance")
    f.recentes = resultados
    f.sucessos = resultados.count(True)
    f.falhas = resultados.count(False)
    f.ultimo_sucesso = AGORA - timedelta(minutes=5) if True in resultados else None
    f.ultima_falha = AGORA - timedelta(minutes=1) if False in resultados else None
    f.ultimo_erro = "HTTP 429" if False in resultados else None
    return f


@pytest.mark.parametrize(
    ("resultados", "nivel"),
    [
        ([True] * 10, s.OK),
        ([True] * 9 + [False], s.ATENCAO),
        ([True] * 5 + [False] * 5, s.PROBLEMA),
        ([True, False, True, False, True], s.ATENCAO),
    ],
)
def test_nivel_da_integracao_pelas_chamadas_recentes(resultados, nivel):
    itens = s.verificar_integracoes(
        {"Yahoo Finance": _fonte(resultados)}, None, {}, AGORA
    )
    yahoo = next(i for i in itens if i.nome == "Yahoo Finance")
    assert yahoo.nivel == nivel


def test_integracao_sem_configuracao_fica_inativa_e_mt5_em_pausa_e_problema():
    itens = {i.nome: i for i in s.verificar_integracoes({}, None, {}, AGORA)}
    assert itens["MetaTrader 5"].nivel == s.INATIVO
    assert itens["Gemini"].resumo == "sem GEMINI_API_KEY"
    ambiente = {"MT5_API_URL": "http://host:8000"}
    pausa = (240.0, "ConnectError ao conectar")
    itens = {i.nome: i for i in s.verificar_integracoes({}, pausa, ambiente, AGORA)}
    assert itens["MetaTrader 5"].nivel == s.PROBLEMA
    assert "ConnectError" in itens["MetaTrader 5"].detalhe


# --------------------------------------------------------------------------
# Aplicação, banco e coleta
# --------------------------------------------------------------------------


def _github(**extra):
    base = {
        "main": {
            "sha": "b" * 40,
            "data": iso(timedelta(minutes=5)),
            "mensagem": "feat: x",
            "url": "u",
        },
        "producao": {
            "sha": "a" * 40,
            "data": iso(timedelta(hours=3)),
            "mensagem": "feat: y",
            "atras": 2,
        },
        "runs": [],
        "workflows": [],
        "prs": [],
        "issues": [],
        "ultimo_agendado": {},
        "limite": {"restante": 4999, "total": 5000},
        "com_token": True,
    }
    base.update(extra)
    return base


def test_deploy_atrasado_vira_problema_depois_de_uma_hora():
    recente = _github()
    itens = {i.nome: i for i in s.verificar_versao(recente, None, AGORA)}
    assert itens["Deploy"].nivel == s.OK
    assert "em andamento" in itens["Deploy"].resumo

    velho = _github()
    velho["main"]["data"] = iso(timedelta(hours=2))
    itens = {i.nome: i for i in s.verificar_versao(velho, None, AGORA)}
    assert itens["Deploy"].nivel == s.PROBLEMA
    assert "2 commits" in itens["Deploy"].resumo


def test_banco_sqlite_com_database_url_pede_atencao():
    info = {"tipo": "SQLite", "tamanho": "1 MB", "latencia_ms": 2, "tabelas": 40}
    assert s.verificar_banco({**info, "database_url": False}).nivel == s.OK
    assert s.verificar_banco({**info, "database_url": True}).nivel == s.ATENCAO
    assert s.verificar_banco({"tipo": "SQLite", "erro": "x"}).nivel == s.PROBLEMA


def test_agendador_atrasado():
    quinze = timedelta(minutes=15)
    inicio = AGORA - timedelta(hours=5)
    em_dia = {"ultima_coleta": (AGORA - timedelta(minutes=10)).isoformat()}
    atrasado = {"ultima_coleta": (AGORA - timedelta(minutes=50)).isoformat()}
    parado = {"ultima_coleta": (AGORA - timedelta(hours=2)).isoformat()}
    assert s.verificar_agendador(True, em_dia, quinze, inicio, AGORA)[0].nivel == s.OK
    assert (
        s.verificar_agendador(True, atrasado, quinze, inicio, AGORA)[0].nivel
        == s.ATENCAO
    )
    assert (
        s.verificar_agendador(True, parado, quinze, inicio, AGORA)[0].nivel
        == s.PROBLEMA
    )
    desligado = s.verificar_agendador(False, {}, quinze, inicio, AGORA)
    assert desligado[0].nivel == s.INATIVO


# --------------------------------------------------------------------------
# Fluxo de desenvolvimento
# --------------------------------------------------------------------------


def _run(caminho, evento, conclusao, idade, status="completed"):
    return {
        "nome": caminho,
        "caminho": caminho,
        "evento": evento,
        "status": status,
        "conclusao": conclusao,
        "criado_em": iso(idade),
        "url": "u",
    }


def test_workflow_falho_no_pr_e_atencao_e_agendado_falho_e_problema():
    ci = ".github/workflows/ci.yml"
    aud = ".github/workflows/auditoria-producao.yml"
    github = _github(
        workflows=[
            {"arquivo": "ci.yml", "caminho": ci, "nome": "CI", "crons": []},
            {
                "arquivo": "auditoria-producao.yml",
                "caminho": aud,
                "nome": "Auditoria de produção",
                "crons": ["7,37 13-21 * * 1-5"],
            },
        ],
        runs=[
            _run(ci, "pull_request", "failure", timedelta(minutes=10)),
            _run(aud, "schedule", "failure", timedelta(minutes=20)),
        ],
        ultimo_agendado={aud: _run(aud, "schedule", "failure", timedelta(minutes=20))},
    )
    itens = {i.nome: i for i in s.verificar_workflows(github, AGORA)}
    assert itens["CI"].nivel == s.ATENCAO
    assert itens["Auditoria de produção"].nivel == s.PROBLEMA


def test_cron_de_reserva_do_jules_nao_acusa_agendamento_perdido():
    # O GitHub descarta a maior parte dos disparos frequentes; o cron do
    # jules.yml é só reserva do relógio externo e não pode virar alerta.
    jules = ".github/workflows/jules.yml"
    github = _github(
        workflows=[
            {
                "arquivo": "jules.yml",
                "caminho": jules,
                "nome": "Jules",
                "crons": ["11,41 * * * *"],
            }
        ],
        runs=[_run(jules, "workflow_dispatch", "success", timedelta(minutes=3))],
        ultimo_agendado={jules: _run(jules, "schedule", "success", timedelta(days=2))},
    )
    assert [i.nome for i in s.verificar_workflows(github, AGORA)] == []


def _workflow_sem_agendamentos(arquivo: str, nome: str):
    caminho = f".github/workflows/{arquivo}"
    antigo = _run(caminho, "schedule", "success", timedelta(days=4))
    return _github(
        workflows=[
            {
                "arquivo": arquivo,
                "caminho": caminho,
                "nome": nome,
                "crons": ["7,37 13-21 * * 1-5"],
            }
        ],
        runs=[_run(caminho, "workflow_dispatch", "success", timedelta(minutes=30))],
        ultimo_agendado={caminho: antigo},
    )


def test_agendamentos_descartados_pelo_github_pedem_atencao():
    github = _workflow_sem_agendamentos("auditoria-achados.yml", "Achados da auditoria")
    item = s.verificar_workflows(github, AGORA)[0]
    assert item.nivel == s.ATENCAO
    assert "agendamentos não rodaram" in item.resumo
    assert item.causa == "o GitHub descartou execuções agendadas"


def test_vigia_da_saude_sem_agendamentos_e_problema_na_hora():
    # 01/12: a auditoria de produção perdeu 19 agendamentos, a página disse
    # Atenção e a issue de saúde, que é ela quem abre, nunca saiu.
    github = _workflow_sem_agendamentos(s.VIGIA_DA_SAUDE, "Auditoria de produção")
    item = s.verificar_workflows(github, AGORA)[0]
    assert item.nivel == s.PROBLEMA
    assert "issue de saúde" in item.detalhe


def test_auditoria_disparada_pelo_deploy_check_cobre_os_agendamentos():
    # Issue #1082: o GitHub descartou 19 agendamentos da auditoria em 01/12,
    # mas o deploy-check a disparava depois de cada deploy (workflow_dispatch
    # do github-actions[bot]) e a página acusava problema mesmo assim.
    github = _workflow_sem_agendamentos(s.VIGIA_DA_SAUDE, "Auditoria de produção")
    github["runs"][0]["ator"] = "github-actions[bot]"
    item = s.verificar_workflows(github, AGORA)[0]
    assert item.nivel == s.OK
    assert "não rodaram" not in item.resumo
    # Disparo de uma pessoa continua sem contar.
    github["runs"][0]["ator"] = "frayel"
    item = s.verificar_workflows(github, AGORA)[0]
    assert item.nivel == s.PROBLEMA
    assert "agendamentos não rodaram" in item.resumo


def test_coletor_guarda_quem_disparou_o_run():
    from app.collectors.sistema import _run as run_da_api

    r = run_da_api(
        {
            "event": "workflow_dispatch",
            "path": ".github/workflows/auditoria-producao.yml@refs/heads/main",
            "actor": {"login": "frayel"},
            "triggering_actor": {"login": "github-actions[bot]"},
        }
    )
    assert r["ator"] == "github-actions[bot]"
    assert run_da_api({"actor": {"login": "x"}})["ator"] == "x"
    assert run_da_api({})["ator"] is None


def test_issues_e_prs_que_pedem_acao():
    github = _github(
        issues=[
            {
                "numero": 1,
                "titulo": "deploy",
                "labels": ["deploy-falhou"],
                "criado_em": "",
                "url": "",
            },
            {
                "numero": 2,
                "titulo": "ideia",
                "labels": ["enhancement"],
                "criado_em": "",
                "url": "",
            },
        ],
        prs=[
            {
                "numero": 9,
                "titulo": "feat",
                "criado_em": iso(timedelta(hours=13)),
                "url": "u",
                "autor": "x",
                "rascunho": False,
            }
        ],
    )
    issues = s.verificar_issues(github, AGORA)
    # deploy-falhou já tem issue e workflow próprios: aparece, mas como Atenção.
    assert (
        issues.nivel == s.ATENCAO
        and "#1" in issues.detalhe
        and "#2" not in issues.detalhe
    )
    assert s.verificar_prs(github, AGORA).nivel == s.PROBLEMA
    assert s.verificar_prs(_github(), AGORA).nivel == s.OK


def test_resumo_geral_poe_problemas_primeiro():
    estado = s.montar(
        agora=AGORA,
        inicio=AGORA - timedelta(hours=8),
        remoto={"github": _github(), "atualizado_em": AGORA.isoformat()},
        sha_local=None,
        banco={
            "tipo": "SQLite",
            "database_url": True,
            "tamanho": "1 MB",
            "latencia_ms": 1,
            "tabelas": 3,
        },
        coleta_ligada=True,
        estado_coleta={"ultima_coleta": (AGORA - timedelta(hours=6)).isoformat()},
        intervalo_coleta=timedelta(minutes=15),
        vazios={"mare": 2},
        horas_vazios=3,
        tempos={"mare": 12.0},
        fontes={},
        pausa_mt5=None,
        prontas=["082-x"],
        historico_pregoes=[],
        ambiente={},
    )
    geral = estado["geral"]
    assert geral["nivel"] == s.PROBLEMA  # coleta parada há 6 h
    niveis = [p["nivel"] for p in geral["pendentes"]]
    assert niveis == sorted(niveis, key=lambda n: -s.PESO[n])
    assert {g["titulo"] for g in estado["grupos"]} >= {
        "Aplicação e banco",
        "Coleta",
        "Integrações externas",
        "Fluxo de desenvolvimento",
    }
    nomes = [i["nome"] for g in estado["grupos"] for i in g["itens"]]
    assert not [n for n in nomes if "Jules" in n or "cron-job" in n]


def test_specs_prontas_le_a_fila_do_repositorio():
    prontas = s.specs_prontas()
    assert all(not p.startswith("082") for p in prontas)


# --------------------------------------------------------------------------
# Monitor e rotas
# --------------------------------------------------------------------------


@respx.mock
def test_falha_do_github_guarda_o_erro_e_mantem_o_retrato_anterior(monkeypatch):
    monkeypatch.delenv("RENDER_API_KEY", raising=False)
    monitor.retrato["github"] = {"anterior": True}
    respx.get(url__startswith="https://api.github.com/").mock(
        return_value=httpx.Response(500)
    )
    monitor.atualizar()
    assert monitor.retrato["github"] == {"anterior": True}
    assert monitor.retrato["github_erro"] == "HTTP 500"
    assert monitor.retrato["atualizado_em"]
    # O Jules saiu do fluxo (ADR 032): o monitor não o lê nem guarda.
    assert "jules" not in monitor.retrato


def test_pagina_sistema_renderiza_sem_vazar_segredos(monkeypatch):
    monkeypatch.delenv("CONSULTOR_SENHA", raising=False)
    monkeypatch.setenv("MT5_API_URL", "http://10.0.0.7:8000/api/v1")
    monkeypatch.setenv("MT5_API_KEY", "chave-muito-secreta")
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-secreto")
    resposta = client.get("/sistema")
    assert resposta.status_code == 200
    assert "Estado do sistema" in resposta.text
    assert "Integrações externas" in resposta.text
    for segredo in ("10.0.0.7", "chave-muito-secreta", "gemini-secreto"):
        assert segredo not in resposta.text
        assert segredo not in client.get("/api/sistema").text
    assert 'href="/sistema"' in client.get("/").text


def test_sistema_usa_a_senha_do_consultor(monkeypatch):
    monkeypatch.setenv("CONSULTOR_SENHA", "s3nha")
    assert client.get("/sistema").status_code == 401
    assert client.get("/api/sistema").status_code == 401
    assert client.get("/api/sistema", auth=("consultor", "errada")).status_code == 401
    resposta = client.get("/api/sistema", auth=("consultor", "s3nha"))
    assert resposta.status_code == 200
    assert resposta.json()["geral"]["nivel"] in {s.OK, s.ATENCAO, s.PROBLEMA}


def test_api_sistema_cumpre_o_contrato_de_saude_do_nucleo(monkeypatch):
    """devagent/saude.py (ADR 016) só lê `parcial` e `geral`."""
    monkeypatch.delenv("CONSULTOR_SENHA", raising=False)
    dados = client.get("/api/sistema").json()
    assert dados["parcial"] is False  # monitor desligado nos testes
    assert dados["geral"]["nivel"] in {s.OK, s.ATENCAO, s.PROBLEMA}
    for p in dados["geral"]["pendentes"]:
        assert {"nivel", "grupo", "nome", "resumo", "detalhe"} <= set(p)


def test_so_404_e_pedido_errado_e_nao_fonte_fora_do_ar():
    f = registro_fontes.Fonte("Yahoo Finance")
    f.recentes = [False, False, False]
    f.graves = [False, False, False]
    f.falhas = 3
    f.ultima_falha = AGORA
    f.ultimo_erro = (
        "HTTP 404 em https://query1.finance.yahoo.com/v8/finance/spark?symbols=X"
    )
    item = s.verificar_integracoes({"Yahoo Finance": f}, None, {}, AGORA)[1]
    assert item.nivel == s.ATENCAO
    assert "spark?symbols=X" in item.detalhe
    f.graves = [False, True, False]
    assert (
        s.verificar_integracoes({"Yahoo Finance": f}, None, {}, AGORA)[1].nivel
        == s.PROBLEMA
    )


def test_poucas_chamadas_nao_viram_problema():
    item = s.verificar_integracoes(
        {"Yahoo Finance": _fonte([False, False])}, None, {}, AGORA
    )[1]
    assert item.nivel == s.ATENCAO


@respx.mock
def test_registro_guarda_url_mascarada_e_gravidade():
    respx.get("https://generativelanguage.googleapis.com/v1beta/models/x?key=abc").mock(
        return_value=httpx.Response(404)
    )
    with pytest.raises(httpx.HTTPStatusError):
        fetch_with_retry(
            "https://generativelanguage.googleapis.com/v1beta/models/x?key=abc"
        )
    gemini = registro_fontes.fontes()["Gemini"]
    assert (
        gemini.ultimo_erro
        == "HTTP 404 em https://generativelanguage.googleapis.com/v1beta/models/x?key=***"
    )
    assert gemini.graves == [False]


def test_painel_vazio_em_todas_as_rodadas_e_problema():
    item = s.verificar_paineis_vazios(
        {"sensibilidade_juros": 4, "mare": 1}, 3, {"sensibilidade_juros": 4, "mare": 4}
    )
    assert item.nivel == s.PROBLEMA
    assert "sensibilidade_juros" in item.resumo and "mare" not in item.resumo
    oscilando = s.verificar_paineis_vazios({"mare": 1}, 3, {"mare": 4})
    assert oscilando.nivel == s.ATENCAO


def test_item_classifica_causa_e_acao():
    item_ok = s.Item("Tudo Certo", s.OK, "funciona")
    assert not item_ok.causa and not item_ok.acao

    item_400 = s.Item("X", s.PROBLEMA, "HTTP 404")
    assert item_400.causa == "pedido inválido ou ativo desconhecido (HTTP 404)"

    item_500 = s.Item("Y", s.PROBLEMA, "HTTP 502")
    assert item_500.causa == "fonte indisponível ou recusando a chave (HTTP 502)"

    item_db = s.Item("DB", s.PROBLEMA, "relation 'x' does not exist")
    assert item_db.causa == "esquema do banco incompleto"

    item_inativo = s.Item("Z", s.ATENCAO, "sem chamadas")
    assert item_inativo.causa == "configurada, mas nunca chamada"

    item_desc = s.Item("W", s.PROBLEMA, "erro maluco")
    assert item_desc.causa == "causa não classificada"


def test_falso_positivo_banco_incompleto():
    from app.services.sistema import Item, OK, PROBLEMA

    # Painel com "correlation" mas que está OK e não tem erro de banco
    item_ok = Item(
        "dolar_correlation", OK, "Resumo qualquer", "detalhe dolar_correlation"
    )
    assert item_ok.causa == ""

    # Erro de banco autêntico
    item_erro = Item("coleta", PROBLEMA, "Erro", "relation 'ativos' does not exist")
    assert item_erro.causa == "esquema do banco incompleto"

    # Erro qualquer que tem 'correlation' mas não é OK
    item_outro_erro = Item(
        "dolar_correlation", PROBLEMA, "Erro de rede", "Não conecta dolar_correlation"
    )
    assert item_outro_erro.causa == "fonte indisponível ou recusando a chave (rede)"


def test_snapshot_dos_alertas():
    # Simulando o caso de testes onde _alertas_desde é mantido e salvo.
    from app.collectors import sistema as monitor
    from datetime import datetime, timezone, timedelta

    agora = datetime.now(timezone.utc)

    # Testa indiretamente pelo que o patch em `app/collectors/sistema.py` fará
    monitor.retrato["_alertas_desde"] = {"Teste/Alerta": agora.isoformat()}

    from app.services.sistema import montar

    res = montar(
        agora=agora,
        inicio=agora,
        remoto=monitor.retrato,
        sha_local=None,
        banco={"tipo": "sqlite"},
        coleta_ligada=False,
        estado_coleta={},
        intervalo_coleta=timedelta(minutes=5),
        vazios={},
        horas_vazios=0,
        tempos={},
        historico_pregoes=[],
        fontes={},
        pausa_mt5=None,
        prontas=[],
        monitor_ligado=False,
    )

    assert isinstance(res, dict)


def test_issue_de_producao_nao_vira_problema_do_sistema():
    # Em 28/10 a #579 (sistema-com-problema) listava a #577 (producao-incorreta)
    # como problema próprio e só podia fechar depois dela.
    github = _github(
        issues=[
            {
                "numero": 577,
                "titulo": "Produção incorreta: ibov.coleta_recente",
                "labels": ["producao-incorreta"],
                "criado_em": "",
                "url": "",
            }
        ]
    )
    item = s.verificar_issues(github, AGORA)
    assert item.nivel == s.ATENCAO
    assert "#577" in item.detalhe


def test_verificar_historico_pregoes_usa_ultimo_fechado():
    agora = datetime.fromisoformat("2026-10-30T19:50:12.351351+00:00")
    # This corresponds to 16:50 BRT on a Friday (pregao).
    # Since it is before 18:15, the last closed pregao is Thursday, 29th.
    # Expected days: 29, 28, 27, 26, 25(Sunday -> Friday 23)
    datas = ["2026-10-29", "2026-10-28", "2026-10-27", "2026-10-26", "2026-10-23"]
    item = s.verificar_historico_pregoes(datas, agora)
    assert item.nivel == "ok"
    assert "Faltam snapshots" not in item.detalhe


def test_verificar_historico_pregoes_ignora_ausencia_durante_pregao():
    agora = datetime.fromisoformat("2026-10-30T16:50:12.351351-03:00")
    # Today is Friday, 30th. Snapshot is not yet generated.
    # Expected days: 29, 28, 27, 26, 23
    datas = ["2026-10-29", "2026-10-28", "2026-10-27", "2026-10-26", "2026-10-23"]
    item = s.verificar_historico_pregoes(datas, agora)
    assert item.nivel == "ok"
    assert "Faltam snapshots" not in item.detalhe


def test_verificar_historico_pregoes_aceita_hoje_durante_pregao():
    agora = datetime.fromisoformat("2026-10-30T16:50:12.351351-03:00")
    # Today is Friday, 30th. Snapshot IS generated early.
    # The 5 snapshots kept by DB will push the 23rd out.
    datas = ["2026-10-30", "2026-10-29", "2026-10-28", "2026-10-27", "2026-10-26"]
    item = s.verificar_historico_pregoes(datas, agora)
    assert item.nivel == "ok"
    assert "Faltam snapshots" not in item.detalhe


def test_duracao_da_coleta_longa():
    from devagent.saude import pendentes

    # A página gera o item com `envelhece=False`; aberto há semanas, continua
    # Atenção para o núcleo (medida de manutenção, não problema a corrigir).
    grupo = s._grupo("Coleta", [s.verificar_tempo_coleta({"a": 700.0})])
    geral = s.resumo_geral([grupo])
    geral["pendentes"][0]["desde"] = "2026-10-29T02:07:01.846918+00:00"
    dados = {"geral": geral}
    assert pendentes(dados, "problema") == []
    assert [p["nome"] for p in pendentes(dados, "atencao")] == ["Duração da coleta"]


def test_guardiao_que_roda_a_cada_merge_nao_acusa_agendamento_perdido():
    # 15/11: o GitHub rodou o agendamento de hora em hora do guardião só às
    # 04:57 e 07:57, mas a varredura rodava depois de cada merge
    # (workflow_run). A página dizia "4 agendamentos não rodaram".
    gua = ".github/workflows/pr-guardiao.yml"
    wf = {
        "arquivo": "pr-guardiao.yml",
        "caminho": gua,
        "nome": "Guardião de PRs",
        "crons": ["23 * * * *"],
    }
    agendado = _run(gua, "schedule", "success", timedelta(hours=7))
    github = _github(
        workflows=[wf],
        runs=[
            _run(gua, "workflow_run", "success", timedelta(minutes=40)),
            _run(gua, "workflow_run", "skipped", timedelta(minutes=20)),
        ],
        ultimo_agendado={gua: agendado},
    )
    item = s.verificar_workflows(github, AGORA)[0]
    assert item.nivel == s.OK
    assert "não rodaram" not in item.resumo
    # Sem nenhuma execução real desde o agendamento, o atraso volta a aparecer.
    so_puladas = _github(
        workflows=[wf],
        runs=[_run(gua, "workflow_run", "skipped", timedelta(minutes=20))],
        ultimo_agendado={gua: agendado},
    )
    item = s.verificar_workflows(so_puladas, AGORA)[0]
    assert item.nivel == s.ATENCAO
    assert "agendamentos não rodaram" in item.resumo


def test_yahoo_sem_chamada_porque_o_mt5_respondeu_e_reserva_nao_inativo():
    # 15/11: o MetaTrader 5 atendia tudo e a página dizia "Yahoo Finance ·
    # Inativo", como se a fonte estivesse desligada.
    mt5 = _fonte([True, True, True])
    mt5.nome = "MetaTrader 5"
    itens = {
        i.nome: i
        for i in s.verificar_integracoes(
            {"MetaTrader 5": mt5}, None, {"MT5_API_URL": "x"}, AGORA
        )
    }
    yahoo = itens["Yahoo Finance"]
    assert yahoo.nivel == s.OK
    assert "reserva" in yahoo.resumo and "MetaTrader 5" in yahoo.resumo
    # Sem MT5 respondendo, Yahoo sem chamada volta a ser inativo.
    sem_mt5 = {i.nome: i for i in s.verificar_integracoes({}, None, {}, AGORA)}
    assert sem_mt5["Yahoo Finance"].nivel == s.INATIVO


def test_desde_so_aparece_em_item_que_esta_em_alerta():
    # O monitor montava as integrações sem dados e guardava "desde 09/11"
    # para todas; a página o mostrava até no MetaTrader 5, que estava OK.
    remoto = {
        "github": _github(),
        "atualizado_em": AGORA.isoformat(),
        "_alertas_desde": {
            "Integrações externas/Gemini": "2026-11-09T00:35:00+00:00",
            "Coleta/Agendador": "2026-11-09T00:35:00+00:00",
        },
    }
    estado = s.montar(
        agora=AGORA,
        inicio=AGORA - timedelta(hours=1),
        remoto=remoto,
        sha_local=None,
        banco={
            "tipo": "SQLite",
            "database_url": True,
            "tamanho": "1 MB",
            "latencia_ms": 1,
            "tabelas": 3,
        },
        coleta_ligada=True,
        estado_coleta={"ultima_coleta": (AGORA - timedelta(minutes=5)).isoformat()},
        intervalo_coleta=timedelta(minutes=15),
        vazios={},
        horas_vazios=3,
        tempos={},
        fontes={},
        pausa_mt5=None,
        prontas=[],
        historico_pregoes=[],
        ambiente={"GEMINI_API_KEY": "x"},
    )
    itens = {i["nome"]: i for g in estado["grupos"] for i in g["itens"]}
    ok = [i for i in itens.values() if i["nivel"] == s.OK]
    assert ok and all("(desde " not in i["resumo"] for i in ok)
    assert all(i.get("desde") is None for i in ok)


def test_monitor_so_reavalia_os_grupos_que_enxerga(monkeypatch):
    monkeypatch.setattr(monitor, "gravar_snapshot", lambda *a, **k: None)
    monkeypatch.setattr(
        monitor,
        "_alertas_desde",
        {
            "Integrações externas/Yahoo Finance": "2026-11-09T00:35:00+00:00",
            "Fluxo de desenvolvimento/PRs abertos": "2026-11-09T00:35:00+00:00",
        },
    )
    grupos = [
        {"titulo": "Integrações externas", "itens": []},
        {"titulo": "Fluxo de desenvolvimento", "itens": []},
    ]
    monitor.atualizar_alertas(grupos, monitor.GRUPOS_DO_MONITOR)
    # O grupo do GitHub foi reavaliado (sem alerta); o local ficou intocado.
    assert monitor._alertas_desde == {
        "Integrações externas/Yahoo Finance": "2026-11-09T00:35:00+00:00"
    }
    monitor.atualizar_alertas(grupos, {"Integrações externas"})
    assert monitor._alertas_desde == {}


def test_desde_do_alerta_aparece_na_hora_de_brasilia():
    # Issue #902: o "(desde ...)" saía na hora UTC, 3 h à frente do rodapé
    # em BRT. O campo "desde" do JSON continua em ISO UTC.
    desde = "2026-11-16T10:48:00+00:00"
    argumentos = dict(
        agora=AGORA,
        inicio=AGORA - timedelta(hours=1),
        sha_local=None,
        banco={
            "tipo": "SQLite",
            "database_url": True,
            "tamanho": "1 MB",
            "latencia_ms": 1,
            "tabelas": 3,
        },
        coleta_ligada=True,
        estado_coleta={"ultima_coleta": (AGORA - timedelta(minutes=5)).isoformat()},
        intervalo_coleta=timedelta(minutes=15),
        vazios={},
        horas_vazios=3,
        tempos={},
        fontes={},
        pausa_mt5=None,
        prontas=[],
        historico_pregoes=[],
        ambiente={},
    )
    base = s.montar(
        remoto={"github": _github(), "atualizado_em": AGORA.isoformat()}, **argumentos
    )
    chaves = {
        f"{g['titulo']}/{i['nome']}": desde
        for g in base["grupos"]
        for i in g["itens"]
        if i["nivel"] != s.OK
    }
    assert chaves, "o cenário precisa de pelo menos um item em alerta"
    estado = s.montar(
        remoto={
            "github": _github(),
            "atualizado_em": AGORA.isoformat(),
            "_alertas_desde": chaves,
        },
        **argumentos,
    )
    alertas = [i for g in estado["grupos"] for i in g["itens"] if i.get("desde")]
    assert alertas
    for item in alertas:
        assert item["resumo"].startswith("(desde 16/11 07:48) ")
        assert item["desde"] == desde


def test_so_a_atencao_sem_causa_pede_investigacao():
    # ADR 034 do núcleo: a página dizia "abrir issue" e ninguém abria.
    assert s.Item("X", s.ATENCAO, "algo estranho").investigar
    medida = s.Item("Y", s.ATENCAO, "algo estranho", envelhece=False)
    assert not medida.investigar and medida.causa == "medida de manutenção"
    assert not s.Item("Z", s.ATENCAO, "HTTP 503").investigar
    assert not s.Item("W", s.OK, "tudo certo").investigar
