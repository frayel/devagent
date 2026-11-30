"""Tempo de resposta das páginas que o auditor visita, em memória (spec 206).

O middleware de `app/main.py` registra cada `GET` das rotas medidas; o item
`Tempo de resposta` do `/sistema` lê o retrato. Nada vai para o banco: a
medida é da instância no ar e recomeça quando ela reinicia.
"""

from __future__ import annotations

from collections import deque
from datetime import datetime

ROTAS_MEDIDAS = ("/", "/consultor", "/api/consultor", "/api/snapshot")
AMOSTRAS = 20  # últimas chamadas guardadas por rota
LENTA_MS = 20_000  # a partir daqui, Atenção

_medidas: dict[str, deque[tuple[int, str]]] = {}


def registrar(rota: str, ms: int, quando: datetime) -> None:
    if rota not in ROTAS_MEDIDAS:
        return
    fila = _medidas.setdefault(rota, deque(maxlen=AMOSTRAS))
    fila.append((ms, quando.isoformat()))


def retrato() -> dict[str, list[tuple[int, str]]]:
    return {r: list(_medidas[r]) for r in ROTAS_MEDIDAS if _medidas.get(r)}


def limpar() -> None:
    _medidas.clear()
