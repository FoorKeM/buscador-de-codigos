"""Archivos propios del programa: preferencias, acceso, última carga y proveedores."""
import json
import os
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Dict

from . import config
from .supplier_seed import SEED_EMPRESAS


def read_json(path: Path) -> dict:
    """Devuelve el objeto guardado, o un diccionario vacío si no existe o está dañado."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def write_json(path: Path, data: dict) -> None:
    """Reemplaza el archivo solo cuando el contenido nuevo se escribió completo."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=f".{path.stem}-", suffix=".tmp", delete=False) as file:
            temporary = Path(file.name)
            json.dump(data, file, ensure_ascii=False, indent=2)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


# ---- Preferencias ----
def load_prefs() -> dict:
    return read_json(config.PREF_PATH if config.PREF_PATH.is_file() else config.LEGACY_PREF_PATH)


def save_prefs(prefs: dict) -> None:
    """Guardar una preferencia nunca debe interrumpir el trabajo."""
    try:
        write_json(config.PREF_PATH, prefs)
    except (OSError, TypeError, ValueError):
        pass


# ---- Acceso a Defontana ----
def load_auto_credentials() -> dict:
    data = read_json(config.AUTO_CREDENTIALS_PATH)
    return {"usuario": str(data.get("usuario", "")) or config.DEFAULT_TIVENDO_USUARIO,
            "password": str(data.get("password", ""))}


def save_auto_credentials(usuario: str, password: str) -> bool:
    try:
        write_json(config.AUTO_CREDENTIALS_PATH, {"usuario": usuario, "password": password})
        return True
    except (OSError, TypeError, ValueError):
        return False


# ---- Última carga de cada fuente ----
def load_auto_last_load() -> dict:
    return read_json(config.AUTO_LAST_LOAD_PATH)


def save_resource_load(key: str, path: Path) -> None:
    """Guarda la ruta y fecha de esta fuente sin alterar las otras."""
    data = load_auto_last_load()
    data[key] = str(Path(path).resolve())
    data[f"{key}_downloaded_at"] = datetime.now().isoformat(timespec="seconds")
    write_json(config.AUTO_LAST_LOAD_PATH, data)


def saved_source_path(key: str):
    """Archivo de la última carga de la fuente, si todavía existe."""
    saved = str(load_auto_last_load().get(key, "")).strip()
    path = Path(saved) if saved else None
    return path if path is not None and path.is_file() else None


def format_date(value: str) -> str:
    try:
        return datetime.fromisoformat(str(value)).strftime("%d-%m-%Y %H:%M")
    except ValueError:
        return str(value or "").strip()


def source_date(key: str, path, fallback: str = "sin fecha registrada (archivo manual)") -> str:
    """Fecha de carga, solo si la registrada corresponde a este mismo archivo."""
    data = load_auto_last_load()
    try:
        if path and Path(data.get(key, "")).resolve() == Path(path).resolve():
            date = data.get(f"{key}_downloaded_at") or data.get("downloaded_at", "")
            return format_date(date) or fallback
    except (OSError, TypeError, ValueError):
        pass
    return fallback


# ---- Proveedores ----
def load_empresas() -> Dict[int, str]:
    """Proveedores guardados; la lista incluida solo se usa si no hay ninguna válida."""
    raw = read_json(config.EMP_PATH if config.EMP_PATH.is_file() else config.LEGACY_EMP_PATH)
    data = {int(key): str(name) for key, name in raw.items() if key.lstrip("-").isdigit()}
    return data or dict(SEED_EMPRESAS)


def save_empresas(empresas: Dict[int, str]) -> None:
    write_json(config.EMP_PATH, empresas)


def suppliers_date() -> str:
    try:
        return datetime.fromtimestamp(config.EMP_PATH.stat().st_mtime).strftime("%d-%m-%Y %H:%M")
    except OSError:
        return ""
