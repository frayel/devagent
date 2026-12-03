import json
from datetime import datetime, timezone
from unittest.mock import patch

import pytest

from app.collectors import radar_exaustao_alta
from app.collectors.utils import itens_do_spark
from app.database import ExaustaoAltaData


@patch("app.collectors.radar_exaustao_alta.fetch_historico_diario_yfinance_spark")
def test_coleta_sucesso(mock_fetch):
    mock_fetch.return_value = itens_do_spark(
        {
            "spark": {
                "result": [
                    {
                        "symbol": "PETR4.SA",
                        "response": [
                            {
                                "indicators": {
                                    "quote": [
                                        {
                                            "close": [10.0, 10.3],
                                            "open": [10.0, 10.0],
                                            "high": [
                                                10.0,
                                                11.0,
                                            ],  # corpo=0.3, sombra_sup = 11 - 10.3 = 0.7. 0.7 > 2*0.3
                                        }
                                    ]
                                }
                            }
                        ],
                    },
                    {
                        "symbol": "VALE3.SA",
                        "response": [
                            {
                                "indicators": {
                                    "quote": [
                                        {
                                            "close": [20.0, 20.4],
                                            "open": [20.0, 20.0],
                                            "high": [
                                                20.0,
                                                20.5,
                                            ],  # corpo=0.4, sombra_sup = 20.5 - 20.4 = 0.1.
                                        }
                                    ]
                                }
                            }
                        ],
                    },
                ]
            }
        }
    )

    data = radar_exaustao_alta.fetch_yfinance()
    assert data is not None
    alertas = json.loads(data.alertas_json)
    assert len(alertas) == 1
    assert alertas[0]["ticker"] == "PETR4"


@patch("app.collectors.radar_exaustao_alta.fetch_yfinance")
@patch("app.collectors.radar_exaustao_alta.save_exaustao_alta_data")
def test_collect_and_save(mock_save, mock_fetch):
    mock_fetch.return_value = ExaustaoAltaData(
        timestamp=datetime.now(timezone.utc), alertas_json="[]", fonte="yfinance"
    )
    result = radar_exaustao_alta.collect_and_save()
    assert result is True
    mock_save.assert_called_once()


def _dia(o, h, c):
    return {"open": o, "high": h, "close": c}


def _item_spark(simbolo, dias):
    quote = {k: [d[k] for d in dias] for k in ("open", "high", "close")}
    bruto = {"symbol": simbolo, "response": [{"indicators": {"quote": [quote]}}]}
    return itens_do_spark({"spark": {"result": [bruto]}})[0]


def _item_cache(simbolo, dias):
    # Formato do cache de séries: `indicators` no próprio item, sem `response`.
    quote = {k: [d[k] for d in dias] for k in ("open", "high", "close")}
    return {"symbol": simbolo, "indicators": {"quote": [quote]}}


# Abriu em gap de 4%, foi a 108 e devolveu até 102,5: alta de 2,5% sobre o
# fechamento anterior, corpo de 1,5 e sombra de 5,5. É a exaustão de alta que
# o radar promete; o critério antigo (alta contra a abertura) nunca a via,
# porque com o corpo em 2% da abertura a máxima precisaria estar 6% acima dela.
_GAP_QUE_DEVOLVEU = [_dia(99.0, 100.5, 100.0), _dia(104.0, 108.0, 102.5)]


@patch("app.collectors.radar_exaustao_alta.fetch_historico_diario_yfinance_spark")
def test_alta_e_contra_o_fechamento_anterior(mock_fetch):
    mock_fetch.return_value = [_item_spark("PETR4.SA", _GAP_QUE_DEVOLVEU)]
    alertas = json.loads(radar_exaustao_alta.fetch_yfinance().alertas_json)
    assert [a["ticker"] for a in alertas] == ["PETR4"]
    assert alertas[0]["variacao"] == pytest.approx(2.5)


@patch("app.collectors.radar_exaustao_alta.fetch_historico_diario_yfinance_spark")
def test_item_do_cache_de_series_entra(mock_fetch):
    mock_fetch.return_value = [_item_cache("VALE3", _GAP_QUE_DEVOLVEU)]
    alertas = json.loads(radar_exaustao_alta.fetch_yfinance().alertas_json)
    assert [a["ticker"] for a in alertas] == ["VALE3"]


@patch("app.collectors.radar_exaustao_alta.fetch_historico_diario_yfinance_spark")
def test_sem_dia_anterior_nao_alerta(mock_fetch):
    mock_fetch.return_value = [_item_spark("PETR4.SA", _GAP_QUE_DEVOLVEU[1:])]
    assert json.loads(radar_exaustao_alta.fetch_yfinance().alertas_json) == []
