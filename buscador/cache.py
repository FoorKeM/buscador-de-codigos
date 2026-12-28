"""Caché de los archivos ya leídos: en memoria y en disco.

Leer un Excel grande tarda varios segundos. Cada fuente se lee una sola vez por
archivo y después la comparten todas las pantallas, incluso al reabrir el programa.
Un archivo distinto o modificado invalida su caché automáticamente.
"""
import os
import pickle
from pathlib import Path

from . import config

# Subir el número de una fuente cuando cambie lo que devuelve su lector.
VERSIONS = {"articulos": 1, "packs": 1, "precios": 1}

_memory = {}


def _signature(name: str, path: Path):
    try:
        info = Path(path).stat()
    except OSError:
        return None
    return str(path), info.st_mtime, info.st_size, VERSIONS.get(name, 1)


def _file(name: str) -> Path:
    return config.CACHE_DIR / f"fuente_{name}.pkl"


def load(name: str, path: Path, reader):
    """Devuelve `reader(path)`, reutilizando el resultado si el archivo no cambió."""
    signature = _signature(name, path)
    if signature is None:
        return reader(path)
    if _memory.get(name, (None,))[0] == signature:
        return _memory[name][1]
    try:
        with open(_file(name), "rb") as stream:
            saved, data = pickle.load(stream)
    except Exception:  # Una caché dañada o de otra versión solo obliga a leer de nuevo.
        saved = data = None
    if saved == signature:
        _memory[name] = signature, data
        return data
    data = reader(path)
    _save(name, signature, data)
    return data


def store(name: str, path: Path, data) -> None:
    """Guarda un resultado ya leído, por ejemplo al validar una descarga."""
    signature = _signature(name, path)
    if signature is not None:
        _save(name, signature, data)


def _save(name, signature, data) -> None:
    _memory[name] = signature, data
    target = _file(name)
    temporary = target.with_suffix(".tmp")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(temporary, "wb") as stream:
            pickle.dump((signature, data), stream, protocol=pickle.HIGHEST_PROTOCOL)
        os.replace(temporary, target)
    except (OSError, pickle.PicklingError, TypeError, AttributeError):
        pass  # Sin caché en disco el programa sigue funcionando, solo que más lento.
