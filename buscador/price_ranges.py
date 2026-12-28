"""Lista de precios del ERP: rangos de cantidades de cada artículo (Excel en formato HTML)."""
import re
from html import unescape
from pathlib import Path

from .text import normalize_code, normalize_text

_ROW = re.compile(r"<tr\b[^>]*>(.*?)</tr\s*>", re.S | re.I)
_CELL = re.compile(r"<t[dh]\b[^>]*>(.*?)</t[dh]\s*>", re.S | re.I)
_TAG = re.compile(r"<[^>]*>")


def _table_rows(html: str):
    """Filas de la tabla. Se leen una a una porque el informe pesa varios MB."""
    for row in _ROW.finditer(html):
        cells = [" ".join(unescape(_TAG.sub("", cell)).split()) for cell in _CELL.findall(row.group(1))]
        if any(cells):
            yield cells


def _read_text(path: Path) -> str:
    data = Path(path).read_bytes()
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def load_price_ranges_data(path: Path) -> dict:
    """Devuelve los rangos de cantidades de cada artículo, por código normalizado."""
    rows = _table_rows(_read_text(path))
    for row in rows:
        header = [normalize_text(cell) for cell in row]
        if {"codigo articulo", "rango 1", "rango 2"} <= set(header):
            break
    else:
        raise ValueError("No se encontraron columnas de Codigo articulo, Rango 1 y Rango 2.")

    code, first, second = map(header.index, ("codigo articulo", "rango 1", "rango 2"))
    index = {}
    for row in rows:  # Continúa después del encabezado.
        if len(row) <= max(code, first, second):
            continue
        codigo = row[code].replace("'", "").strip()
        if key := normalize_code(codigo):
            index[key] = {"codigo": codigo, "rango1": row[first], "rango2": row[second]}
    if not index:
        raise ValueError("No se encontraron rangos de precios en el archivo.")
    return index


def resumen_rango_venta(record) -> str:
    """Señala el segundo rango informado, sin interpretar precios ni inventar datos."""
    rango = str(record.get("rango2", "") or "").strip()
    if not rango:
        return "Sin información"
    if re.fullmatch(r"\(?\s*0(?:\s*-\s*0)?\s*\)?", rango):
        return "Sin rango adicional"
    return f"Sí · {rango}"
