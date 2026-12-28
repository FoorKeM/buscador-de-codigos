"""Reglas del cambio masivo de precios."""
import re
from decimal import Decimal

import pandas as pd

_NUMBER = re.compile(r"[0-9]+(?:[.,][0-9]+)?")
_DECIMALS = re.compile(r"[.,]\d{2}$")
_SEPARATORS = re.compile(r"[.,]")

# Formato exacto que importa Tivendo.
COLUMNAS_TIVENDO = ("Código", "RangoInicial1", "RangoFinal1", "Precio1",
                    "RangoInicial2", "RangoFinal2", "Precio2")


def articulos_por_barra(articulos: pd.DataFrame) -> dict:
    """Código y nombre de los artículos de cada barra interna; una barra puede repetirse."""
    if "barra_interna" not in articulos.attrs.get("columnas", articulos.columns):
        raise ValueError("El listado no tiene la columna 'Código barra interno'.")
    result = {}
    for barra, codigo, nombre in zip(articulos["barra_interna"], articulos["codigo"], articulos["nombre"]):
        if barra:
            result.setdefault(barra, []).append((codigo, nombre))
    return result


def clean_price(value) -> str:
    """Quita símbolos y separadores de miles; conserva dos decimales si los hay."""
    text = "" if value is None else str(value).strip().replace("$", "").replace(" ", "")
    if _DECIMALS.search(text):
        return _SEPARATORS.sub("", text[:-3]) + text[-3:]
    return _SEPARATORS.sub("", text)


def normalizar_cantidad_rango(texto) -> str:
    """Una cantidad por campo, con coma o punto decimal, sin separador de miles."""
    text = str(texto).strip()
    if not _NUMBER.fullmatch(text):
        raise ValueError("ingresa una cantidad, por ejemplo 1, 1000 o 0,001")
    value = Decimal(text.replace(",", "."))
    if value <= 0 or value > 1000:
        raise ValueError("la cantidad debe ser mayor que cero y como máximo 1000")
    result = format(value, "f")
    return result.rstrip("0").rstrip(".") if "." in result else result


def preparar_fila_precio(values, con_rango2=False):
    """Valida una fila (barra o código, rango 1, precio 1, rango 2, precio 2).

    Devuelve las columnas de la importación y los errores por posición del campo.
    """
    code, initial1, final1, price1, initial2, final2, price2 = (str(value).strip() for value in values)
    result = {"CodigoBarraInterno": code, "RangoInicial1": "", "RangoFinal1": "", "Precio1": "",
              "RangoInicial2": "", "RangoFinal2": "", "Precio2": ""}
    errors = {} if code else {0: "falta barra interna"}

    def check(number, start, initial, final, price, price_error):
        """Valida un rango con su precio; `start` es la posición de su primer campo."""
        for index, column, value, label in ((start, f"RangoInicial{number}", initial, f"rango inicial {number}"),
                                            (start + 1, f"RangoFinal{number}", final, f"rango final {number}")):
            try:
                result[column] = normalizar_cantidad_rango(value)
            except ValueError as exc:
                errors[index] = f"{label}: {exc}"
        if start not in errors and start + 1 not in errors \
                and Decimal(result[f"RangoFinal{number}"]) < Decimal(result[f"RangoInicial{number}"]):
            errors[start + 1] = f"el rango final {number} no puede ser menor que el inicial {number}"
        result[f"Precio{number}"] = clean_price(price)
        if not _NUMBER.fullmatch(result[f"Precio{number}"]):
            errors[start + 2] = price_error

    check(1, 1, initial1, final1, price1, "revisa el precio 1")
    if con_rango2 and (initial2 or final2 or price2):
        check(2, 4, initial2, final2, price2, "falta un precio 2 válido para el segundo rango")
        if not errors.keys() & {1, 2, 4} and result["RangoInicial2"] \
                and Decimal(result["RangoInicial2"]) <= Decimal(result["RangoFinal1"]):
            errors[4] = "el rango inicial 2 debe empezar después del final del rango 1"
    return result, dict(sorted(errors.items()))
