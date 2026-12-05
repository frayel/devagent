import json
import logging
from datetime import datetime, timezone

import httpx

from app.database import RadarAnomaliasSpreadData, save_radar_anomalias_spread_data
from app.collectors.utils import (
    completar_pelo_chart,
    fetch_with_retry,
    itens_do_spark,
    valor_do_dia,
)
from app.collectors.highlights import TICKERS

logger = logging.getLogger(__name__)

CESTA_LIQUIDEZ = TICKERS[:10]


def _tem_faixa(item: dict) -> bool:
    meta = item.get("meta") or {}
    return (
        meta.get("regularMarketDayHigh") is not None
        and meta.get("regularMarketDayLow") is not None
    )


def fetch_yfinance() -> RadarAnomaliasSpreadData | None:
    parsed_results = []
    tickers_str = ",".join([f"{t}.SA" for t in CESTA_LIQUIDEZ])
    url = f"https://query1.finance.yahoo.com/v8/finance/spark?symbols={tickers_str}&range=1d&interval=1d"
    try:
        with httpx.Client(timeout=10.0) as client:
            response = fetch_with_retry(url, client=client)
            data = response.json()
            itens = itens_do_spark(data, response)
            # O spark plano do Yahoo não traz máxima nem mínima: o papel sem
            # elas no `meta` completa pelo `chart` (BACKLOG, Correções).
            com_faixa = [i for i in itens if _tem_faixa(i)]
            sem_faixa = [i for i in itens if not _tem_faixa(i)]
            itens = com_faixa + completar_pelo_chart(
                sem_faixa, ("high", "low"), "1d", "1d", client
            )
        for item in itens:
            ask = valor_do_dia(item, "regularMarketDayHigh", "high")
            bid = valor_do_dia(item, "regularMarketDayLow", "low")

            if ask is None or bid is None or bid == 0:
                continue

            spread_percent = ((ask - bid) / bid) * 100

            if spread_percent > 0.5:
                parsed_results.append(
                    {
                        "ticker": item.get("symbol", "").replace(".SA", ""),
                        "spread_percent": spread_percent,
                    }
                )

        parsed_results.sort(key=lambda x: x["spread_percent"], reverse=True)
        top5 = parsed_results[:5]

        return RadarAnomaliasSpreadData(
            timestamp=datetime.now(timezone.utc),
            alertas_json=json.dumps(top5),
            fonte="yfinance",
        )
    except (httpx.HTTPError, ValueError) as e:
        logger.error(f"Error fetching anomalias spread from yfinance: {e}")
        return None


def collect_and_save() -> bool:
    logger.info("Starting anomalias spread collection...")
    data = fetch_yfinance()

    if data:
        save_radar_anomalias_spread_data(data)
        logger.info("Saved anomalias spread data.")
        return True
    else:
        logger.error("Failed to collect anomalias spread data.")
        return False
