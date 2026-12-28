"""Proveedores: lectura del Excel de Categorías de Defontana."""
import re
from pathlib import Path
from typing import Dict

import pandas as pd

from .text import normalize_text


def leer_proveedores_defontana(path: Path) -> Dict[int, str]:
    """Lee el catálogo de Categorías sin mezclarlo con la lista anterior."""
    try:
        df = pd.read_excel(path, sheet_name="data", dtype=str, keep_default_na=False, engine="openpyxl")
    except Exception as exc:
        raise ValueError("No se pudo leer el Excel. Usa el archivo de Categorías de Defontana.") from exc
    df.columns = [normalize_text(column).replace(" ", "") for column in df.columns]
    columns = ["codigo", "nombre", "codigopadre", "nivel"]
    if not df.columns.is_unique or not set(columns).issubset(df.columns):
        raise ValueError("El archivo debe tener las columnas código, nombre, códigoPadre y nivel del Excel de Categorías.")

    data = {}
    for line, (code, name, parent, level) in enumerate(df[columns].itertuples(index=False, name=None), start=2):
        if not any(value.strip() for value in (code, name, parent, level)):
            continue
        code = code.strip()
        if not re.fullmatch(r"[0-9]+", code) or not name.strip():
            raise ValueError(f"Fila {line}: se necesita un código entero y un nombre.")
        supplier_id = int(code)
        if supplier_id in data:
            raise ValueError(f"Fila {line}: el código {code} está repetido.")
        data[supplier_id] = name
    if not data:
        raise ValueError("El Excel de Categorías está vacío.")
    return data
