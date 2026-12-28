"""Listado de artículos: una sola lectura para el buscador, los precios y el ingreso masivo."""
from pathlib import Path

import pandas as pd

from .text import normalize_code, normalize_text

BASE_SHEET = "BASE DE DATOS"

# Columna interna -> encabezados admitidos, ya normalizados.
_HEADERS = {
    "codigo": ("identificador", "codigo"),
    "nombre": ("nombre",),
    "precio": ("precio", "precio venta"),
    "barra_interna": ("codigo barra interno", "codigo de barra interno", "barcode interno"),
    "barra_externa": ("codigo barra externo", "codigo de barra externo", "barcode externo"),
    "categoria": ("id categoria", "id categoria2", "empresa id"),
    "activo": ("activo", "estado"),
}


def leer_catalogo_articulos(ruta) -> pd.DataFrame:
    """Lee el listado de Tivendo (o una base ya convertida) sin depender de posiciones fijas."""
    raw = _read_raw(Path(ruta))
    for index, row in enumerate(raw.head(30).itertuples(index=False, name=None)):
        headers = [normalize_text(value) for value in row]
        if "nombre" in headers and ("identificador" in headers or "codigo" in headers):
            break
    else:
        raise ValueError("No se encontraron los encabezados Código/Identificador y Nombre en el listado de Tivendo.")

    names = dict(_HEADERS)
    if "identificador" in headers and "codigo" in headers:
        # Las bases convertidas traen además el código de factura ya separado.
        names["codigo_factura"] = ("codigo",)
    body = raw.iloc[index + 1:]
    columns = {}
    found = []
    for name, candidates in names.items():
        position = next((headers.index(header) for header in candidates if header in headers), None)
        if position is None:
            columns[name] = ""
        else:
            columns[name] = body.iloc[:, position].fillna("").astype(str).str.strip()
            found.append(name)
    result = pd.DataFrame(columns, index=body.index)
    result = result[result["codigo"].ne("")].reset_index(drop=True)
    if result.empty:
        raise ValueError("El listado no contiene artículos. Se conserva el listado anterior.")
    result.attrs["columnas"] = found
    return result


def _read_raw(path: Path) -> pd.DataFrame:
    options = {"header": None, "dtype": str, "keep_default_na": False}
    suffix = path.suffix.lower()
    if suffix in (".xlsx", ".xls", ".xlsm"):
        with pd.ExcelFile(path) as book:
            return book.parse(BASE_SHEET if BASE_SHEET in book.sheet_names else 0, **options)
    if suffix in (".csv", ".gz", ".zip"):
        options.update(sep=None, engine="python")
        try:
            return pd.read_csv(path, **options)
        except UnicodeDecodeError:
            return pd.read_csv(path, encoding="latin-1", **options)
    raise ValueError("Utiliza el listado de artículos exportado por Tivendo en Excel o CSV.")


def calcular_secuencia_articulos(catalogo: pd.DataFrame) -> dict:
    """Continúa después del mayor A+6 activo; todos los códigos siguen reservados."""
    codes = catalogo["codigo"].fillna("").astype(str).str.strip().str.upper()
    names = catalogo["nombre"].fillna("").astype(str)
    active = catalogo.get("activo", pd.Series("", index=catalogo.index)).fillna("").astype(str).map(normalize_text)
    valid = codes.str.fullmatch(r"A[0-9]{6}")
    valid &= active.isin(("si", "s", "1", "true", "activo", "active"))
    valid &= ~names.map(normalize_text).str.match(r"^no\s+disponible\b")
    valid &= names.str.strip().ne("")
    summary = {"ultimo": "", "nombre": "", "siguiente": "", "validos": int(valid.sum()),
               "ignorados": int((~valid).sum()),
               "estado_disponible": "activo" in catalogo.attrs.get("columnas", catalogo.columns)}
    if not valid.any():
        return summary
    last_index = codes[valid].map(lambda value: int(value[1:])).idxmax()
    last = codes.loc[last_index]
    summary.update(ultimo=last, nombre=names.loc[last_index],
                   siguiente=siguiente_codigo_libre(last, codigos_reservados(catalogo)))
    return summary


def codigos_reservados(catalogo: pd.DataFrame) -> set:
    return set(catalogo["codigo"].map(normalize_code))


def siguiente_codigo_libre(codigo: str, reservados) -> str:
    """Primer código A + 6 números posterior a `codigo` que no esté usado; vacío si no queda ninguno."""
    for number in range(int(codigo[1:]) + 1, 1_000_000):
        candidate = f"A{number:06d}"
        if candidate not in reservados:
            return candidate
    return ""


def crear_fila_articulo(codigo: str, nombre: str, precio: int, barra_interna: str,
                        codigo_proveedor: str, categoria) -> dict:
    """Fila del Excel de ingreso masivo, con las columnas exactas que pide Tivendo."""
    referencia = codigo_proveedor or barra_interna
    nombre_final = f"{nombre.upper()} - {referencia}"
    return {
        "Código": codigo, "Nombre": nombre_final, "Unidad": "UN", "Precio": precio,
        "Código barra interno": barra_interna, "Código barra externo": f"MH{referencia}",
        "Descripción": nombre_final, "Es Servicio": "No", "Es Exento": "No",
        "Impuesto Específico": "", "Id Categoría": categoria,
        "Disponible venta": "Si", "Activo": "Si",
        "Utilidad": "", "Tipo Utilidad": "", "Palabras Clave": "",
    }


COLUMNAS_INGRESO = tuple(crear_fila_articulo("", "", 0, "", "", ""))
