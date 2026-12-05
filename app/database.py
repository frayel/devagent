import sqlite3
import json
from dataclasses import dataclass, fields
import os
from datetime import date, datetime, time, timezone
from app.calendario import BRT

DB_PATH = os.environ.get("DATABASE_PATH", "data.db")


@dataclass
class IbovespaData:
    timestamp: datetime
    current_price: float
    previous_close: float
    history_json: str
    fonte: str = "yfinance"
    mm21: float | None = None
    mm200: float | None = None


@dataclass
class HighlightsData:
    timestamp: datetime
    highs_json: str
    lows_json: str
    fonte: str = "yfinance"
    up_count: int | None = None
    down_count: int | None = None
    total_count: int | None = None
    em_revisao_json: str = "[]"
    pregao_data: str | None = None
    ausentes_count: int = 0
    ausentes_json: str = "[]"
    media_simples_pct: float | None = None
    media_simples_n: int | None = None


@dataclass
class SensibilidadeJurosData:
    timestamp: datetime
    alertas_json: str
    fonte: str = "yfinance"


@dataclass
@dataclass
class RadarAnomaliaFechamentoData:
    timestamp: datetime
    alertas_json: str
    fonte: str = "yfinance"


@dataclass
class DolarCorrelationData:
    timestamp: datetime
    positivas_json: str
    negativas_json: str
    fonte: str = "yfinance"


@dataclass
class FatorMolaData:
    timestamp: datetime
    top3_json: str
    fonte: str = "yfinance"


@dataclass
class EscudoQuedasData:
    timestamp: datetime
    top3_json: str
    fonte: str = "yfinance"


@dataclass
class ForcaRelativaData:
    timestamp: datetime
    maior_json: str
    menor_json: str
    fonte: str = "yfinance"


@dataclass
class AtrasadasRallyData:
    timestamp: datetime
    rally_valido: bool
    top3_json: str
    fonte: str


@dataclass
class CoesaoData:
    timestamp: datetime
    concordantes: int
    total: int
    fonte: str = "yfinance"


@dataclass
class VolumeAlertsData:
    timestamp: datetime
    alerts_json: str
    fonte: str = "yfinance"


@dataclass
class ConcentracaoData:
    timestamp: datetime
    resumo_json: str
    top3_json: str
    fonte: str = "yfinance"


@dataclass
class VariacaoSubitaData:
    timestamp: datetime
    alertas_json: str
    fonte: str = "yfinance"


@dataclass
class ConcentracaoSetorialData:
    timestamp: datetime
    setor_destaque: str
    variacao_media: float
    fonte: str = "yfinance"
    setor_lider_volume: str = ""
    volume_lider: float = 0.0


@dataclass
class ApetiteRiscoData:
    timestamp: datetime
    estado: str
    diferenca: float
    fonte: str = "yfinance"


@dataclass
class ConcentracaoOrdensData:
    timestamp: datetime
    alertas_json: str
    fonte: str = "yfinance"


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


@dataclass
class RelogioVolatilidadeData:
    id: int
    timestamp: datetime
    alertas_json: str
    fonte: str


@dataclass
class ScannerCapitulacaoData:
    timestamp: datetime
    alertas_json: str
    fonte: str


@dataclass
class MareData:
    """Maré do mercado (spec 027). Componente ausente fica None."""

    timestamp: datetime
    valor: int
    fluxo: float | None
    calma: float | None
    volume: float | None
    historico_json: str
    fonte: str
    # Heatmap da spec 123. Snapshots gravados antes dela não têm o campo.
    ativos_json: str = "[]"


@dataclass
class RotacaoCapitalData:
    timestamp: datetime
    estado: str
    var_bancos: float
    var_commodities: float
    fonte: str


@dataclass
class VolatilidadeSilenciosaData:
    timestamp: datetime
    alertas_json: str
    fonte: str = "yfinance"


def save_volatilidade_silenciosa_data(data: VolatilidadeSilenciosaData) -> None:
    from app.banco import gravar_snapshot

    hoje = data.timestamp.astimezone(BRT).date()
    payload = data.__dict__.copy()
    payload["timestamp"] = payload["timestamp"].isoformat()
    gravar_snapshot("volatilidade_silenciosa", hoje, "ao_vivo", data.fonte, payload)


def get_latest_volatilidade_silenciosa_data() -> VolatilidadeSilenciosaData | None:
    from app.banco import ler_snapshot
    from datetime import datetime

    payload = ler_snapshot("volatilidade_silenciosa")
    if not payload:
        return None

    payload_copy = payload.copy()
    if "timestamp" in payload_copy:
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])

    return VolatilidadeSilenciosaData(**payload_copy)


@dataclass
class EsforcoResultadoData:
    timestamp: datetime
    alertas_json: str
    fonte: str = "yfinance"


def save_esforco_resultado_data(data: EsforcoResultadoData) -> None:
    from app.banco import gravar_snapshot

    hoje = data.timestamp.astimezone(BRT).date()
    payload = data.__dict__.copy()
    payload["timestamp"] = payload["timestamp"].isoformat()
    gravar_snapshot(
        "esforco_resultado",
        hoje,
        "ao_vivo",
        getattr(data, "fonte", "yfinance"),
        payload,
    )


def get_latest_esforco_resultado_data() -> EsforcoResultadoData | None:
    from app.banco import ler_snapshot
    from datetime import datetime

    payload = ler_snapshot("esforco_resultado")
    if not payload:
        return None

    payload_copy = payload.copy()
    if "timestamp" in payload_copy:
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])

    return EsforcoResultadoData(**payload_copy)


def init_db() -> None:
    from app.banco import init_db as init_banco, DBInacessivelError

    try:
        init_banco()
    except DBInacessivelError:
        return
    conn = get_connection()
    cursor = conn.cursor()
    cursor.executescript("""
        CREATE TABLE IF NOT EXISTS consultor_fila_materias (
            guid TEXT PRIMARY KEY,
            titulo TEXT NOT NULL,
            descricao TEXT NOT NULL,
            conteudo TEXT NOT NULL,
            data_publicacao TEXT NOT NULL,
            link TEXT NOT NULL,
            tickers_citados TEXT NOT NULL,
            criado_em TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_consultor_fila_materias_criado_em
        ON consultor_fila_materias(criado_em DESC);
    """)
    try:
        cursor.execute(
            "ALTER TABLE consultor_fila_materias ADD COLUMN processada INTEGER DEFAULT 0"
        )
    except Exception:
        pass
    cursor.executescript("""
        CREATE TABLE IF NOT EXISTS consultor_opinioes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guid TEXT NOT NULL,
            ticker TEXT NOT NULL,
            casa TEXT NOT NULL,
            recomendacao TEXT NOT NULL,
            preco_alvo TEXT,
            resumo TEXT NOT NULL,
            trecho TEXT NOT NULL,
            data_materia TEXT NOT NULL,
            link TEXT NOT NULL,
            extraida_em TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS consultor_opinioes_status (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            status TEXT NOT NULL,
            motivo TEXT,
            desde TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS consultor_llm_uso (
            data TEXT PRIMARY KEY,
            chamadas INTEGER NOT NULL
        );
    """)
    conn.commit()
    conn.close()


def save_ibovespa_data(data: IbovespaData) -> None:
    from app.banco import gravar_snapshot

    hoje = data.timestamp.astimezone(BRT).date()
    payload = {
        "timestamp": data.timestamp.isoformat(),
        "current_price": data.current_price,
        "previous_close": data.previous_close,
        "history_json": data.history_json,
        "fonte": data.fonte,
        "mm21": data.mm21,
        "mm200": data.mm200,
    }
    gravar_snapshot("ibovespa", hoje, "ao_vivo", data.fonte, payload)


def get_latest_ibovespa_data() -> IbovespaData | None:
    from app.banco import ler_snapshot
    from datetime import datetime

    payload = ler_snapshot("ibovespa")
    if payload:
        return IbovespaData(
            timestamp=datetime.fromisoformat(payload["timestamp"]),
            current_price=payload["current_price"],
            previous_close=payload["previous_close"],
            history_json=payload["history_json"],
            fonte=payload["fonte"],
            mm21=payload.get("mm21"),
            mm200=payload.get("mm200"),
        )
    return None


def save_highlights_data(data: HighlightsData) -> None:
    from app.banco import gravar_snapshot

    hoje = data.timestamp.astimezone(BRT).date()
    payload = {
        "timestamp": data.timestamp.isoformat(),
        "highs_json": data.highs_json,
        "lows_json": data.lows_json,
        "fonte": data.fonte,
        "up_count": data.up_count,
        "down_count": data.down_count,
        "total_count": data.total_count,
        "em_revisao_json": getattr(data, "em_revisao_json", "[]"),
        "pregao_data": getattr(data, "pregao_data", None),
        "ausentes_count": getattr(data, "ausentes_count", 0),
        "ausentes_json": getattr(data, "ausentes_json", "[]"),
        "media_simples_pct": data.media_simples_pct,
        "media_simples_n": data.media_simples_n,
    }
    gravar_snapshot("maiores_altas_baixas", hoje, "ao_vivo", data.fonte, payload)


def get_latest_highlights_data() -> HighlightsData | None:
    from app.banco import ler_snapshot
    from datetime import datetime

    payload = ler_snapshot("maiores_altas_baixas")
    if payload:
        return HighlightsData(
            timestamp=datetime.fromisoformat(payload["timestamp"]),
            highs_json=payload["highs_json"],
            lows_json=payload["lows_json"],
            fonte=payload["fonte"],
            up_count=payload.get("up_count"),
            down_count=payload.get("down_count"),
            total_count=payload.get("total_count"),
            em_revisao_json=payload.get("em_revisao_json", "[]"),
            pregao_data=payload.get("pregao_data"),
            ausentes_count=payload.get("ausentes_count", 0),
            ausentes_json=payload.get("ausentes_json", "[]"),
            media_simples_pct=payload.get("media_simples_pct"),
            media_simples_n=payload.get("media_simples_n"),
        )
    return None


def save_volume_alerts_data(data: VolumeAlertsData) -> None:
    from app.banco import gravar_snapshot

    hoje = data.timestamp.astimezone(BRT).date()
    payload = data.__dict__.copy()
    payload["timestamp"] = payload["timestamp"].isoformat()
    gravar_snapshot("volume_alerts", hoje, "ao_vivo", data.fonte, payload)


def get_latest_volume_alerts_data() -> VolumeAlertsData | None:
    from app.banco import ler_snapshot
    from datetime import datetime

    payload = ler_snapshot("volume_alerts")
    if not payload:
        return None

    payload_copy = payload.copy()
    if "timestamp" in payload_copy:
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])

    return VolumeAlertsData(**payload_copy)


def save_dolar_correlation_data(data: DolarCorrelationData) -> None:
    from app.banco import gravar_snapshot

    hoje = data.timestamp.astimezone(BRT).date()
    payload = data.__dict__.copy()
    payload["timestamp"] = payload["timestamp"].isoformat()
    gravar_snapshot(
        "dolar_correlation",
        hoje,
        "ao_vivo",
        getattr(data, "fonte", "yfinance"),
        payload,
    )


def get_latest_dolar_correlation_data() -> DolarCorrelationData | None:
    from app.banco import ler_snapshot
    from datetime import datetime

    payload = ler_snapshot("dolar_correlation")
    if not payload:
        return None

    payload_copy = payload.copy()
    if "timestamp" in payload_copy:
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])

    return DolarCorrelationData(**payload_copy)


def save_fator_mola_data(data: FatorMolaData) -> None:
    from app.banco import gravar_snapshot

    payload = data.__dict__.copy()
    payload["timestamp"] = payload["timestamp"].isoformat()
    gravar_snapshot("fator_mola", data.timestamp.date(), "ao_vivo", data.fonte, payload)


def save_scanner_capitulacao_data(data: ScannerCapitulacaoData) -> None:
    from app.banco import gravar_snapshot

    hoje = data.timestamp.astimezone(BRT).date()
    payload = data.__dict__.copy()
    payload["timestamp"] = payload["timestamp"].isoformat()
    gravar_snapshot("scanner_capitulacao", hoje, "ao_vivo", data.fonte, payload)


def get_latest_scanner_capitulacao_data() -> ScannerCapitulacaoData | None:
    from app.banco import ler_snapshot
    from datetime import datetime

    payload = ler_snapshot("scanner_capitulacao")
    if not payload:
        return None

    payload_copy = payload.copy()
    if "timestamp" in payload_copy:
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])

    return ScannerCapitulacaoData(**payload_copy)


def save_forca_relativa_data(data: ForcaRelativaData) -> None:
    from app.banco import gravar_snapshot

    payload = data.__dict__.copy()
    payload["timestamp"] = payload["timestamp"].isoformat()
    gravar_snapshot(
        "forca_relativa", data.timestamp.date(), "ao_vivo", data.fonte, payload
    )


def get_latest_forca_relativa_data() -> ForcaRelativaData | None:
    from app.banco import ler_snapshot

    payload = ler_snapshot("forca_relativa")
    if not payload:
        return None
    payload_copy = dict(payload)
    if isinstance(payload_copy.get("timestamp"), str):
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])
    return ForcaRelativaData(**payload_copy)


def save_escudo_quedas_data(data: EscudoQuedasData) -> None:
    from app.banco import gravar_snapshot

    hoje = data.timestamp.astimezone(BRT).date()
    payload = data.__dict__.copy()
    payload["timestamp"] = payload["timestamp"].isoformat()
    gravar_snapshot(
        "escudo_quedas", hoje, "ao_vivo", getattr(data, "fonte", "yfinance"), payload
    )


def get_latest_escudo_quedas_data() -> EscudoQuedasData | None:
    from app.banco import ler_snapshot
    from datetime import datetime

    payload = ler_snapshot("escudo_quedas")
    if not payload:
        return None

    payload_copy = payload.copy()
    if "timestamp" in payload_copy:
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])

    return EscudoQuedasData(**payload_copy)


def save_coesao_data(data: CoesaoData) -> None:
    from app.banco import gravar_snapshot

    hoje = data.timestamp.astimezone(BRT).date()
    payload = data.__dict__.copy()
    payload["timestamp"] = payload["timestamp"].isoformat()
    gravar_snapshot("coesao", hoje, "ao_vivo", data.fonte, payload)


def get_latest_coesao_data() -> CoesaoData | None:
    from app.banco import ler_snapshot
    from datetime import datetime

    payload = ler_snapshot("coesao")
    if not payload:
        return None

    payload_copy = payload.copy()
    if "timestamp" in payload_copy:
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])

    return CoesaoData(**payload_copy)


def save_atrasadas_rally_data(data: AtrasadasRallyData) -> None:
    from app.banco import gravar_snapshot

    hoje = data.timestamp.astimezone(BRT).date()
    payload = data.__dict__.copy()
    payload["timestamp"] = payload["timestamp"].isoformat()
    gravar_snapshot("atrasadas_rally", hoje, "ao_vivo", data.fonte, payload)


def get_latest_atrasadas_rally_data() -> AtrasadasRallyData | None:
    from app.banco import ler_snapshot
    from datetime import datetime

    payload = ler_snapshot("atrasadas_rally")
    if not payload:
        return None

    payload_copy = payload.copy()
    if "timestamp" in payload_copy:
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])

    return AtrasadasRallyData(**payload_copy)


def save_concentracao_data(data: ConcentracaoData) -> None:
    from app.banco import gravar_snapshot

    hoje = data.timestamp.astimezone(BRT).date()
    payload = data.__dict__.copy()
    payload["timestamp"] = payload["timestamp"].isoformat()
    gravar_snapshot("concentracao", hoje, "ao_vivo", data.fonte, payload)


def save_concentracao_vendedora_data(data: ConcentracaoData) -> None:
    from app.banco import gravar_snapshot

    hoje = data.timestamp.astimezone(BRT).date()
    payload = data.__dict__.copy()
    payload["timestamp"] = payload["timestamp"].isoformat()
    gravar_snapshot("concentracao_vendedora", hoje, "ao_vivo", data.fonte, payload)


def get_latest_concentracao_vendedora_data() -> ConcentracaoData | None:
    from app.banco import ler_snapshot
    from datetime import datetime

    payload = ler_snapshot("concentracao_vendedora")
    if not payload:
        return None

    payload_copy = payload.copy()
    if "timestamp" in payload_copy:
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])

    return ConcentracaoData(**payload_copy)


def get_latest_concentracao_data() -> ConcentracaoData | None:
    from app.banco import ler_snapshot
    from datetime import datetime

    payload = ler_snapshot("concentracao")
    if not payload:
        return None

    payload_copy = payload.copy()
    if "timestamp" in payload_copy:
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])

    return ConcentracaoData(**payload_copy)


def save_variacao_subita_data(data: VariacaoSubitaData) -> None:
    from app.banco import gravar_snapshot

    hoje = data.timestamp.astimezone(BRT).date()
    payload = data.__dict__.copy()
    payload["timestamp"] = payload["timestamp"].isoformat()
    gravar_snapshot("variacao_subita", hoje, "ao_vivo", data.fonte, payload)


def get_latest_variacao_subita_data() -> VariacaoSubitaData | None:
    from app.banco import ler_snapshot
    from datetime import datetime

    payload = ler_snapshot("variacao_subita")
    if not payload:
        return None

    payload_copy = payload.copy()
    if "timestamp" in payload_copy:
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])

    return VariacaoSubitaData(**payload_copy)


def save_concentracao_setorial_data(data: ConcentracaoSetorialData) -> None:
    from app.banco import gravar_snapshot

    hoje = data.timestamp.astimezone(BRT).date()
    payload = data.__dict__.copy()
    payload["timestamp"] = payload["timestamp"].isoformat()
    gravar_snapshot("concentracao_setorial", hoje, "ao_vivo", data.fonte, payload)


def get_latest_concentracao_setorial_data() -> ConcentracaoSetorialData | None:
    from app.banco import ler_snapshot
    from datetime import datetime

    payload = ler_snapshot("concentracao_setorial")
    if not payload:
        return None

    payload_copy = payload.copy()
    if "timestamp" in payload_copy:
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])

    return ConcentracaoSetorialData(**payload_copy)


def save_apetite_risco_data(data: ApetiteRiscoData) -> None:
    from app.banco import gravar_snapshot

    hoje = data.timestamp.astimezone(BRT).date()
    payload = data.__dict__.copy()
    payload["timestamp"] = payload["timestamp"].isoformat()
    gravar_snapshot("apetite_risco", hoje, "ao_vivo", data.fonte, payload)


def get_latest_apetite_risco_data() -> ApetiteRiscoData | None:
    from app.banco import ler_snapshot
    from datetime import datetime

    payload = ler_snapshot("apetite_risco")
    if not payload:
        return None

    payload_copy = payload.copy()
    if "timestamp" in payload_copy:
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])

    return ApetiteRiscoData(**payload_copy)


def save_rotacao_capital_data(data: RotacaoCapitalData) -> None:
    from app.banco import gravar_snapshot

    hoje = data.timestamp.astimezone(BRT).date()
    payload = data.__dict__.copy()
    payload["timestamp"] = payload["timestamp"].isoformat()
    gravar_snapshot("rotacao_capital", hoje, "ao_vivo", data.fonte, payload)


def get_latest_rotacao_capital_data() -> RotacaoCapitalData | None:
    from app.banco import ler_snapshot
    from datetime import datetime

    payload = ler_snapshot("rotacao_capital")
    if not payload:
        return None

    payload_copy = payload.copy()
    if "timestamp" in payload_copy:
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])

    return RotacaoCapitalData(**payload_copy)


@dataclass
class FacaCaindoData:
    timestamp: datetime
    alertas_json: str
    fonte: str = "yfinance"


def save_faca_caindo_data(data: FacaCaindoData) -> None:
    from app.banco import gravar_snapshot

    hoje = data.timestamp.astimezone(BRT).date()
    payload = data.__dict__.copy()
    payload["timestamp"] = payload["timestamp"].isoformat()
    gravar_snapshot(
        "faca_caindo", hoje, "ao_vivo", getattr(data, "fonte", "yfinance"), payload
    )


def get_latest_faca_caindo_data() -> FacaCaindoData | None:
    from app.banco import ler_snapshot
    from datetime import datetime

    payload = ler_snapshot("faca_caindo")
    if not payload:
        return None

    payload_copy = payload.copy()
    if "timestamp" in payload_copy:
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])

    return FacaCaindoData(**payload_copy)


@dataclass
class CompradoresFundoData:
    timestamp: datetime
    alertas_json: str
    fonte: str = "yfinance"


def save_compradores_fundo_data(data: CompradoresFundoData) -> None:
    from app.banco import gravar_snapshot

    hoje = data.timestamp.astimezone(BRT).date()
    payload = data.__dict__.copy()
    payload["timestamp"] = payload["timestamp"].isoformat()
    gravar_snapshot("compradores_fundo", hoje, "ao_vivo", data.fonte, payload)


def get_latest_compradores_fundo_data() -> CompradoresFundoData | None:
    from app.banco import ler_snapshot
    from datetime import datetime

    payload = ler_snapshot("compradores_fundo")
    if not payload:
        return None

    payload_copy = payload.copy()
    if "timestamp" in payload_copy:
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])

    return CompradoresFundoData(**payload_copy)


@dataclass
class ArmadilhaAberturaData:
    timestamp: datetime
    alertas_json: str
    fonte: str = "yfinance"


def save_armadilha_abertura_data(data: ArmadilhaAberturaData) -> None:
    from app.banco import gravar_snapshot

    hoje = data.timestamp.astimezone(BRT).date()
    payload = data.__dict__.copy()
    payload["timestamp"] = payload["timestamp"].isoformat()
    gravar_snapshot("armadilha_abertura", hoje, "ao_vivo", data.fonte, payload)


def get_latest_armadilha_abertura_data() -> ArmadilhaAberturaData | None:
    from app.banco import ler_snapshot
    from datetime import datetime

    payload = ler_snapshot("armadilha_abertura")
    if not payload:
        return None

    payload_copy = payload.copy()
    if "timestamp" in payload_copy:
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])

    return ArmadilhaAberturaData(**payload_copy)


@dataclass
class SobrevivenciaSemanalData:
    timestamp: datetime
    alertas_json: str
    fonte: str = "yfinance"


def save_sobrevivencia_semanal_data(data: SobrevivenciaSemanalData) -> None:
    from app.banco import gravar_snapshot

    hoje = data.timestamp.astimezone(BRT).date()
    payload = data.__dict__.copy()
    payload["timestamp"] = payload["timestamp"].isoformat()
    gravar_snapshot("sobrevivencia_semanal", hoje, "ao_vivo", data.fonte, payload)


def get_latest_sobrevivencia_semanal_data() -> SobrevivenciaSemanalData | None:
    from app.banco import ler_snapshot
    from datetime import datetime

    payload = ler_snapshot("sobrevivencia_semanal")
    if not payload:
        return None

    payload_copy = payload.copy()
    if "timestamp" in payload_copy:
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])

    return SobrevivenciaSemanalData(**payload_copy)


def save_mare_data(data: MareData) -> None:
    from app.banco import gravar_snapshot

    payload = data.__dict__.copy()
    payload["timestamp"] = payload["timestamp"].isoformat()
    gravar_snapshot("mare", data.timestamp.date(), "ao_vivo", data.fonte, payload)


def get_latest_mare_data() -> MareData | None:
    from app.banco import ler_snapshot

    payload = ler_snapshot("mare")
    if not payload:
        return None
    # Só os campos que a dataclass conhece: snapshot de outra versão do
    # coletor (campo novo ou removido) não pode derrubar a página (#592).
    campos = {f.name for f in fields(MareData)}
    payload_copy = {k: v for k, v in payload.items() if k in campos}
    if isinstance(payload_copy.get("timestamp"), str):
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])
    return MareData(**payload_copy)


@dataclass
class AnomaliaPesoData:
    timestamp: datetime
    alertas_json: str
    fonte: str = "yfinance"


def save_anomalia_peso_data(data: AnomaliaPesoData) -> None:
    from app.banco import gravar_snapshot

    hoje = data.timestamp.astimezone(BRT).date()
    payload = data.__dict__.copy()
    payload["timestamp"] = payload["timestamp"].isoformat()
    gravar_snapshot("anomalia_peso", hoje, "ao_vivo", data.fonte, payload)


def get_latest_anomalia_peso_data() -> AnomaliaPesoData | None:
    from app.banco import ler_snapshot
    from datetime import datetime

    payload = ler_snapshot("anomalia_peso")
    if not payload:
        return None

    payload_copy = payload.copy()
    if "timestamp" in payload_copy:
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])

    return AnomaliaPesoData(**payload_copy)


@dataclass
class RadarInflexaoData:
    timestamp: datetime
    alertas_json: str
    fonte: str = "yfinance"


@dataclass
class RadarShortSqueezeData:
    timestamp: datetime
    alertas_json: str
    fonte: str


def save_radar_inflexao_data(data: RadarInflexaoData) -> None:
    from app.banco import gravar_snapshot

    hoje = data.timestamp.astimezone(BRT).date()
    payload = data.__dict__.copy()
    payload["timestamp"] = payload["timestamp"].isoformat()
    gravar_snapshot("radar_inflexao", hoje, "ao_vivo", data.fonte, payload)


def get_latest_radar_inflexao_data() -> RadarInflexaoData | None:
    from app.banco import ler_snapshot
    from datetime import datetime

    payload = ler_snapshot("radar_inflexao")
    if not payload:
        return None
    payload_copy = payload.copy()
    if "timestamp" in payload_copy:
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])
    return RadarInflexaoData(**payload_copy)


@dataclass
class RadarCongestionamentoAtivo:
    ticker: str
    bandwidth: float
    sparkline_path: str


@dataclass
class RadarCongestionamentoData:
    timestamp: datetime
    alertas_json: str
    fonte: str

    @property
    def alertas(self) -> list[RadarCongestionamentoAtivo]:

        try:
            raw = json.loads(self.alertas_json)
            return [RadarCongestionamentoAtivo(**a) for a in raw]
        except (json.JSONDecodeError, TypeError):
            return []

    @property
    def coletado_em(self) -> str:

        return self.timestamp.astimezone(BRT).strftime("%d/%m/%Y %H:%M:%S BRT")


def save_radar_congestionamento_data(alertas: list[dict], fonte: str) -> None:
    from app.banco import gravar_snapshot
    from datetime import datetime
    import json

    now = datetime.now(timezone.utc)
    hoje = now.date()
    payload = {
        "timestamp": now.isoformat(),
        "alertas_json": json.dumps(alertas),
        "fonte": fonte,
    }
    gravar_snapshot("radar_congestionamento", hoje, "ao_vivo", fonte, payload)


def get_latest_radar_congestionamento_data() -> RadarCongestionamentoData | None:
    from app.banco import ler_snapshot
    from datetime import datetime

    payload = ler_snapshot("radar_congestionamento")
    if not payload:
        return None
    payload_copy = payload.copy()
    if "timestamp" in payload_copy:
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])
    return RadarCongestionamentoData(**payload_copy)


def save_radar_short_squeeze_data(data: RadarShortSqueezeData) -> None:
    from app.banco import gravar_snapshot

    hoje = data.timestamp.astimezone(BRT).date()
    payload = data.__dict__.copy()
    payload["timestamp"] = payload["timestamp"].isoformat()
    gravar_snapshot("radar_short_squeeze", hoje, "ao_vivo", data.fonte, payload)


def get_latest_radar_short_squeeze_data() -> RadarShortSqueezeData | None:
    from app.banco import ler_snapshot
    from datetime import datetime

    payload = ler_snapshot("radar_short_squeeze")
    if not payload:
        return None
    payload_copy = payload.copy()
    if "timestamp" in payload_copy:
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])
    return RadarShortSqueezeData(**payload_copy)


@dataclass
class FalsoRompimentoData:
    timestamp: datetime
    alertas_json: str
    fonte: str = "yfinance"


def save_falso_rompimento_data(data: FalsoRompimentoData) -> None:
    from app.banco import gravar_snapshot

    payload = data.__dict__.copy()
    payload["timestamp"] = payload["timestamp"].isoformat()
    gravar_snapshot(
        "falso_rompimento", data.timestamp.date(), "ao_vivo", data.fonte, payload
    )


def get_latest_falso_rompimento_data() -> FalsoRompimentoData | None:
    from app.banco import ler_snapshot

    payload = ler_snapshot("falso_rompimento")
    if not payload:
        return None
    payload_copy = dict(payload)
    if isinstance(payload_copy.get("timestamp"), str):
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])
    return FalsoRompimentoData(**payload_copy)


@dataclass
class RadarAbsorcaoCruzadaData:
    timestamp: datetime
    alertas_json: str
    fonte: str = "yfinance"


def save_radar_absorcao_cruzada_data(data: RadarAbsorcaoCruzadaData) -> None:
    from app.banco import gravar_snapshot

    hoje = data.timestamp.astimezone(BRT).date()
    payload = data.__dict__.copy()
    payload["timestamp"] = payload["timestamp"].isoformat()
    gravar_snapshot("radar_absorcao_cruzada", hoje, "ao_vivo", data.fonte, payload)


def get_latest_radar_absorcao_cruzada_data() -> RadarAbsorcaoCruzadaData | None:
    from app.banco import ler_snapshot
    from datetime import datetime

    payload = ler_snapshot("radar_absorcao_cruzada")
    if not payload:
        return None
    payload_copy = payload.copy()
    if "timestamp" in payload_copy:
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])
    return RadarAbsorcaoCruzadaData(**payload_copy)


@dataclass
class LiquidezAberturaData:
    timestamp: datetime
    alertas_json: str
    fonte: str


@dataclass
class RadarDivergenciaVolumeData:
    timestamp: datetime
    alertas_json: str
    fonte: str = "yfinance"


@dataclass
class MotoresIndiceData:
    # Snapshot sem carimbo (gravado por outra versão) lê como None, e o card
    # fica indisponível em vez de mostrar percentual sem origem (spec 141).
    timestamp: datetime | None
    motores_json: str
    fonte: str = "yfinance"
    # Pregão (AAAA-MM-DD) da barra usada na variação (spec 141).
    pregao_data: str | None = None


@dataclass
class FatorPesoPesadoData:
    timestamp: datetime
    proporcao: float
    mercado_lateral: bool
    resumo_json: str
    fonte: str = "yfinance"
    # Razão antes do teto de ±500% (spec 143); None em snapshots antigos.
    proporcao_bruta: float | None = None


def save_liquidez_abertura_data(data: LiquidezAberturaData) -> None:
    from app.banco import gravar_snapshot

    payload = data.__dict__.copy()
    payload["timestamp"] = payload["timestamp"].isoformat()
    gravar_snapshot(
        "liquidez_abertura", data.timestamp.date(), "ao_vivo", data.fonte, payload
    )


def get_latest_liquidez_abertura_data() -> LiquidezAberturaData | None:
    from app.banco import ler_snapshot

    payload = ler_snapshot("liquidez_abertura")
    if not payload:
        return None
    payload_copy = dict(payload)
    if isinstance(payload_copy.get("timestamp"), str):
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])
    return LiquidezAberturaData(**payload_copy)


def save_radar_divergencia_volume_data(data: RadarDivergenciaVolumeData) -> None:
    from app.banco import gravar_snapshot

    hoje = data.timestamp.astimezone(BRT).date()
    payload = data.__dict__.copy()
    payload["timestamp"] = payload["timestamp"].isoformat()
    gravar_snapshot("radar_divergencia_volume", hoje, "ao_vivo", data.fonte, payload)


def get_latest_radar_divergencia_volume_data() -> RadarDivergenciaVolumeData | None:
    from app.banco import ler_snapshot
    from datetime import datetime

    payload = ler_snapshot("radar_divergencia_volume")
    if not payload:
        return None
    payload_copy = payload.copy()
    if "timestamp" in payload_copy:
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])
    return RadarDivergenciaVolumeData(**payload_copy)


def save_sensibilidade_juros_data(data: SensibilidadeJurosData) -> None:
    from app.banco import gravar_snapshot

    hoje = data.timestamp.astimezone(BRT).date()
    payload = data.__dict__.copy()
    payload["timestamp"] = payload["timestamp"].isoformat()
    gravar_snapshot("sensibilidade_juros", hoje, "ao_vivo", data.fonte, payload)


def get_latest_sensibilidade_juros_data() -> SensibilidadeJurosData | None:
    from app.banco import ler_snapshot
    from datetime import datetime

    payload = ler_snapshot("sensibilidade_juros")
    if not payload:
        return None

    payload_copy = payload.copy()
    if "timestamp" in payload_copy:
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])

    return SensibilidadeJurosData(**payload_copy)


def save_fator_peso_pesado_data(data: FatorPesoPesadoData) -> None:
    from app.banco import gravar_snapshot

    payload = data.__dict__.copy()
    payload["timestamp"] = payload["timestamp"].isoformat()
    gravar_snapshot(
        "fator_peso_pesado", data.timestamp.date(), "ao_vivo", data.fonte, payload
    )


def get_latest_fator_peso_pesado_data() -> FatorPesoPesadoData | None:
    from app.banco import ler_snapshot

    payload = ler_snapshot("fator_peso_pesado")
    if not payload:
        return None
    payload_copy = dict(payload)
    if isinstance(payload_copy.get("timestamp"), str):
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])
    return FatorPesoPesadoData(**payload_copy)


def save_motores_indice_data(data: MotoresIndiceData) -> None:
    from app.banco import gravar_snapshot

    if data.timestamp is None:
        raise ValueError("motores_indice sem timestamp não é gravado")
    hoje = data.timestamp.astimezone(BRT).date()
    payload = data.__dict__.copy()
    payload["timestamp"] = data.timestamp.isoformat()
    gravar_snapshot("motores_indice", hoje, "ao_vivo", data.fonte, payload)


def get_latest_motores_indice_data() -> MotoresIndiceData | None:
    from app.banco import ler_snapshot
    from datetime import datetime

    payload = ler_snapshot("motores_indice")
    if not payload:
        return None
    campos = {f.name for f in fields(MotoresIndiceData)}
    payload_copy = {k: v for k, v in payload.items() if k in campos}
    if "motores_json" not in payload_copy:
        return None
    ts = payload_copy.get("timestamp")
    try:
        payload_copy["timestamp"] = datetime.fromisoformat(ts) if ts else None
    except (TypeError, ValueError):
        payload_copy["timestamp"] = None
    return MotoresIndiceData(**payload_copy)


@dataclass
class ClimaGlobalData:
    timestamp: datetime
    sp500_pct: float
    vix_pct: float
    status: str
    fonte: str = "yfinance"
    abertura: dict | None = None


# Spec 210: a B3 abre às 10h BRT; a primeira leitura a partir daí é a abertura.
CLIMA_HORA_ABERTURA = time(10, 0)


def save_clima_global_data(data: ClimaGlobalData) -> None:
    """Grava a leitura do pregão, guardando a primeira das 10h em diante (spec 210).

    A `abertura` já gravada no mesmo `data_referencia` é copiada e nunca
    sobrescrita. A data lida é a mesma que o `gravar_snapshot` vai usar.
    """
    from app.banco import _data_referencia_snapshot, gravar_snapshot, ler_snapshot

    local = data.timestamp.astimezone(BRT)
    hoje = _data_referencia_snapshot.get() or local.date()
    anterior = ler_snapshot("clima_global", hoje)
    abertura = anterior.get("abertura") if isinstance(anterior, dict) else None
    if not abertura and local.date() == hoje and local.time() >= CLIMA_HORA_ABERTURA:
        abertura = {
            "timestamp": data.timestamp.isoformat(),
            "sp500_pct": data.sp500_pct,
            "vix_pct": data.vix_pct,
            "status": data.status,
        }
    data.abertura = abertura or None
    payload = data.__dict__.copy()
    payload["timestamp"] = payload["timestamp"].isoformat()
    gravar_snapshot("clima_global", hoje, "ao_vivo", data.fonte, payload)


def get_latest_clima_global_data() -> ClimaGlobalData | None:
    from app.banco import ler_snapshot
    from datetime import datetime

    payload = ler_snapshot("clima_global")
    if not payload:
        return None

    payload_copy = payload.copy()
    if "timestamp" in payload_copy:
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])

    return ClimaGlobalData(**payload_copy)


def get_latest_relogio_volatilidade_data() -> RelogioVolatilidadeData | None:
    from app.banco import ler_snapshot
    from datetime import datetime

    payload = ler_snapshot("relogio_volatilidade")
    if not payload:
        return None
    payload_copy = payload.copy()
    if "id" not in payload_copy:
        payload_copy["id"] = 0
    if "timestamp" in payload_copy:
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])
    return RelogioVolatilidadeData(**payload_copy)


def save_relogio_volatilidade_data(data: RelogioVolatilidadeData) -> None:
    from app.banco import gravar_snapshot

    hoje = data.timestamp.astimezone(BRT).date()
    payload = data.__dict__.copy()
    payload["timestamp"] = payload["timestamp"].isoformat()
    gravar_snapshot("relogio_volatilidade", hoje, "ao_vivo", data.fonte, payload)


def gravar_instrumentacao_rodada(
    tempos: dict[str, float],
    vazias: list[str],
    timestamp: datetime,
    durante_pregao: bool = False,
    inicio: datetime | None = None,
    duracao_parede: float | None = None,
    radares_escondidos: list[str] | None = None,
) -> None:
    """Funde a instrumentação de uma rodada no snapshot do dia: 1 leitura e 1 gravação.

    Sem nada medido, não toca no banco (spec 152). Com `durante_pregao`, a rodada
    também soma em `rodadas_pregao` e `vazias_pregao`, que o critério de poda lê
    (spec 154). Com `inicio` e `duracao_parede` e algum tempo medido, substitui
    `ultima_rodada` pela rodada inteira, medida no relógio (spec 162). Durante o
    pregão e com `radares_escondidos` lido, soma `radares_pregao` e
    `escondidos_pregao` por chave de RADARES (spec 166).
    """
    if not tempos and not vazias:
        return

    from app.banco import ler_snapshot, gravar_snapshot

    hoje = timestamp.astimezone(BRT).date()
    payload = ler_snapshot("instrumentacao", hoje) or {}
    payload_tempos = payload.setdefault("tempos", {})
    payload_vazias = payload.setdefault("vazias", {})
    payload_rodadas = payload.setdefault("rodadas", {})

    for painel, duracao in tempos.items():
        payload_tempos[painel] = duracao
        payload_rodadas[painel] = payload_rodadas.get(painel, 0) + 1
    for painel in vazias:
        payload_vazias[painel] = payload_vazias.get(painel, 0) + 1

    hora = payload.setdefault("por_hora", {}).setdefault(
        f"{timestamp.astimezone(BRT).hour:02d}", {"rodadas": {}, "vazias": {}}
    )
    hora_rodadas = hora.setdefault("rodadas", {})
    hora_vazias = hora.setdefault("vazias", {})
    for painel in tempos:
        hora_rodadas[painel] = hora_rodadas.get(painel, 0) + 1
    for painel in vazias:
        hora_vazias[painel] = hora_vazias.get(painel, 0) + 1

    if durante_pregao:
        rodadas_pregao = payload.setdefault("rodadas_pregao", {})
        vazias_pregao = payload.setdefault("vazias_pregao", {})
        for painel in tempos:
            rodadas_pregao[painel] = rodadas_pregao.get(painel, 0) + 1
        for painel in vazias:
            vazias_pregao[painel] = vazias_pregao.get(painel, 0) + 1
        if radares_escondidos is not None:
            payload["radares_pregao"] = int(payload.get("radares_pregao") or 0) + 1
            escondidos_pregao = payload.setdefault("escondidos_pregao", {})
            for chave in radares_escondidos:
                escondidos_pregao[chave] = escondidos_pregao.get(chave, 0) + 1

    if inicio is not None and duracao_parede is not None and tempos:
        payload["ultima_rodada"] = {
            "inicio": inicio.astimezone(timezone.utc).isoformat(),
            "fim": timestamp.astimezone(timezone.utc).isoformat(),
            "duracao_parede": float(duracao_parede),
            "tempos": dict(tempos),
        }

    gravar_snapshot("instrumentacao", hoje, "ao_vivo", "sistema", payload)


def _somar_por_hora(
    chave: str, desde: datetime, agora: datetime | None
) -> dict[str, int]:
    """Soma `por_hora[HH][chave]` das horas cheias BRT que começam em `desde` ou depois (spec 161).

    A menor unidade guardada é a hora, então a janela começa em `desde` arredondado
    para cima até a hora cheia: nunca conta coleta mais antiga que `desde`. Lê os
    snapshots `instrumentacao` de todas as datas BRT entre `desde` e `agora` numa
    só consulta; data sem `por_hora` não contribui.
    """
    from datetime import timedelta

    from app.banco import ler_snapshots_datas

    if agora is None:
        agora = datetime.now(timezone.utc)
    inicio = desde.astimezone(BRT)
    if (inicio.minute, inicio.second, inicio.microsecond) != (0, 0, 0):
        inicio = inicio.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    primeira = inicio.date()
    ultima = agora.astimezone(BRT).date()
    datas = [primeira + timedelta(days=i) for i in range((ultima - primeira).days + 1)]
    snapshots = ler_snapshots_datas("instrumentacao", datas)

    total: dict[str, int] = {}
    for data, payload in snapshots.items():
        por_hora = (payload or {}).get("por_hora") or {}
        for hh, contagens in por_hora.items():
            if data == primeira and int(hh) < inicio.hour:
                continue
            for painel, n in ((contagens or {}).get(chave) or {}).items():
                total[painel] = total.get(painel, 0) + n
    return {painel: n for painel, n in total.items() if n > 0}


def get_coletas_vazias_desde(
    desde: datetime, agora: datetime | None = None
) -> dict[str, int]:
    """Painel → quantas coletas vazias desde `desde` (página /sistema, specs 082 e 161)."""
    return _somar_por_hora("vazias", desde, agora)


def get_ultima_rodada(agora: datetime | None = None) -> dict | None:
    """A última rodada de coleta gravada, medida no relógio (spec 162).

    Lê numa só consulta os snapshots `instrumentacao` da data BRT de `agora` e da
    véspera e devolve o `ultima_rodada` de maior `fim`; `None` se nenhum tem.
    """
    from datetime import timedelta

    from app.banco import ler_snapshots_datas

    if agora is None:
        agora = datetime.now(timezone.utc)
    hoje = agora.astimezone(BRT).date()
    snapshots = ler_snapshots_datas("instrumentacao", [hoje - timedelta(days=1), hoje])
    rodadas: list[dict] = []
    for payload in snapshots.values():
        rodada = (payload or {}).get("ultima_rodada")
        if isinstance(rodada, dict) and rodada.get("fim"):
            rodadas.append(rodada)
    if not rodadas:
        return None
    return max(rodadas, key=lambda r: datetime.fromisoformat(r["fim"]))


def get_rodadas_coleta_desde(
    desde: datetime, agora: datetime | None = None
) -> dict[str, int]:
    """Painel → quantas coletas rodaram desde `desde` (specs 082 e 161)."""
    return _somar_por_hora("rodadas", desde, agora)


@dataclass
class RadarAnomaliasSpreadData:
    timestamp: datetime
    alertas_json: str
    fonte: str = "yfinance"


def save_radar_anomalias_spread_data(data: RadarAnomaliasSpreadData) -> None:
    from app.banco import gravar_snapshot

    hoje = data.timestamp.astimezone(BRT).date()
    payload = data.__dict__.copy()
    payload["timestamp"] = payload["timestamp"].isoformat()
    gravar_snapshot("anomalias_spread", hoje, "ao_vivo", data.fonte, payload)


def get_latest_radar_anomalias_spread_data() -> RadarAnomaliasSpreadData | None:
    from app.banco import ler_snapshot
    from datetime import datetime

    payload = ler_snapshot("anomalias_spread")
    if not payload:
        return None

    payload_copy = payload.copy()
    if "timestamp" in payload_copy:
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])

    return RadarAnomaliasSpreadData(**payload_copy)


def save_concentracao_ordens_data(data: ConcentracaoOrdensData) -> None:
    from app.banco import gravar_snapshot

    hoje = data.timestamp.astimezone(BRT).date()
    payload = data.__dict__.copy()
    payload["timestamp"] = payload["timestamp"].isoformat()
    gravar_snapshot("concentracao_ordens", hoje, "ao_vivo", data.fonte, payload)


def get_latest_concentracao_ordens_data() -> ConcentracaoOrdensData | None:
    from app.banco import ler_snapshot
    from datetime import datetime

    payload = ler_snapshot("concentracao_ordens")
    if not payload:
        return None

    payload_copy = payload.copy()
    if "timestamp" in payload_copy:
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])

    return ConcentracaoOrdensData(**payload_copy)


@dataclass
class ExaustaoQuedaData:
    timestamp: datetime
    alertas_json: str
    fonte: str


@dataclass
class ExaustaoTendenciaData:
    timestamp: datetime
    alertas_json: str
    fonte: str = "yfinance"


def save_exaustao_queda_data(data: ExaustaoQuedaData) -> None:
    from app.banco import gravar_snapshot

    hoje = data.timestamp.astimezone(BRT).date()
    payload = data.__dict__.copy()
    payload["timestamp"] = payload["timestamp"].isoformat()
    gravar_snapshot(
        "exaustao_queda", hoje, "ao_vivo", getattr(data, "fonte", "yfinance"), payload
    )


def get_latest_exaustao_queda_data() -> ExaustaoQuedaData | None:
    from app.banco import ler_snapshot
    from datetime import datetime

    payload = ler_snapshot("exaustao_queda")
    if not payload:
        return None

    payload_copy = payload.copy()
    if "timestamp" in payload_copy:
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])

    return ExaustaoQuedaData(**payload_copy)


def save_exaustao_tendencia_data(data: ExaustaoTendenciaData) -> None:
    from app.banco import gravar_snapshot

    hoje = data.timestamp.astimezone(BRT).date()
    payload = data.__dict__.copy()
    payload["timestamp"] = payload["timestamp"].isoformat()
    gravar_snapshot(
        "exaustao_tendencia",
        hoje,
        "ao_vivo",
        getattr(data, "fonte", "yfinance"),
        payload,
    )


def get_latest_exaustao_tendencia_data() -> ExaustaoTendenciaData | None:
    from app.banco import ler_snapshot
    from datetime import datetime

    payload = ler_snapshot("exaustao_tendencia")
    if not payload:
        return None

    payload_copy = payload.copy()
    if "timestamp" in payload_copy:
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])

    return ExaustaoTendenciaData(**payload_copy)


@dataclass
class AssimetriaRiscoRetornoData:
    timestamp: datetime
    alertas_json: str
    fonte: str


def save_assimetria_risco_retorno_data(data: AssimetriaRiscoRetornoData) -> None:
    from app.banco import gravar_snapshot

    hoje = data.timestamp.astimezone(BRT).date()
    payload = data.__dict__.copy()
    payload["timestamp"] = payload["timestamp"].isoformat()
    gravar_snapshot("assimetria_risco_retorno", hoje, "ao_vivo", data.fonte, payload)


def get_latest_assimetria_risco_retorno_data() -> AssimetriaRiscoRetornoData | None:
    from app.banco import ler_snapshot
    from datetime import datetime

    payload = ler_snapshot("assimetria_risco_retorno")
    if not payload:
        return None

    payload_copy = payload.copy()
    if "timestamp" in payload_copy:
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])

    return AssimetriaRiscoRetornoData(**payload_copy)


_historico_diario_cache: dict = {}


def invalidar_cache_historico(ticker: str):
    global _historico_diario_cache
    keys_to_delete = [k for k in _historico_diario_cache.keys() if ticker in k[0]]
    for k in keys_to_delete:
        del _historico_diario_cache[k]


def _instante_utc(valor: object) -> datetime | None:
    """`criado_em` da série como instante UTC; texto sem fuso vale como UTC
    (o `gravar_serie` usa o relógio do servidor, que no Render é UTC)."""
    if isinstance(valor, datetime):
        dt = valor
    else:
        try:
            dt = datetime.fromisoformat(str(valor))
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def serie_vencida(
    criado_em: datetime, agora: datetime, max_age_minutes: int, aberto: bool
) -> bool:
    """A série gravada em `criado_em` já não serve como cache?

    Com o pregão aberto, vence com a idade. Fora dele, a idade só perdoa a
    série coletada depois do fechamento do último pregão: antes, uma série de
    dez dias passava por nova a noite inteira e no fim de semana, e o coletor
    semanal do Consultor nunca a renovava (Consultor vazio de 17/11 a 27/11/2026).
    """
    from datetime import timedelta

    from app.calendario import BRT, FECHAMENTO, ultimo_pregao_fechado

    if (agora - criado_em) <= timedelta(minutes=max_age_minutes):
        return False
    if aberto:
        return True
    fechamento = datetime.combine(ultimo_pregao_fechado(agora), FECHAMENTO, tzinfo=BRT)
    return criado_em < fechamento


# Dias corridos que a série precisa cobrir, por `range` do Yahoo, para servir
# de cache a um pedido dele: um pouco menos que o mês ou o ano do calendário,
# para o pregão que cai no fim de semana ou no feriado não reprovar a série.
_DIAS_EXIGIDOS = {"1mo": 28, "3mo": 89, "6mo": 180, "1y": 360, "2y": 725}


def _pregoes_do_range(range_str: str) -> int | None:
    """`5d` → 5. O `range` em dias do Yahoo conta pregões, não dias corridos."""
    if range_str.endswith("d") and range_str[:-1].isdigit():
        return max(int(range_str[:-1]), 1)
    return None


def _ultimo_pregao_da_serie(agora: datetime) -> date:
    """O pregão mais novo que uma série diária pode trazer agora."""
    from app.calendario import mercado_aberto, pregao_corrente, ultimo_pregao_fechado

    if mercado_aberto(agora):
        return pregao_corrente(agora)
    return ultimo_pregao_fechado(agora)


def primeiro_pregao_exigido(range_str: str, agora: datetime) -> date | None:
    """O pregão mais antigo que uma série precisa ter para cobrir o `range`.

    `None` quando o `range` não tem janela conhecida (`max`): nenhuma série
    gravada prova que cobre o pedido.
    """
    from datetime import timedelta

    from app.calendario import BRT, e_pregao, pregao_anterior

    ultimo = _ultimo_pregao_da_serie(agora)
    n = _pregoes_do_range(range_str)
    if n is not None:
        primeiro = ultimo
        for _ in range(n - 1):
            primeiro = pregao_anterior(primeiro)
        return primeiro
    hoje = agora.astimezone(BRT).date()
    if range_str == "ytd":
        alvo = date(hoje.year, 1, 1)
    elif range_str in _DIAS_EXIGIDOS:
        alvo = hoje - timedelta(days=_DIAS_EXIGIDOS[range_str])
    else:
        return None
    while not e_pregao(alvo) and alvo < ultimo:
        alvo += timedelta(days=1)
    return alvo


def _serie_do_b3(ticker: str) -> bool:
    """Papel da B3 segue o calendário dela; índice estrangeiro e câmbio, não."""
    return ticker == "^BVSP" or not ("^" in ticker or "=" in ticker)


def serie_cobre(
    ticker: str,
    barras: list[dict],
    primeiro: date | None,
    campos: tuple[str, ...] = ("close",),
) -> bool:
    """A série gravada responde por inteiro a um pedido que começa em `primeiro`?

    `series_diarias` guarda barras por papel e pregão, sem a janela do pedido
    que as gravou. Dez pregões gravados pelo `faca_caindo` não podem responder
    ao pedido de três meses da `assimetria_risco_retorno`, nem o fechamento que
    o spark gravou ao pedido do `chart`, que lê abertura, máxima e volume. A
    série cobre quando começa até `primeiro`, não pula pregão da B3 entre ele e
    a última barra e toda barra da janela traz os `campos` pedidos.
    """
    from datetime import timedelta

    from app.calendario import e_pregao

    if primeiro is None:
        return False
    datas: set[date] = set()
    for b in barras:
        try:
            d = date.fromisoformat(str(b.get("data"))[:10])
        except ValueError:
            return False
        if d < primeiro:
            continue
        if any(b.get(c) is None for c in campos):
            return False
        datas.add(d)
    if not datas or not any(
        date.fromisoformat(str(b.get("data"))[:10]) <= primeiro for b in barras
    ):
        return False
    if not _serie_do_b3(ticker):
        return True
    d, ultima = primeiro, max(datas)
    while d <= ultima:
        if e_pregao(d) and d not in datas:
            return False
        d += timedelta(days=1)
    return True


def get_historico_diario(
    tickers: list[str],
    range_str: str,
    interval: str,
    max_age_minutes: int = 15,
    exigir_cobertura: tuple[str, ...] | None = None,
) -> dict[str, dict]:
    """Séries diárias gravadas, no formato plano do spark do Yahoo.

    Com `exigir_cobertura` (os campos que o pedido lê), só sai o papel cuja
    série cobre a janela do `range` inteira (`serie_cobre`): é o modo dos
    coletores, que caem na rede quando o cache não cobre. Sem ele, sai o que
    houver na janela, como o Consultor espera.
    """
    from datetime import date, datetime, timedelta, timezone
    from app.banco import ler_series
    from app.calendario import mercado_aberto
    import logging

    agora = datetime.now(timezone.utc)
    is_aberto = mercado_aberto(agora)

    hoje = date.today()
    pregoes = _pregoes_do_range(range_str)
    if range_str == "1d":
        inicio = hoje - timedelta(days=5)
    elif range_str == "5d":
        inicio = hoje - timedelta(days=10)
    elif pregoes is not None:
        inicio = primeiro_pregao_exigido(range_str, agora) or hoje
    elif range_str == "1mo":
        inicio = hoje - timedelta(days=35)
    elif range_str == "3mo":
        inicio = hoje - timedelta(days=100)
    elif range_str == "6mo":
        inicio = hoje - timedelta(days=190)
    elif range_str == "1y":
        inicio = hoje - timedelta(days=370)
    elif range_str == "2y":
        inicio = hoje - timedelta(days=730)
    elif range_str == "ytd":
        inicio = date(hoje.year, 1, 1) - timedelta(days=5)
    elif range_str == "max":
        inicio = hoje - timedelta(days=365 * 10)
    else:
        logging.warning(f"Range {range_str} desconhecido, usando 2y")
        inicio = hoje - timedelta(days=730)

    cache_key = (tuple(sorted(tickers)), range_str, interval)
    if cache_key in _historico_diario_cache:
        result = _historico_diario_cache[cache_key]
        # Move to end for basic LRU-like behavior
        _historico_diario_cache[cache_key] = _historico_diario_cache.pop(cache_key)
    else:
        result = {}
        series = ler_series(tickers, inicio, hoje)
        for ticker, barras in series.items():
            if barras:
                closes = [b.get("close") for b in barras]
                quote_dict = {"close": closes}
                if "open" in barras[0]:
                    # Barra só com fechamento (gravada pelo spark) fica `None`
                    # nos outros campos, nunca zero: zero vira mínima falsa.
                    quote_dict["open"] = [b.get("open") for b in barras]
                    quote_dict["high"] = [b.get("high") for b in barras]
                    quote_dict["low"] = [b.get("low") for b in barras]
                    quote_dict["volume"] = [b.get("volume") for b in barras]

                timestamps = []
                for b in barras:
                    data_str = b.get("data")
                    if data_str:
                        try:
                            dt = datetime.strptime(data_str, "%Y-%m-%d").replace(
                                hour=20, tzinfo=timezone.utc
                            )
                            timestamps.append(int(dt.timestamp()))
                        except ValueError:
                            timestamps.append(1)
                    else:
                        timestamps.append(1)

                max_criado = ""
                for b in barras:
                    criado = b.get("criado_em")
                    if criado and isinstance(criado, str) and criado > max_criado:
                        max_criado = criado

                spark_like_item = {
                    "symbol": ticker,
                    "timestamp": timestamps,
                    "indicators": {"quote": [quote_dict]},
                    "metadata": {"criado_em": max_criado} if max_criado else {},
                    "_barras": barras,
                }
                result[ticker] = spark_like_item

        _historico_diario_cache[cache_key] = result
        if len(_historico_diario_cache) > 128:
            _historico_diario_cache.pop(next(iter(_historico_diario_cache)))

    primeiro = primeiro_pregao_exigido(range_str, agora) if exigir_cobertura else None
    final_result = {}
    for ticker, spark_data in result.items():
        if "metadata" in spark_data and "criado_em" in spark_data["metadata"]:
            criado_em = _instante_utc(spark_data["metadata"]["criado_em"])
            if criado_em is not None and serie_vencida(
                criado_em, agora, max_age_minutes, is_aberto
            ):
                continue
        if exigir_cobertura and not serie_cobre(
            ticker, spark_data.get("_barras") or [], primeiro, exigir_cobertura
        ):
            continue
        final_result[ticker] = {k: v for k, v in spark_data.items() if k != "_barras"}

    return final_result


def save_historico_diario(
    ticker: str, range_str: str, interval: str, dados_json: str, timestamp: datetime
) -> None:
    from app.banco import gravar_serie
    import json

    try:
        dados = json.loads(dados_json)
        quote = dados.get("indicators", {}).get("quote", [{}])[0]
        closes = quote.get("close", [])

        times = dados.get("timestamp", [])
        if not closes or not times:
            return

        from datetime import datetime as dt, timezone

        barras = []
        for i in range(len(closes)):
            if closes[i] is None:
                continue
            data = dt.fromtimestamp(times[i], tz=timezone.utc).strftime("%Y-%m-%d")
            barra = {"data": data, "close": closes[i]}
            # O spark plano só traz fechamento: a barra fica sem os outros
            # campos, e `serie_cobre` não a deixa responder a quem os lê.
            extras = {
                c: (quote.get(c) or [])[i] if i < len(quote.get(c) or []) else None
                for c in ("open", "high", "low", "volume")
            }
            if all(v is not None for v in extras.values()):
                barra.update(extras)
            barras.append(barra)

        gravar_serie(ticker, barras)
        invalidar_cache_historico(ticker)
    except Exception:
        pass


def save_divergencia_ibov_dolar(
    divergencia_detectada: bool, correlacao: float, timestamp: datetime
) -> None:
    from app.banco import gravar_snapshot

    hoje = timestamp.astimezone(BRT).date()
    payload = {
        "timestamp": timestamp.isoformat(),
        "divergencia_detectada": divergencia_detectada,
        "correlacao": correlacao,
    }
    gravar_snapshot("divergencia_ibov_dolar", hoje, "ao_vivo", "yfinance", payload)


def get_divergencia_ibov_dolar() -> dict | None:
    from app.banco import ler_snapshot

    return ler_snapshot("divergencia_ibov_dolar")


def save_radar_anomalia_fechamento_data(alertas_json: str, fonte: str) -> None:
    from app.banco import gravar_snapshot
    from app.calendario import pregao_corrente
    from datetime import datetime, timezone as tz

    agora = datetime.now(tz.utc)
    hoje = pregao_corrente(agora)
    payload = {
        "alertas_json": alertas_json,
        "fonte": fonte,
        "timestamp": agora.isoformat(),
    }
    gravar_snapshot("radar_anomalia_fechamento", hoje, "ao_vivo", fonte, payload)


def get_latest_radar_anomalia_fechamento_data() -> RadarAnomaliaFechamentoData | None:
    from app.banco import ler_snapshot
    from datetime import datetime, timezone as tz

    snapshot = ler_snapshot("radar_anomalia_fechamento")
    if not snapshot:
        return None

    ts_str = snapshot.get("timestamp")
    if ts_str:
        ts = datetime.fromisoformat(ts_str)
    else:
        ts = datetime.now(tz.utc)

    return RadarAnomaliaFechamentoData(
        timestamp=ts,
        alertas_json=snapshot.get("alertas_json", "[]"),
        fonte=snapshot.get("fonte", ""),
    )


def save_consultor_confianca(
    regra: str,
    disparos: int,
    acertos: int,
    excesso_mediano: float,
    janela_inicio: str,
    janela_fim: str,
    atualizado_em: datetime,
) -> None:
    from app.banco import ler_snapshot, gravar_snapshot
    from app.calendario import pregao_corrente
    from datetime import datetime, timezone as tz

    agora = datetime.now(tz.utc)
    hoje = pregao_corrente(agora)
    snapshot = ler_snapshot("consultor_confianca")
    payload = snapshot if snapshot else {}
    payload[regra] = {
        "disparos": disparos,
        "acertos": acertos,
        "excesso_mediano": excesso_mediano,
        "janela_inicio": janela_inicio,
        "janela_fim": janela_fim,
        "atualizado_em": atualizado_em.isoformat(),
    }
    gravar_snapshot("consultor_confianca", hoje, "ao_vivo", "sistema", payload)


def get_consultor_confianca() -> dict[str, dict]:
    from app.banco import ler_snapshot
    from datetime import datetime

    snapshot = ler_snapshot("consultor_confianca")
    if not snapshot:
        return {}

    for k, v in snapshot.items():
        if "atualizado_em" in v and isinstance(v["atualizado_em"], str):
            v["atualizado_em"] = datetime.fromisoformat(v["atualizado_em"])

    return snapshot


@dataclass
class CorrelacaoDIData:
    timestamp: datetime
    correlacao_intradiaria: float
    correlacao_5d: float
    fonte: str = "yfinance"


def save_correlacao_di_data(data: CorrelacaoDIData) -> None:
    from app.banco import gravar_snapshot

    hoje = data.timestamp.astimezone(BRT).date()
    payload = data.__dict__.copy()
    payload["timestamp"] = payload["timestamp"].isoformat()
    gravar_snapshot("correlacao_di", hoje, "ao_vivo", data.fonte, payload)


def get_latest_correlacao_di_data() -> CorrelacaoDIData | None:
    from app.banco import ler_snapshot
    from datetime import datetime

    payload = ler_snapshot("correlacao_di")
    if not payload:
        return None
    payload_copy = payload.copy()
    if "timestamp" in payload_copy:
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])
    return CorrelacaoDIData(**payload_copy)


@dataclass
class ExaustaoAltaData:
    timestamp: datetime
    alertas_json: str
    fonte: str = "yfinance"


def save_exaustao_alta_data(data: ExaustaoAltaData) -> None:
    from datetime import datetime
    from app.banco import gravar_snapshot

    hoje = datetime.now(BRT).date()
    payload = {
        "timestamp": data.timestamp.isoformat(),
        "alertas_json": data.alertas_json,
        "fonte": getattr(data, "fonte", "yfinance"),
    }
    gravar_snapshot(
        "exaustao_alta", hoje, "ao_vivo", getattr(data, "fonte", "yfinance"), payload
    )


def get_latest_exaustao_alta_data() -> ExaustaoAltaData | None:
    from app.banco import ler_snapshot
    from datetime import datetime

    payload = ler_snapshot("exaustao_alta")
    if not payload:
        return None
    payload_copy = payload.copy()
    if isinstance(payload_copy.get("timestamp"), str):
        payload_copy["timestamp"] = datetime.fromisoformat(payload_copy["timestamp"])
    return ExaustaoAltaData(**payload_copy)


def registrar_falha_simbolo(fonte: str, simbolo: str, sucesso: bool = False) -> None:
    from app.banco import registrar_falha_simbolo as _registrar

    _registrar(fonte, simbolo, sucesso)


def is_simbolo_suspenso(fonte: str, simbolo: str) -> bool:
    from app.banco import is_simbolo_suspenso as _is_suspenso

    return _is_suspenso(fonte, simbolo)


def get_simbolos_suspensos() -> list[dict]:
    from app.banco import get_simbolos_suspensos as _get_suspensos

    return _get_suspensos()


def save_gemini_validacao(valido: bool, timestamp: datetime, detalhe: str) -> None:
    from app.banco import gravar_snapshot

    hoje = timestamp.astimezone(BRT).date()
    payload = {"valido": valido, "timestamp": timestamp.isoformat(), "detalhe": detalhe}
    gravar_snapshot("validador_gemini", hoje, "ao_vivo", "Gemini", payload)


def get_latest_gemini_validacao() -> dict | None:
    from app.banco import ler_snapshot

    return ler_snapshot("validador_gemini")
