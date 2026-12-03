"""Radar de Anomalia de Fechamento (spec 066, corrigido na issue #1079).

Compara, no último pregão encerrado, o preço às 16:50 (fechamento da barra de
5 minutos que começa às 16:50, logo antes do leilão) com o fechamento final do
dia. O endpoint `chart` do Yahoo atende um símbolo por chamada: com vários
separados por vírgula ele responde "No data found", e o radar nunca gravou.
Cada papel passa por `fetch_with_retry`, que tenta o MetaTrader 5 antes.

O leilão de ontem não muda durante o pregão de hoje: o resultado completo fica
guardado por dia civil de Brasília, e as rodadas seguintes só o regravam.
"""

import json
import logging
from datetime import date, datetime, time, timedelta, timezone

import httpx

from app.collectors import mt5
from app.collectors.highlights import TICKERS
from app.collectors.utils import fetch_with_retry, simbolo_yahoo
from app.database import save_radar_anomalia_fechamento_data

logger = logging.getLogger(__name__)

BRT = timezone(timedelta(hours=-3))
HORA_ANTES_DO_LEILAO = time(16, 50)
LIMIAR_PCT = 0.5

# dia civil em Brasília -> (alertas, fonte) da última coleta completa
_memo: dict[date, tuple[list[dict], str]] = {}


def anomalia_do_ultimo_pregao(item: dict, hoje: date) -> dict | None:
    """Calcula a anomalia do último pregão anterior a `hoje` num bloco `chart`.

    Devolve None se o bloco não tiver o pregão, a barra das 16:50 ou o
    fechamento; senão devolve o dicionário do alerta (com `diferenca_pct`
    mesmo abaixo do limiar, para quem chama decidir).
    """
    try:
        timestamps = item["timestamp"]
        closes = item["indicators"]["quote"][0]["close"]
    except (KeyError, IndexError, TypeError):
        return None

    barras = [
        (datetime.fromtimestamp(t, BRT), c)
        for t, c in zip(timestamps or [], closes or [])
        if t is not None and c is not None
    ]
    dias = sorted({b[0].date() for b in barras if b[0].date() < hoje})
    if not dias:
        return None
    dia = dias[-1]
    do_dia = [b for b in barras if b[0].date() == dia]
    antes = [c for t, c in do_dia if t.time() <= HORA_ANTES_DO_LEILAO]
    if not antes or len(do_dia) < 2:
        return None
    preco_antes = antes[-1]
    fechamento = do_dia[-1][1]
    if preco_antes == 0:
        return None
    symbol = item.get("meta", {}).get("symbol", "").replace(".SA", "")
    return {
        "ticker": symbol,
        "diferenca_pct": ((fechamento - preco_antes) / preco_antes) * 100,
        "preco_antes": preco_antes,
        "fechamento": fechamento,
    }


def collect_and_save() -> bool:
    hoje = datetime.now(BRT).date()
    if hoje in _memo:
        alertas, fonte = _memo[hoje]
        save_radar_anomalia_fechamento_data(json.dumps(alertas), fonte)
        return True

    parsed_results = []
    respondidos = 0
    falhas = 0

    with httpx.Client(timeout=10.0) as client:
        for ticker in TICKERS:
            url = (
                "https://query1.finance.yahoo.com/v8/finance/chart/"
                f"{simbolo_yahoo(ticker)}?range=2d&interval=5m"
            )
            try:
                data = fetch_with_retry(url, client=client).json()
                item = (data.get("chart", {}).get("result") or [None])[0]
            except Exception as e:  # noqa: BLE001 - um papel não derruba o radar
                logger.error(
                    f"Erro ao buscar radar_anomalia_fechamento de {ticker}: {e}"
                )
                falhas += 1
                continue
            if not item:
                falhas += 1
                continue
            respondidos += 1
            alerta = anomalia_do_ultimo_pregao(item, hoje)
            if alerta and abs(alerta["diferenca_pct"]) > LIMIAR_PCT:
                parsed_results.append(alerta)

    if respondidos == 0:
        return False

    parsed_results.sort(key=lambda x: abs(x["diferenca_pct"]), reverse=True)
    alertas = parsed_results[:5]
    fonte = mt5.fonte_efetiva("yfinance")
    # Grava mesmo sem anomalia: o card diz "sem anomalias" em vez de sumir.
    save_radar_anomalia_fechamento_data(json.dumps(alertas), fonte)
    if falhas == 0:
        _memo.clear()
        _memo[hoje] = (alertas, fonte)
    return True
