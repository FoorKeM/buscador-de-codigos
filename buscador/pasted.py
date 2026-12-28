"""Lectura de lo que se copia desde Excel."""
import csv
import io

from .text import normalize_text


class SeveralColumns(ValueError):
    """Se copió más de una columna donde se esperaba una sola."""


def _rows(text: str) -> list:
    return list(csv.reader(io.StringIO(text), delimiter="\t"))


def parse_column(text: str, headers=()) -> list:
    """Valores de una columna. Conserva las filas vacías intermedias y quita el encabezado."""
    rows = _rows(text)
    if any(any(cell.strip() for cell in row[1:]) for row in rows):
        raise SeveralColumns("Copia y pega una sola columna de Excel en el cuadro que corresponda.")
    values = [row[0].strip() if row else "" for row in rows]
    if values and normalize_text(values[0]) in headers:
        values.pop(0)
    while values and not values[-1]:
        values.pop()
    if any("\n" in value or "\r" in value for value in values):
        raise ValueError("Cada celda debe ocupar una sola fila.")
    return values


def parse_table(text: str, columns: int, headers=()) -> list:
    """Filas de una tabla de hasta `columns` columnas, sin encabezado ni filas vacías."""
    rows = [row for row in _rows(text) if any(cell.strip() for cell in row)]
    if rows and normalize_text(rows[0][0]) in headers:
        rows.pop(0)
    if not rows:
        raise ValueError("Copia primero las filas de Excel que quieres pegar.")
    if any(len(row) > columns or any("\n" in cell or "\r" in cell for cell in row) for row in rows):
        raise ValueError(f"Copia como máximo {columns} columnas, con un artículo por fila y sin saltos de línea dentro de las celdas.")
    return [(row + [""] * columns)[:columns] for row in rows]
