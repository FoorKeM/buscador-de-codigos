"""Normalización de textos y códigos. Todos los módulos usan estas mismas reglas."""
import re
import unicodedata

_SPACES = re.compile(r"\s+")
_NON_DIGITS = re.compile(r"\D")
_NON_ALNUM = re.compile(r"[^A-Z0-9]")


def collapse_spaces(text) -> str:
    return _SPACES.sub(" ", str(text)).strip()


def fold(text) -> str:
    """Minúsculas y sin tildes, conservando la puntuación."""
    text = "" if text is None else str(text)
    if not text.isascii():
        text = "".join(ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch))
    return text.lower().strip()


def normalize_text(text) -> str:
    """Comparación suave: sin tildes, minúsculas y sin puntuación. Sirve para encabezados y filtros."""
    text = fold(text).replace("-", " ").replace("_", " ").replace(".", "").replace(",", "")
    return collapse_spaces(text)


def normalize_code(value) -> str:
    """Clave única de un código: mayúsculas y solo letras y números."""
    return "" if value is None else _NON_ALNUM.sub("", str(value).strip().upper())


def only_digits(value) -> str:
    return _NON_DIGITS.sub("", str(value or ""))


def one_line(value) -> str:
    """Deja el texto en una sola celda al pegarlo en Excel."""
    return str(value).replace("\r", " ").replace("\n", " ").replace("\t", " ").strip()
