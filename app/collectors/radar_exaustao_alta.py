import json
import logging
import sys
from datetime import datetime, timezone

import httpx

from app.collectors import mt5
from app.collectors.highlights import TICKERS
from app.collectors.utils import (
    completar_pelo_chart,
    fetch_historico_diario_yfinance_spark,
)
from app.database import ExaustaoAltaData, save_exaustao_alta_data

logger = logging.getLogger(__name__)


def _barras_validas(item: dict) -> list[tuple[float, float, float]]:
    """(abertura, máxima, fechamento) de cada dia completo do item.

    O item vem no formato plano de `fetch_historico_diario_yfinance_spark`.
    """
    try:
        quote = item["indicators"]["quote"][0]
        opens, highs, closes = quote["open"], quote["high"], quote["close"]
    except (KeyError, IndexError, TypeError):
        return []
    return [
        (o, h, c)
        for o, h, c in zip(opens or [], highs or [], closes or [])
        if o is not None and h is not None and c is not None
    ]


def fetch_yfinance() -> ExaustaoAltaData | None:
    parsed_results = []
    successful_fetches = 0
    avaliados = 0

    with httpx.Client(timeout=10.0) as client:
        try:
            results = completar_pelo_chart(
                fetch_historico_diario_yfinance_spark(TICKERS, "5d", "1d", client),
                ("open", "high", "close"),
                "5d",
                "1d",
                client,
            )
            for item in results:
                symbol = item.get("symbol", "").replace(".SA", "")
                barras = _barras_validas(item)
                if barras:
                    avaliados += 1
                if len(barras) < 2:
                    continue

                fechamento_anterior = barras[-2][2]
                open_, high, close = barras[-1]
                if not fechamento_anterior:
                    continue

                # Issue #1079: a alta do dia é contra o fechamento anterior. Contra
                # a abertura, o corpo de 2% exigia máxima 6% acima dela, e o radar
                # ficou escondido em 100% das coletas.
                variacao = (close / fechamento_anterior) - 1
                if variacao < 0.02:
                    continue

                corpo = abs(close - open_)
                sombra_superior = high - max(open_, close)

                if sombra_superior >= 2 * corpo:
                    parsed_results.append(
                        {
                            "ticker": symbol,
                            "variacao": variacao * 100,
                        }
                    )
            # Issue #1104: sem nenhum papel com abertura, máxima e fechamento, o
            # card diria "sem exaustão hoje" sem ter avaliado papel algum.
            if avaliados:
                successful_fetches += 1
        except httpx.HTTPError as e:
            logger.error(f"Error fetching from yfinance: {e}")

    if successful_fetches == 0:
        return None

    parsed_results.sort(key=lambda x: -x["variacao"])
    return ExaustaoAltaData(
        timestamp=datetime.now(timezone.utc),
        alertas_json=json.dumps(parsed_results),
        fonte=mt5.fonte_efetiva("yfinance"),
    )


def collect_and_save() -> bool:
    logger.info("Starting exaustao alta collection...")
    data = fetch_yfinance()
    if data:
        save_exaustao_alta_data(data)
        logger.info("Saved exaustao alta data.")
        return True
    logger.info("No exaustao alta data found or failed to collect.")
    return False


if __name__ == "__main__":
    if not collect_and_save():
        sys.exit(1)
