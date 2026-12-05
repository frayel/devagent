import logging
import asyncio
from datetime import datetime
import os
import time
import re
import threading
from typing import Any
from urllib.parse import urlparse
import httpx

from app.collectors import registro_fontes

# Evita crash do parser de proxy do httpx quando NO_PROXY contém [::1] (Invalid port: ':1]')
for _var in ("NO_PROXY", "no_proxy"):
    _val = os.environ.get(_var)
    if _val and "[::1]" in _val:
        os.environ[_var] = (
            _val.replace(",[::1]", "").replace("[::1],", "").replace("[::1]", "")
        )

logger = logging.getLogger(__name__)

# Identificável (seção 5 do PRODUTO.md) e com prefixo "Mozilla/5.0 (compatible; ...)",
# o formato dos robôs conhecidos: o Yahoo Finance recusa User-Agents fora dele.
USER_AGENT = (
    "Mozilla/5.0 (compatible; B3Dashboard/1.0; +https://github.com/frayel/devagent)"
)
MIN_DELAY = 2.0  # 2 seconds per domain

# Horário reservado do último pedido de cada domínio. Várias threads coletam ao
# mesmo tempo (a rodada e as opiniões); a trava garante os 2 s entre elas (spec 208).
_last_request_time: dict[str, float] = {}
_trava_rate_limit = threading.Lock()


def _get_domain(url: str) -> str:
    return urlparse(url).netloc


def _enforce_rate_limit(domain: str, intervalo: float | None = None) -> None:
    """Reserva o próximo horário livre do domínio e dorme até ele, fora da trava.

    `intervalo` é a pausa entre pedidos ao domínio; `None` quer dizer `MIN_DELAY`,
    lido agora (o servidor MT5 do projeto tem pausa própria, ADR 010).
    """
    pausa = MIN_DELAY if intervalo is None else intervalo
    with _trava_rate_limit:
        now = time.time()
        reserva = max(now, _last_request_time.get(domain, 0.0) + pausa)
        _last_request_time[domain] = reserva
    espera = reserva - now
    if espera > 0:
        logger.debug(f"Rate limiting domain {domain}, sleeping for {espera:.2f}s")
        time.sleep(espera)


# Uma alternância só entre query1 e query2 do Yahoo (spec 208): os coletores
# escrevem sempre query1 e só pedido que vai mesmo ao Yahoo gira o contador.
_request_counter: int = 0
_trava_contador = threading.Lock()
_QUERY1 = "query1.finance.yahoo.com"
_QUERY2 = "query2.finance.yahoo.com"


def _alternar_subdominio(url: str) -> str:
    """Troca metade dos pedidos de query1 para query2; query2 escrito à mão passa direto."""
    global _request_counter
    if _QUERY1 not in url:
        return url
    with _trava_contador:
        n = _request_counter
        _request_counter += 1
    return url.replace(_QUERY1, _QUERY2) if n % 2 == 1 else url


def fetch_with_retry(
    url: str,
    client: httpx.Client | None = None,
    max_retries: int = 3,
    backoff_factor: float = 1.0,
    **kwargs,
) -> httpx.Response:
    # O MetaTrader 5 é a fonte preferencial das URLs do Yahoo Finance: se ele
    # responder, o Yahoo nem é chamado (app/collectors/mt5.py).
    from app.collectors import mt5

    resposta_mt5 = mt5.interceptar(url)
    if resposta_mt5 is not None:
        return resposta_mt5

    url = _alternar_subdominio(url)
    domain = _get_domain(url)
    if "finance.yahoo.com" in domain:
        mt5.registrar_fonte(mt5.FONTE_YAHOO)

    headers = kwargs.get("headers", {})
    if "User-Agent" not in headers:
        headers["User-Agent"] = USER_AGENT
        kwargs["headers"] = headers

    if "timeout" not in kwargs:
        kwargs["timeout"] = 10.0

    for attempt in range(max_retries):
        _enforce_rate_limit(domain)

        try:
            if client:
                response = client.get(url, **kwargs)
            else:
                response = httpx.get(url, **kwargs)

            # Raise for status to catch 4xx and 5xx errors
            if response.status_code >= 400:
                response.raise_for_status()

            if response.status_code < 400:
                registro_fontes.sucesso(registro_fontes.nome_da_fonte(domain), url=url)
            return response
        except httpx.HTTPStatusError as e:
            status_code = e.response.status_code
            if status_code == 429 or status_code >= 500:
                if attempt < max_retries - 1:
                    sleep_time = backoff_factor * (2**attempt)
                    safe_url = re.sub(r"([?&]token=)[^&\s]+", r"\1***", url)
                    logger.warning(
                        f"HTTP {status_code} on {safe_url}. Retrying in {sleep_time:.2f}s "
                        f"(attempt {attempt + 1}/{max_retries})"
                    )
                    time.sleep(sleep_time)
                    continue
            corpo = (
                e.response.text
                if hasattr(e, "response") and hasattr(e.response, "text")
                else None
            )
            registro_fontes.falha(
                registro_fontes.nome_da_fonte(domain),
                f"HTTP {status_code} em {url}",
                grave=registro_fontes.grave(status_code),
                url=url,
                corpo=corpo,
                status=status_code,
            )
            raise  # Raise if not retryable or max retries reached
        except httpx.RequestError as e:
            if attempt < max_retries - 1:
                sleep_time = backoff_factor * (2**attempt)
                safe_url = re.sub(r"([?&]token=)[^&\s]+", r"\1***", url)
                logger.warning(
                    f"Request error {type(e).__name__} on {safe_url}. Retrying in {sleep_time:.2f}s "
                    f"(attempt {attempt + 1}/{max_retries})"
                )
                time.sleep(sleep_time)
                continue
            registro_fontes.falha(
                registro_fontes.nome_da_fonte(domain),
                f"{type(e).__name__} em {url}",
                url=url,
            )
            raise

    raise RuntimeError("Unreachable")


async def async_fetch_with_retry(
    url: str,
    client: httpx.AsyncClient,
    max_retries: int = 3,
    backoff_factor: float = 1.0,
    **kwargs,
) -> httpx.Response:
    from app.collectors import mt5

    resposta_mt5 = mt5.interceptar(url)
    if resposta_mt5 is not None:
        return resposta_mt5

    url = _alternar_subdominio(url)
    domain = _get_domain(url)
    if "finance.yahoo.com" in domain:
        mt5.registrar_fonte(mt5.FONTE_YAHOO)

    headers = kwargs.get("headers", {})
    if "User-Agent" not in headers:
        headers["User-Agent"] = USER_AGENT
    kwargs["headers"] = headers

    for attempt in range(max_retries):
        try:
            _enforce_rate_limit(domain)
            response = await client.get(url, **kwargs)
            status_code = response.status_code
            if status_code == 429 or status_code >= 500:
                safe_url = re.sub(r"([?&]token=)[^&\s]+", r"\1***", url)
                logger.warning(
                    f"Attempt {attempt + 1} failed for {safe_url} with status {status_code}"
                )
                if attempt < max_retries - 1:
                    sleep_time = backoff_factor * (2**attempt)
                    logger.info(f"Retrying in {sleep_time} seconds...")
                    await asyncio.sleep(sleep_time)
                    continue
                corpo = response.text if hasattr(response, "text") else None
                registro_fontes.falha(
                    registro_fontes.nome_da_fonte(domain),
                    f"HTTP {status_code} em {url}",
                    url=url,
                    corpo=corpo,
                    status=status_code,
                )
                response.raise_for_status()

            if status_code < 400:
                registro_fontes.sucesso(registro_fontes.nome_da_fonte(domain), url=url)
            else:
                corpo = response.text if hasattr(response, "text") else None
                registro_fontes.falha(
                    registro_fontes.nome_da_fonte(domain),
                    f"HTTP {status_code} em {url}",
                    grave=registro_fontes.grave(status_code),
                    url=url,
                    corpo=corpo,
                    status=status_code,
                )
            return response

        except httpx.RequestError as e:
            safe_url = re.sub(r"([?&]token=)[^&\s]+", r"\1***", url)
            logger.warning(
                f"Attempt {attempt + 1} failed for {safe_url} with error {e}"
            )
            if attempt < max_retries - 1:
                sleep_time = backoff_factor * (2**attempt)
                logger.info(f"Retrying in {sleep_time} seconds...")
                await asyncio.sleep(sleep_time)
                continue
            registro_fontes.falha(
                registro_fontes.nome_da_fonte(domain),
                f"{type(e).__name__} em {url}",
                url=url,
            )
            raise

    safe_url = re.sub(r"([?&]token=)[^&\s]+", r"\1***", url)
    raise Exception(f"Failed to fetch {safe_url} after {max_retries} attempts")


SPARK_ENDPOINT = "/v8/finance/spark"
NAO_LIDO = "nao_lido"
LIDO = "lido"
VAZIO = "vazio"


def _chaves(d: dict, n: int) -> str:
    chaves = [str(k)[:30] for k in list(d)[:n]]
    texto = ", ".join(chaves)
    return texto + " …" if len(d) > n else texto


def forma_da_resposta(data: object) -> str:
    """Só as chaves (nunca valores) de uma resposta, para o `/sistema` (spec 211)."""
    if not isinstance(data, dict):
        return type(data).__name__
    forma = _chaves(data, 3)
    primeiro = next(iter(data.values()), None)
    if isinstance(primeiro, dict):
        forma += " → " + _chaves(primeiro, 5)
    return registro_fontes.mascarar(forma)


def classificar_spark(data: object) -> str:
    """`lido`, `vazio` ou `nao_lido`: o leitor do spark reconhece o formato?"""
    if not isinstance(data, dict):
        return NAO_LIDO
    if not data:
        return VAZIO
    spark = data.get("spark")
    if isinstance(spark, dict) and ("result" in spark or "error" in spark):
        return LIDO
    if any(
        isinstance(v, dict) and ("close" in v or "timestamp" in v)
        for v in data.values()
    ):
        return LIDO
    return NAO_LIDO


def _anotar_formato_spark(data: object, resposta: httpx.Response) -> None:
    # A resposta montada pelo MetaTrader 5 não diz nada sobre o Yahoo.
    if "X-Fonte" in resposta.headers:
        return
    classe = classificar_spark(data)
    if classe == LIDO:
        registro_fontes.lido("Yahoo Finance")
    elif classe == NAO_LIDO:
        registro_fontes.nao_lido("Yahoo Finance", forma_da_resposta(data))


def itens_do_spark(data: dict, resposta: httpx.Response | None = None) -> list[dict]:
    """Os itens de uma resposta do `/v8/finance/spark`, num formato só.

    Cada item sai plano, como o `chart.result[0]` do Yahoo e o item do cache
    de séries (`app.database.get_historico_diario`): `symbol`, `timestamp`,
    `indicators.quote[0]` e, quando a fonte manda, `meta`. A resposta chega
    em dois formatos:

    - o aninhado (`spark.result[i].response[0]`), que o MetaTrader 5 monta e
      o Yahoo usava;
    - o plano (`{"PETR4.SA": {"timestamp": [...], "close": [...]}}`), que o
      Yahoo devolve desde pelo menos 03/12/2026. Ele só traz fechamentos: os
      consumidores que pedem abertura, máxima ou volume pulam o papel.

    Com a `resposta` HTTP, anota no `registro_fontes` se o Yahoo respondeu num
    formato que o leitor reconhece (spec 211): um 200 que vira lista vazia sem
    erro aparece no `/sistema` com a forma que chegou.
    """
    if resposta is not None:
        _anotar_formato_spark(data, resposta)
    itens: list[dict] = []
    spark = data.get("spark") if isinstance(data, dict) else None
    if isinstance(spark, dict):
        for item in spark.get("result") or []:
            if not item:
                continue
            # Item já plano (sem `response`) passa como está; item sem série
            # também passa, e o consumidor o pula ao não achar `indicators`.
            bloco = (item.get("response") or [item])[0] or {}
            plano = dict(bloco)
            plano["symbol"] = item.get("symbol") or bloco.get("meta", {}).get(
                "symbol", ""
            )
            itens.append(plano)
        return itens
    if not isinstance(data, dict):
        return itens
    for simbolo, serie in data.items():
        if not isinstance(serie, dict) or not serie.get("close"):
            continue
        meta = {
            k: serie[k]
            for k in ("chartPreviousClose", "previousClose")
            if serie.get(k) is not None
        }
        itens.append(
            {
                "symbol": serie.get("symbol") or simbolo,
                "timestamp": serie.get("timestamp") or [],
                "indicators": {"quote": [{"close": serie["close"]}]},
                "meta": meta,
            }
        )
    return itens


def resultado_do_spark(data: dict) -> list[dict]:
    """Os itens de uma resposta do `/v8/finance/spark` no formato aninhado.

    Para os coletores que leem `item["response"][0]` (`meta` e
    `indicators.quote[0]`). O formato aninhado (`spark.result`) passa como
    está. O plano, que o Yahoo devolve desde pelo menos 03/12/2026
    (`itens_do_spark`), vira um item aninhado só com fechamentos; o `meta` leva
    o que a resposta traz (`chartPreviousClose`, `previousClose`) e, como o
    `meta` do Yahoo, o preço e o horário do último fechamento válido em
    `regularMarketPrice` e `regularMarketTime`. Abertura, máxima, mínima e
    volume não vêm: quem precisa deles continua pulando o papel.
    """
    if not isinstance(data, dict):
        return []
    spark = data.get("spark")
    if isinstance(spark, dict):
        return [item for item in spark.get("result") or [] if item]
    resultado: list[dict] = []
    for simbolo, serie in data.items():
        if not isinstance(serie, dict) or not serie.get("close"):
            continue
        closes = serie["close"]
        timestamps = serie.get("timestamp") or []
        simbolo = serie.get("symbol") or simbolo
        meta: dict[str, Any] = {"symbol": simbolo}
        for chave in ("chartPreviousClose", "previousClose"):
            if serie.get(chave) is not None:
                meta[chave] = serie[chave]
        for i in range(len(closes) - 1, -1, -1):
            if closes[i] is not None:
                meta["regularMarketPrice"] = closes[i]
                if i < len(timestamps):
                    meta["regularMarketTime"] = timestamps[i]
                break
        resultado.append(
            {
                "symbol": simbolo,
                "response": [
                    {
                        "meta": meta,
                        "timestamp": timestamps,
                        "indicators": {"quote": [{"close": closes}]},
                    }
                ],
            }
        )
    return resultado


def completar_pelo_chart(
    itens: list[dict],
    campos: tuple[str, ...],
    range_str: str,
    interval: str,
    client: httpx.Client,
) -> list[dict]:
    """Troca pelo `chart` do papel o item que veio sem algum dos `campos`.

    O spark plano do Yahoo só traz fechamentos (`itens_do_spark`). Quem precisa
    de abertura, máxima ou volume pede ao `chart`, que atende um símbolo por
    chamada e passa antes pelo MetaTrader 5 (`fetch_with_retry`). A resposta não
    vai para o cache de séries: ela completa um papel da rodada e mais nada. O item que o `chart` também não completa fica como veio, e o
    consumidor o pula (issue #1104).
    """
    completos: list[dict] = []
    for item in itens:
        try:
            quote = item["indicators"]["quote"][0]
        except (KeyError, IndexError, TypeError):
            quote = {}
        if all(quote.get(c) for c in campos):
            completos.append(item)
            continue
        simbolo = (item.get("symbol") or "").replace(".SA", "")
        if not simbolo:
            completos.append(item)
            continue
        url = (
            "https://query2.finance.yahoo.com/v8/finance/chart/"
            f"{simbolo_yahoo(simbolo)}?range={range_str}&interval={interval}"
        )
        try:
            data = fetch_with_retry(url, client=client).json()
            bloco = (data.get("chart", {}).get("result") or [None])[0]
        except Exception as e:  # noqa: BLE001 - um papel não derruba o radar
            logger.error(f"Erro ao completar {simbolo} pelo chart: {e}")
            bloco = None
        if not bloco or not bloco.get("indicators"):
            completos.append(item)
            continue
        plano = dict(bloco)
        plano["symbol"] = item.get("symbol") or simbolo
        completos.append(plano)
    return completos


def valor_do_dia(item: dict, chave_meta: str, campo: str) -> float | None:
    """Um valor do dia de um item plano: o `meta` primeiro, a série depois.

    O `meta` do Yahoo e do MetaTrader 5 traz o volume, a máxima e a mínima do
    dia (`regularMarketVolume`, `regularMarketDayHigh`, `regularMarketDayLow`);
    o spark plano não traz `meta` nenhum, e o item que o `chart` completou pode
    vir sem ele. Na falta, vale o último valor não nulo de
    `indicators.quote[0][campo]`, a barra do dia numa série `interval=1d`.
    """
    valor = (item.get("meta") or {}).get(chave_meta)
    if valor is not None:
        return valor
    try:
        serie = item["indicators"]["quote"][0].get(campo) or []
    except (KeyError, IndexError, TypeError, AttributeError):
        return None
    for v in reversed(serie):
        if v is not None:
            return v
    return None


def fetch_historico_diario_yfinance_spark(
    symbols: list[str],
    range_str: str,
    interval: str,
    client: httpx.Client,
    usar_cache: bool = True,
) -> list[dict]:
    """Séries diárias dos símbolos: cache de séries primeiro, spark depois.

    Todo item sai no formato plano de `itens_do_spark`, venha do cache ou da
    rede, e os consumidores leem `item["indicators"]["quote"][0]`. O cache só
    responde pelo papel cuja série cobre a janela do `range` inteira
    (`app.database.serie_cobre`), e o que vem da rede vai para ele. Quem lê o
    `meta` da fonte, que o cache não guarda, pede `usar_cache=False`.
    """
    import json
    from datetime import datetime, timezone

    from app.database import get_historico_diario, save_historico_diario
    from app.database import registrar_falha_simbolo, is_simbolo_suspenso

    # Filtrar suspensos
    valid_symbols = [s for s in symbols if not is_simbolo_suspenso("yfinance", s)]
    pedido = {s.replace(".SA", ""): s for s in valid_symbols}

    # 1. Check cache
    cached_data = (
        get_historico_diario(
            valid_symbols, range_str, interval, exigir_cobertura=("close",)
        )
        if usar_cache
        else {}
    )
    missing_symbols = [s for s in valid_symbols if s not in cached_data]

    all_results = []

    # Add cached data
    for ticker, data in cached_data.items():
        all_results.append(data)

    if not missing_symbols:
        return all_results

    # 2. Fetch missing data in batches
    queue = []
    batch_size = 15
    for i in range(0, len(missing_symbols), batch_size):
        queue.append((missing_symbols[i : i + batch_size], 4))

    while queue:
        batch, max_divisoes = queue.pop(0)
        if not batch:
            continue

        batch_query = ",".join(
            [
                simbolo_yahoo(t.replace(".SA", ""))
                if not t.endswith(".SA") and not t.startswith("^") and "=" not in t
                else t
                for t in batch
            ]
        )
        url = f"https://query1.finance.yahoo.com/v8/finance/spark?symbols={batch_query}&range={range_str}&interval={interval}"

        try:
            response = fetch_with_retry(url, client=client)
            data = response.json()

            for item in itens_do_spark(data, response):
                symbol = item.get("symbol", "").replace(".SA", "")

                registrar_falha_simbolo("yfinance", symbol, sucesso=True)
                save_historico_diario(
                    pedido.get(symbol, symbol),
                    range_str,
                    interval,
                    json.dumps(item),
                    datetime.now(timezone.utc),
                )
                all_results.append(item)
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 404:
                if len(batch) > 1 and max_divisoes > 0:
                    mid = len(batch) // 2
                    queue.append((batch[:mid], max_divisoes - 1))
                    queue.append((batch[mid:], max_divisoes - 1))
                elif len(batch) == 1:
                    bad_symbol = batch[0].replace(".SA", "")
                    registrar_falha_simbolo("yfinance", bad_symbol, sucesso=False)
                    logger.warning(f"Symbol {bad_symbol} returned 404, isolated.")
            else:
                logger.error(f"Error fetching batch {batch_query} from yfinance: {e}")
        except httpx.HTTPError as e:
            logger.error(f"Error fetching batch {batch_query} from yfinance: {e}")

    return all_results


def simbolo_yahoo(symbol: str) -> str:
    """Ticker da B3 ganha `.SA`; índices (`^BVSP`) e câmbio (`BRL=X`) não."""
    if symbol.startswith("^") or "=" in symbol or "." in symbol:
        return symbol
    return f"{symbol}.SA"


def fetch_historico_diario_yfinance_chart(
    symbol: str,
    range_str: str,
    interval: str,
    client: httpx.Client,
    max_age_minutes: int = 15,
) -> dict | None:
    import json
    from datetime import datetime, timezone
    from app.database import get_historico_diario, save_historico_diario
    from app.database import registrar_falha_simbolo, is_simbolo_suspenso

    if is_simbolo_suspenso("yfinance", symbol):
        return None

    cached_data = get_historico_diario(
        [symbol],
        range_str,
        interval,
        max_age_minutes=max_age_minutes,
        exigir_cobertura=("close", "open", "high", "low", "volume"),
    )
    if symbol in cached_data:
        return cached_data[symbol]

    url = f"https://query2.finance.yahoo.com/v8/finance/chart/{simbolo_yahoo(symbol)}?range={range_str}&interval={interval}"
    try:
        response = fetch_with_retry(url, client=client)
        registrar_falha_simbolo("yfinance", symbol, sucesso=True)
        data = response.json()
        result = data.get("chart", {}).get("result", [])
        if not result:
            return None

        item = result[0]

        spark_like_item = {
            "symbol": symbol,
            "timestamp": item.get("timestamp", []),
            "indicators": {
                "quote": [
                    {
                        "close": item.get("indicators", {})
                        .get("quote", [{}])[0]
                        .get("close", []),
                        "volume": item.get("indicators", {})
                        .get("quote", [{}])[0]
                        .get("volume", []),
                        "open": item.get("indicators", {})
                        .get("quote", [{}])[0]
                        .get("open", []),
                        "high": item.get("indicators", {})
                        .get("quote", [{}])[0]
                        .get("high", []),
                        "low": item.get("indicators", {})
                        .get("quote", [{}])[0]
                        .get("low", []),
                    }
                ]
            },
        }

        agora = datetime.now(timezone.utc)
        save_historico_diario(
            symbol, range_str, interval, json.dumps(spark_like_item), agora
        )
        return spark_like_item
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 404:
            registrar_falha_simbolo("yfinance", symbol, sucesso=False)
            logger.warning(f"Symbol {symbol} returned 404, isolated.")
        else:
            logger.error(f"Error fetching chart {symbol} from yfinance: {e}")
        return None
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 404:
            registrar_falha_simbolo("yfinance", symbol, sucesso=False)
            logger.warning(f"Symbol {symbol} returned 404, isolated.")
        else:
            logger.error(f"Error fetching chart {symbol} from yfinance: {e}")
        return None
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 404:
            registrar_falha_simbolo("yfinance", symbol, sucesso=False)
            logger.warning(f"Symbol {symbol} returned 404, isolated.")
        else:
            logger.error(f"Error fetching chart {symbol} from yfinance: {e}")
        return None
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 404:
            registrar_falha_simbolo("yfinance", symbol, sucesso=False)
            logger.warning(f"Symbol {symbol} returned 404, isolated.")
        else:
            logger.error(f"Error fetching chart {symbol} from yfinance: {e}")
        return None
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 404:
            registrar_falha_simbolo("yfinance", symbol, sucesso=False)
            logger.warning(f"Symbol {symbol} returned 404, isolated.")
        else:
            logger.error(f"Error fetching chart {symbol} from yfinance: {e}")
        return None
    except httpx.HTTPError as e:
        logger.error(f"Error fetching chart {symbol} from yfinance: {e}")
        return None


def fechamento_anterior(
    serie: list[float],
    preco: float | None,
    hoje: bool | str | datetime | None = None,
    meta: dict[str, Any] | None = None,
    datas: list[Any] | None = None,
) -> float | None:
    """Calcula o fechamento regular anterior da série temporal (Specs 134 e 135).

    Regras:
    1. Série válida com >= 2 fechamentos, e última barra é de hoje (em BRT) ou preço atual igual ao último (tol 0,01%):
       retorna serie[-2].
    2. Série com >= 2 fechamentos cuja última barra é de pregão anterior e preço atual difere (antes da abertura):
       retorna serie[-1].
    3. Série com menos de 2 fechamentos: usa meta["previousClose"] ou meta["regularMarketPreviousClose"].
    4. Se ausente, retorna None.
    `chartPreviousClose` nunca entra em nenhum passo pois refere-se ao início da janela histórica.
    """
    valid_closes = [float(c) for c in serie if c is not None]
    if len(valid_closes) >= 2:
        is_hoje = False
        if isinstance(hoje, bool):
            is_hoje = hoje
        elif hoje is not None and datas and len(datas) >= len(valid_closes):
            hoje_str = (
                hoje.strftime("%Y-%m-%d") if hasattr(hoje, "strftime") else str(hoje)
            )
            d_str = (
                datas[-1].strftime("%Y-%m-%d")
                if hasattr(datas[-1], "strftime")
                else str(datas[-1])
            )
            is_hoje = d_str == hoje_str

        is_igual_ultimo = (
            preco is not None
            and preco > 0
            and abs(preco - valid_closes[-1]) / valid_closes[-1] < 0.0001
        )
        if is_hoje or is_igual_ultimo:
            return float(valid_closes[-2])
        else:
            return float(valid_closes[-1])

    if meta:
        meta_prev = meta.get("previousClose") or meta.get("regularMarketPreviousClose")
        if meta_prev is not None:
            return float(meta_prev)

    return None
