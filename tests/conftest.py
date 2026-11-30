import os
import tempfile

import pytest
from jinja2 import StrictUndefined

# Banco da sessão de testes, definido antes de qualquer módulo de teste importar
# a aplicação. Na coleta, `import app.main` já lê o banco (os alertas de
# `app/collectors/sistema.py` são carregados na importação), antes de o fixture
# `setup_db` existir; sem isto, essa leitura criava `data.db` na raiz do
# repositório. Subprocessos que herdam o ambiente também usam este caminho.
_DIR_DB_SESSAO = tempfile.mkdtemp(prefix="testes-db-")
os.environ["DATABASE_PATH"] = os.path.join(_DIR_DB_SESSAO, "sessao.db")


@pytest.fixture(autouse=True)
def setup_db(monkeypatch, tmp_path):
    db_path = tmp_path / "test.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))

    # Reload database module to apply monkeypatch for DB_PATH at initialization time.
    # We must explicitly override DB_PATH in the app.database module because it is evaluated on import.
    import app.database

    monkeypatch.setattr(app.database, "DB_PATH", str(db_path))

    # Initialize the test database
    import app.banco

    app.banco._db_initialized = False
    app.banco._snapshot_cache.clear()
    app.banco._pool = None
    app.banco._diagnostico_cache = None
    # Cada teste tem banco novo: as tabelas do Consultor também (#1065).
    import app.consultor.armazenamento

    app.consultor.armazenamento.reset_db_init()
    app.database.init_db()

    # O MT5 só entra nos testes que o configuram de propósito.
    for var in ("MT5_API_URL", "MT5_API_KEY", "MT5_SIMBOLOS", "MT5_FUSO_SERVIDOR"):
        monkeypatch.delenv(var, raising=False)
    # Evita crash do parser de proxy do httpx quando NO_PROXY contém [::1]
    for var in ("NO_PROXY", "no_proxy"):
        val = os.environ.get(var)
        if val and "[::1]" in val:
            monkeypatch.setenv(var, val.replace(",[::1]", "").replace("[::1]", ""))
    from app.collectors import mt5

    mt5.limpar_cache()
    mt5.reiniciar_rastreio()
    # As barras de fixture têm datas fixas; a conferência de barra diária
    # defasada é exercitada com relógio fixo em tests/test_mt5_defasagem.py.
    monkeypatch.setattr(mt5, "CONFERIR_DEFASAGEM", False)

    # A descoberta do modelo Gemini nunca vai à rede nos testes.
    monkeypatch.delenv("GEMINI_MODELO", raising=False)
    from app.services import gemini_modelo

    gemini_modelo.limpar()
    monkeypatch.setattr(
        gemini_modelo,
        "_listar_modelos",
        lambda api_key: [
            {
                "name": "models/gemini-3.5-flash-lite",
                "supportedGenerationMethods": ["generateContent"],
            }
        ],
    )

    yield


class _IndefinidoDeTeste(StrictUndefined):
    """Atributo inexistente só pode ser testado, nunca usado.

    `{% if x.opcional %}`, `x is defined` e `x | default(...)` continuam
    funcionando, porque as macros dependem de chaves opcionais. Imprimir,
    comparar, formatar ou fazer conta com um atributo que não existe falha
    no teste, em vez de virar texto vazio ou um 500 em produção.
    """

    def __bool__(self) -> bool:
        return False


@pytest.fixture(autouse=True)
def _templates_estritos(monkeypatch):
    from app.main import templates

    monkeypatch.setattr(templates.env, "undefined", _IndefinidoDeTeste)


@pytest.fixture(autouse=True)
def _bloquear_rede(monkeypatch, request):
    if request.node.get_closest_marker("rede"):
        return

    for var in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        monkeypatch.delenv(var, raising=False)

    import socket

    original_socket = socket.socket

    class BlockedSocket(original_socket):
        def connect(self, address):
            host = address[0] if isinstance(address, tuple) else address
            if host not in ("127.0.0.1", "localhost", "::1", "testserver"):
                raise RuntimeError(f"teste tentou chamar a rede: {host}")
            super().connect(address)

    monkeypatch.setattr(socket, "socket", BlockedSocket)

    original_getaddrinfo = socket.getaddrinfo

    def mock_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
        if host not in ("127.0.0.1", "localhost", "::1", "testserver"):
            raise RuntimeError(f"teste tentou chamar a rede: {host}")
        return original_getaddrinfo(host, port, family, type, proto, flags)

    monkeypatch.setattr(socket, "getaddrinfo", mock_getaddrinfo)


@pytest.fixture(autouse=True)
def reset_disjuntor():
    from app.banco import _reset_disjuntor

    try:
        _reset_disjuntor()
    except Exception:
        pass
