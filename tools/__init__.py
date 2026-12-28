"""Pruebas y utilidades de publicación.

Las pruebas usan una carpeta de datos temporal: nunca leen ni cambian los datos,
las preferencias o el acceso guardados en este equipo.
"""
import atexit
import os
import shutil
import tempfile

_real = os.environ.get("LOCALAPPDATA")
if _real:
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", os.path.join(_real, "ms-playwright"))
_folder = tempfile.mkdtemp(prefix="buscador-pruebas-")
os.environ["LOCALAPPDATA"] = _folder
atexit.register(shutil.rmtree, _folder, ignore_errors=True)
