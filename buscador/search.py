"""Motor de búsqueda de códigos. No conoce ventanas: recibe códigos y devuelve filas."""
import difflib
import re
from bisect import bisect_right
from itertools import accumulate
from typing import Dict, Iterable, List, NamedTuple, Optional

import pandas as pd

from .text import collapse_spaces, fold, normalize_code, only_digits

MAX_RESULTS = 500
NOT_FOUND = "No encontrado"

_FIRST_NUMBER = re.compile(r"\d+")
_LAST_SPACED_DASH = re.compile(r"^.*\s-\s+(\S.*)$")
_CODE_TOKEN = re.compile(r"[a-z0-9-]{3,}")
_DASHES = str.maketrans("–—−", "---")

# Relevancia de cada tipo de coincidencia, de mayor a menor.
EXACT_CODE, EXACT_TIVENDO, CODE_STARTS, EXACT_BARCODE = 100, 95, 80, 70
CODE_PART, TIVENDO_STARTS, TIVENDO_CONTAINS, CODE_CONTAINS = 60, 55, 45, 40
PART_CONTAINS, NAME_CONTAINS, BARCODE_CONTAINS = 35, 20, 10


class Result(NamedTuple):
    identificador: str
    codigo: str
    nombre: str
    barcode_interno: str
    barcode_externo: str
    empresa_id: str
    buscado: str = ""

    @property
    def encontrado(self) -> bool:
        return self.nombre != NOT_FOUND


class Options(NamedTuple):
    exact: bool = True
    barcodes: bool = False
    tivendo: bool = False
    packs: bool = True


class Search(NamedTuple):
    rows: List[Result]
    missing: int
    from_pack: bool
    hidden: int = 0


def parse_codes(text: str) -> List[str]:
    """Un código por línea, tal como se escribió, sin vacíos ni repetidos."""
    return list(dict.fromkeys(line.strip() for line in str(text or "").splitlines() if line.strip()))


def looks_like_barcode(text: str) -> bool:
    return len(only_digits(text)) >= 6


def code_from_name(name: str) -> str:
    """El código de factura es lo que sigue al primer guion del nombre."""
    _, dash, code = name.translate(_DASHES).partition("-")
    return (code if dash else name).strip()


def trailing_codes(text: str) -> List[str]:
    """Códigos al final de un nombre: 'SAHNE-NUSS 90 GR - 7582 0/ 791 0' -> ['75820', '7910'].

    Solo separa el último guion con espacio a ambos lados: los guiones pegados son
    parte de una marca (SAHNE-NUSS) o del propio código (CJ-AO-VDR-SE-250-C).
    """
    match = _LAST_SPACED_DASH.match(text.strip())
    if not match:
        return []
    pieces = (piece.replace(" ", "").strip().lower() for piece in match.group(1).split("/"))
    return [piece for piece in pieces if _CODE_TOKEN.fullmatch(piece)]


class _Column:
    """Columna de textos unida en un solo bloque.

    Buscar una parte de texto en el bloque completo es muchísimo más rápido que
    comparar fila por fila. `rows` indica a qué artículo pertenece cada texto.
    """
    def __init__(self, values: Iterable[str], rows: Optional[List[int]] = None):
        values = [value.replace("\n", " ") for value in values]
        self.rows = range(len(values)) if rows is None else rows
        self.block = "\n" + "\n".join(values) + "\n"
        self.starts = list(accumulate((len(value) + 1 for value in values), initial=1))

    def containing(self, needle: str) -> List[int]:
        found = []
        position = self.block.find(needle) if needle else -1
        while position != -1:
            index = bisect_right(self.starts, position) - 1
            found.append(self.rows[index])
            position = self.block.find(needle, self.starts[index + 1])
        return found

    def starting(self, needle: str) -> List[int]:
        found = []
        position = self.block.find("\n" + needle) if needle else -1
        while position != -1:
            found.append(self.rows[bisect_right(self.starts, position + 1) - 1])
            position = self.block.find("\n" + needle, position + 1)
        return found


def _fair_share(sizes: List[int], limit: int) -> int:
    """Máximo de filas por código para que todos aparezcan sin pasar del límite."""
    for index, size in enumerate(sizes):
        share = max(1, limit // (len(sizes) - index))
        if size > share:
            return share
        limit -= size
    return sizes[-1] if sizes else 0


def _positions(values: Iterable[str]) -> Dict[str, List[int]]:
    index: Dict[str, List[int]] = {}
    for row, value in enumerate(values):
        if value:
            index.setdefault(value, []).append(row)
    return index


class Catalog:
    """Artículos preparados para buscar, más los packs que los contienen."""

    def __init__(self, articles: pd.DataFrame, packs: Optional[dict] = None):
        names = articles["nombre"].tolist()
        codes = [code_from_name(name) for name in names]
        if "codigo_factura" in articles.columns:
            codes = [own or code for own, code in zip(articles["codigo_factura"].tolist(), codes)]
        suppliers = [match.group() if (match := _FIRST_NUMBER.search(value)) else ""
                     for value in articles["categoria"].tolist()]
        self.rows = [Result(*values) for values in zip(
            articles["codigo"].tolist(), codes, names,
            articles["barra_interna"].tolist(), articles["barra_externa"].tolist(), suppliers)]

        lower_codes = [code.lower() for code in codes]
        lower_idents = [row.identificador.lower() for row in self.rows]
        self._codes = _Column(lower_codes)
        self._idents = _Column(lower_idents)
        self._names = _Column(map(fold, names))
        self._internal = _Column(row.barcode_interno for row in self.rows)
        self._external = _Column(row.barcode_externo for row in self.rows)

        parts, owners = [], []
        for row, code in enumerate(lower_codes):
            for part in code.split("/"):
                if part := collapse_spaces(part):
                    parts.append(part)
                    owners.append(row)
        self._parts = _Column(parts, owners)
        self._by_part: Dict[str, List[int]] = {}
        for part, row in zip(parts, owners):
            self._by_part.setdefault(part, []).append(row)

        self._by_code = _positions(map(collapse_spaces, lower_codes))
        self._by_ident = _positions(map(collapse_spaces, lower_idents))
        self._by_internal = _positions(row.barcode_interno for row in self.rows)
        self._by_external = _positions(row.barcode_externo for row in self.rows)
        self._by_suffix = self._unique_suffixes()
        self.set_packs(packs or {})

    def _unique_suffixes(self) -> Dict[str, List[int]]:
        """Códigos al final del nombre que identifican a un solo artículo.

        Textos como 'SINITEM' o 'LC1' se repiten en muchos productos: usarlos como
        clave traería decenas de artículos sin relación.
        """
        found: Dict[str, List[int]] = {}
        for row, item in enumerate(self.rows):
            for suffix in dict.fromkeys(trailing_codes(item.nombre) + trailing_codes(item.codigo)):
                found.setdefault(suffix, []).append(row)
        return {suffix: rows for suffix, rows in found.items()
                if len({self.rows[row].identificador for row in rows}) == 1}

    def set_packs(self, packs: dict) -> None:
        self.packs = packs
        # Un pack se puede buscar por su código o por su barra impresa.
        self._pack_articles: Dict[str, Dict[str, None]] = {}
        for records in packs.values():
            for record in records:
                for key in {normalize_code(record["pack_codigo"]), normalize_code(record["pack_barra"])} - {""}:
                    self._pack_articles.setdefault(key, {})[record["articulo_codigo"]] = None

    def packs_for(self, code: str) -> List[dict]:
        return self.packs.get(normalize_code(code), [])

    # ---- Búsqueda ----
    def search(self, codes: List[str], options: Options = Options(), supplier: str = "",
               limit: int = MAX_RESULTS) -> Search:
        """Busca cada código en el orden escrito. `supplier` limita a un proveedor.

        Si hay demasiadas filas se recortan solo los códigos con más resultados: uno
        muy repetido, como «SIN ITEM», no debe dejar a los demás sin aparecer.
        """
        groups = []
        missing = 0
        from_pack = False
        for code in codes:
            found, is_pack = self._search_one(code, options, supplier)
            from_pack = from_pack or is_pack
            missing += not found
            groups.append([row._replace(buscado=code) for row in found]
                          or [Result("", code, NOT_FOUND, "", "", "", code)])
        total = sum(map(len, groups))
        share = _fair_share(sorted(map(len, groups)), limit)
        rows = [row for group in groups for row in group[:share]]
        return Search(rows, missing, from_pack, total - len(rows))

    def first(self, supplier: str = "", limit: int = MAX_RESULTS) -> List[Result]:
        rows = (row for row in self.rows if not supplier or row.empresa_id == supplier)
        return [row for row, _ in zip(rows, range(limit))]

    def _search_one(self, code: str, options: Options, supplier: str):
        rows = self._ranked(code, options, supplier)
        if rows:
            return rows, False
        # Un artículo real y exacto siempre gana a la interpretación «es un pack»,
        # aunque la casilla de código Tivendo esté apagada.
        rows = self._exact_rows(code, supplier, with_suffix=options.exact)
        if rows or not options.packs:
            return rows, False
        components = self._pack_articles.get(normalize_code(code), ())
        rows = [row for component in components for row in self._exact_rows(component, supplier)]
        return rows, bool(rows)

    def _exact_rows(self, code: str, supplier: str, with_suffix: bool = False) -> List[Result]:
        clean = collapse_spaces(code)
        key = clean.lower()
        direct = {*self._by_code.get(key, ()), *self._by_ident.get(key, ())}
        by_suffix = set(self._by_suffix.get(key.replace(" ", ""), ())) - direct if with_suffix else set()
        result = []
        for index in sorted(direct | by_suffix):
            row = self.rows[index]
            if not supplier or row.empresa_id == supplier:
                # Encontrado por el final del nombre: se muestra el código escrito.
                result.append(row._replace(codigo=clean) if index in by_suffix else row)
        return result

    def _ranked(self, code: str, options: Options, supplier: str) -> List[Result]:
        scores: Dict[int, int] = {}

        def mark(rows, score):
            for row in rows:
                if scores.get(row, 0) < score:
                    scores[row] = score

        clean = collapse_spaces(code)
        key = clean.lower()
        if options.exact:
            mark(self._by_code.get(key, ()), EXACT_CODE)
            mark(self._by_part.get(key, ()), CODE_PART)
            if options.tivendo:
                mark(self._by_ident.get(key, ()), EXACT_TIVENDO)
            if options.barcodes:
                barcodes = {*self._by_internal.get(clean, ()), *self._by_external.get(clean, ())}
                mark(barcodes - scores.keys(), EXACT_BARCODE)
        else:
            # «066375» también debe encontrar «66375».
            stripped = key.lstrip("0") if key.isdigit() else key
            keys = [key] if stripped == key or len(stripped) < 3 else [key, stripped]
            mark(self._by_code.get(key, ()), EXACT_CODE)
            for text in keys:
                mark(self._codes.starting(text), CODE_STARTS)
                mark(self._by_part.get(text, ()), CODE_PART)
                mark(self._codes.containing(text), CODE_CONTAINS)
                if len(text) >= 3:
                    mark(self._parts.containing(text), PART_CONTAINS)
            for text in {fold(clean), *keys[1:]}:
                mark(self._names.containing(text), NAME_CONTAINS)
            if options.tivendo:
                mark(self._by_ident.get(key, ()), EXACT_TIVENDO)
                mark(self._idents.starting(key), TIVENDO_STARTS)
                mark(self._idents.containing(key), TIVENDO_CONTAINS)
            if options.barcodes:
                mark(self._internal.containing(code), BARCODE_CONTAINS)
                mark(self._external.containing(code), BARCODE_CONTAINS)

        order = sorted(scores, key=lambda row: (-scores[row], row))
        return [row for row in map(self.rows.__getitem__, order) if not supplier or row.empresa_id == supplier]

    def suggestions(self, code: str, supplier: str = "", count: int = 3) -> List[str]:
        """Códigos parecidos a uno que no apareció."""
        key = collapse_spaces(code).lower()
        if len(key) < 3:
            return []
        codes = dict.fromkeys(row.codigo.lower() for row in self.rows if not supplier or row.empresa_id == supplier)
        candidates = [value for value in codes if value[:1] == key[0]] or list(codes)
        return difflib.get_close_matches(key, candidates[:5000], n=count, cutoff=0.70)
