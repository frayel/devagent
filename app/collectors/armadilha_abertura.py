import json
import logging
from datetime import datetime, timezone

from app.collectors.highlights import TICKERS
from app.collectors import mt5
from app.collectors.utils import (
    completar_pelo_chart,
    fetch_with_retry,
    itens_do_spark,
)
from app.database import ArmadilhaAberturaData, save_armadilha_abertura_data

logger = logging.getLogger(__name__)


def collect_and_save() -> bool:
    alertas = []

    batch_size = 15
    batches = [TICKERS[i : i + batch_size] for i in range(0, len(TICKERS), batch_size)]

    try:
        import httpx

        with httpx.Client(timeout=10.0) as client:
            for batch in batches:
                tickers_str = ",".join([f"{t}.SA" for t in batch])
                url = f"https://query1.finance.yahoo.com/v8/finance/spark?symbols={tickers_str}&range=2d&interval=1d"

                resp = fetch_with_retry(url, client=client)
                data = resp.json()

                # O spark plano do Yahoo só traz fechamentos: abertura e máxima
                # vêm do `chart` do papel (BACKLOG, Correções).
                itens = completar_pelo_chart(
                    itens_do_spark(data, resp),
                    ("open", "high", "close"),
                    "2d",
                    "1d",
                    client,
                )
                for result in itens:
                    symbol = result.get("symbol", "").replace(".SA", "")
                    quotes = (result.get("indicators") or {}).get("quote") or [{}]
                    indicators = quotes[0] or {}

                    closes = indicators.get("close", [])
                    opens = indicators.get("open", [])
                    highs = indicators.get("high", [])

                    if not closes or not opens or not highs or len(closes) < 2:
                        continue

                    high_ontem = highs[-2]
                    close_ontem = closes[-2]
                    open_hoje = opens[-1]
                    close_hoje = closes[-1]

                    if (
                        high_ontem is None
                        or close_ontem is None
                        or open_hoje is None
                        or close_hoje is None
                    ):
                        continue

                    if high_ontem > 0 and (open_hoje - high_ontem) / high_ontem > 0.01:
                        if close_hoje < close_ontem:
                            alertas.append(
                                {"ticker": symbol, "preco_atual": round(close_hoje, 2)}
                            )

        alertas = alertas[:3]

    except Exception as e:
        logger.error(f"Falha ao coletar armadilha_abertura no yfinance: {e}")
        return False

    save_armadilha_abertura_data(
        ArmadilhaAberturaData(
            timestamp=datetime.now(timezone.utc),
            alertas_json=json.dumps(alertas),
            fonte=mt5.fonte_efetiva("yfinance"),
        )
    )
    return True
