"""Las cuatro fuentes de datos del programa y cómo se lee cada una."""
from pathlib import Path

from . import cache, storage
from .articles import leer_catalogo_articulos
from .packs import load_packs_data
from .price_ranges import load_price_ranges_data
from .suppliers import leer_proveedores_defontana

DATA_SOURCES = {
    "articulos": "Listado de artículos",
    "packs": "Maestro de packs",
    "precios": "Lista de precios y rangos",
    "proveedores": "Proveedores",
}

FILE_TYPES = {
    "articulos": [("Excel o CSV", "*.xlsx *.xls *.xlsm *.csv")],
    "packs": [("Excel", "*.xlsx *.xls *.xlsm")],
    "precios": [("Excel o HTML", "*.xlsx *.xls *.html *.htm")],
    "proveedores": [("Excel de Categorías", "*.xlsx")],
}

READERS = {
    "articulos": leer_catalogo_articulos,
    "packs": load_packs_data,
    "precios": load_price_ranges_data,
    "proveedores": leer_proveedores_defontana,
}


def read(key: str, path: Path):
    """Lee y valida un archivo recién descargado o elegido, sin usar la caché."""
    return READERS[key](path)


def load(key: str, path: Path):
    """Datos de la fuente; solo se vuelve a leer el archivo si cambió."""
    return cache.load(key, Path(path), READERS[key])


def rangos_guardados_para_revision(path):
    """Lee solo el archivo local existente. No inicia ninguna descarga."""
    if path is None or not Path(path).is_file():
        return {}, "Rangos: sin archivo guardado; compruébalos en Tivendo."
    path = Path(path)
    try:
        index = load("precios", path)
    except Exception:
        return {}, "No se pudo leer el archivo de rangos guardado; compruébalos en Tivendo."
    return index, f"Rangos del archivo guardado: {path.name} · {storage.source_date('precios', path)}"
