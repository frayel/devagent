from datetime import date, datetime, timedelta, timezone

from app.calendario import BRT, e_pregao

# Carteira Teórica do Ibovespa vigente
# Fonte: https://www.b3.com.br/pt_br/market-data-e-indices/indices/indices-amplo/indice-ibovespa-ibovespa-composicao-da-carteira.htm

COMPOSICAO_VIGENTE_ATE = date(2026, 12, 30)
CARTEIRA_CONFERIDA_EM = date(2026, 9, 2)
COMPOSICAO_INICIO = date(2026, 9, 2)
FONTE_URL = "https://www.b3.com.br/pt_br/market-data-e-indices/indices/indices-amplo/indice-ibovespa-ibovespa-composicao-da-carteira.htm"

CARTEIRA_IBOVESPA = [
    "BRAV3",
    "ALOS3",
    "ALPA4",
    "ABEV3",
    "AZZA3",
    "ASAI3",
    "B3SA3",
    "BBSE3",
    "BBDC3",
    "BBDC4",
    "BRAP4",
    "BBAS3",
    "BRKM5",
    "MBRF3",
    "BPAC11",
    "CXSE3",
    "MOTV3",
    "CMIG4",
    "COGN3",
    "CPLE3",
    "CSAN3",
    "CPFE3",
    "CMIN3",
    "CVCB3",
    "CYRE3",
    "DXCO3",
    "EGIE3",
    "EMBJ3",
    "ENGI11",
    "ENEV3",
    "EQTL3",
    "YDUQ3",
    "EZTC3",
    "FLRY3",
    "GGBR4",
    "GOAU4",
    "NATU3",
    "HAPV3",
    "HYPE3",
    "IGTI11",
    "ITSA4",
    "ITUB4",
    "KLBN11",
    "RENT3",
    "LREN3",
    "LWSA3",
    "MGLU3",
    "BEEF3",
    "MRVE3",
    "MULT3",
    "PCAR3",
    "PETR3",
    "PETR4",
    "PRIO3",
    "RADL3",
    "RAIZ4",
    "RDOR3",
    "RAIL3",
    "SBSP3",
    "SANB11",
    "SMTO3",
    "CSNA3",
    "SLCE3",
    "SUZB3",
    "TAEE11",
    "VIVT3",
    "TIMS3",
    "TOTS3",
    "UGPA3",
    "USIM5",
    "VALE3",
    "VAMO3",
    "VBBR3",
    "WEGE3",
    "BHIA3",
]

MAPA_NOMES_TICKERS = {
    # Amostra para testes, não requer mapeamento exaustivo no MVP
    "Petrobras": ["PETR3", "PETR4"],
    "Vale": ["VALE3"],
    "Itaú": ["ITUB4"],
}


def inicio_proxima_vigencia() -> date:
    """Primeiro pregão depois de COMPOSICAO_VIGENTE_ATE: quando a carteira nova entra em uso."""
    dia = COMPOSICAO_VIGENTE_ATE + timedelta(days=1)
    while not e_pregao(dia):
        dia += timedelta(days=1)
    return dia


def composicao_esta_desatualizada(hoje: date | None = None) -> bool:
    """Verdadeiro a partir do primeiro pregão da vigência seguinte (dia em BRT, spec 204)."""
    if hoje is None:
        hoje = datetime.now(timezone.utc).astimezone(BRT).date()
    return hoje >= inicio_proxima_vigencia()
