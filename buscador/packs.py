"""Maestro de packs: qué artículos contiene cada pack."""
from pathlib import Path

import pandas as pd

from .text import normalize_code, normalize_text

_COLUMNS = {
    "pack_codigo": ("codigo", 0),
    "pack_nombre": ("nombre", 1),
    "pack_barra": ("codigo barra interno", 3),
    "articulo_codigo": ("codigo producto en pack", 6),
    "cantidad": ("cantidad producto en pack", 7),
}


def load_packs_data(path: Path) -> dict:
    """Devuelve los packs que contienen cada artículo, por código de artículo normalizado."""
    df = pd.read_excel(path, sheet_name=0, dtype=str).fillna("")
    if df.empty:
        raise ValueError("El maestro de packs esta vacio.")

    by_header = {normalize_text(column): position for position, column in reversed(list(enumerate(df.columns)))}
    positions = {name: by_header.get(header, fallback) for name, (header, fallback) in _COLUMNS.items()}
    missing = [_COLUMNS[name][0] for name, position in positions.items() if position >= len(df.columns)]
    if missing:
        raise ValueError(f"No se encontraron columnas requeridas: {missing}")

    work = pd.DataFrame({name: df.iloc[:, position].astype(str).str.strip() for name, position in positions.items()})
    # El pack solo se escribe en su primera fila; las siguientes son sus otros artículos.
    for column in ("pack_codigo", "pack_nombre", "pack_barra"):
        work[column] = work[column].replace("", pd.NA).ffill().fillna("")

    index = {}
    for record in work[work["articulo_codigo"].ne("")].to_dict("records"):
        code = normalize_code(record["articulo_codigo"])
        if code:
            index.setdefault(code, []).append(record)
    if not index:
        raise ValueError("No se encontraron codigos de productos en pack.")
    return index
