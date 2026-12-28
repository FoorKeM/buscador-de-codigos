"""Versión, direcciones y rutas del programa. Es el único lugar donde se definen."""
import os
import sys
from pathlib import Path

APP_VERSION = "v178"

DEFAULT_WINDOW_SIZE = (1120, 720)
MIN_WINDOW_SIZE = (960, 620)

# ---- Defontana ----
DEFONTANA_LOGIN_URL = "https://portal.defontana.com/login"
# Entradas del ERP al Maestro de Artículos. Cada usuario recibe solo algunas en su menú.
# Las Beta van al final: la de Ventas no tiene el botón Categorías.
ERP_ARTICULOS_RUTAS = tuple(f"/{section}/{screen}"
                            for screen in ("Articulos", "ArticulosBeta")
                            for section in ("Compras/OrdenCompra", "Inventario/Inventario", "Ventas/ClientesyProductos"))
ERP_ARTICULOS_URL = "https://erp.defontana.com/#" + ERP_ARTICULOS_RUTAS[0]
ERP_LISTA_PRECIOS_RUTA = "/Ventas/Ventas/InformesDeVenta/InformeListaPrecio"
ERP_DASHBOARD_URL = "https://erp.defontana.com/#/dashboard"
DEFAULT_TIVENDO_USUARIO = "sistemamercadohouse@gmail.com"
AUTO_SYNC_SUCURSALES = {
    "LIBERTADOR": "LISTA LOS LIBERTADORES 1476",
    "CANTERA": "LISTA LA CANTERA 3055",
    "BALMACEDA": "LISTA BALMACEDA 599",
}
AUTO_SYNC_DEFAULT_SUCURSAL = "LIBERTADOR"


def app_dir() -> Path:
    """Carpeta del ejecutable o, al trabajar con el código, la del proyecto."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parents[1]


HERE = app_dir()
_local = os.getenv("LOCALAPPDATA")
APP_DATA_DIR = Path(_local) / "BuscadorCodigos" if _local else HERE
CACHE_DIR = APP_DATA_DIR / ".cache"
AUTO_DOWNLOAD_DIR = APP_DATA_DIR / "auto_downloads"
AUTO_DIAG_DIR = APP_DATA_DIR / "diagnosticos_auto"

# Las preferencias viven junto a los demás datos para no perderse al cambiar de
# versión. Las rutas LEGACY son de versiones anteriores: solo se leen.
PREF_PATH = APP_DATA_DIR / "buscador_prefs.json"
LEGACY_PREF_PATH = HERE / "buscador_prefs.json"
EMP_PATH = APP_DATA_DIR / "empresas.json"
LEGACY_EMP_PATH = HERE / "empresas.json"
AUTO_CREDENTIALS_PATH = APP_DATA_DIR / "credenciales_auto.json"
AUTO_LAST_LOAD_PATH = APP_DATA_DIR / "ultima_carga_automatica.json"

# Sucursal elegida en el programa Mercadohouse Sync, si está instalado.
MERCADOHOUSE_SYNC_CONFIG_PATH = (
    Path(_local or Path.home() / "AppData" / "Local") / "MercadohouseSync" / "config_sucursal.json")
