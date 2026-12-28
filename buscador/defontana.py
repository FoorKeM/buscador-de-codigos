"""Descarga automática desde Defontana con Playwright.

Reglas que no se deben romper:
- Se entra siempre por el portal de Defontana, nunca por el antiguo acceso de Tivendo.
- Después de pulsar «Confirmar», la contraseña no se vuelve a enviar si el resultado es dudoso.
- Un archivo solo se guarda después de comprobar su contenido.
"""
import asyncio
import os
import re
import shutil
import sys
import tempfile
from contextlib import asynccontextmanager
from contextvars import ContextVar
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from . import config, sources, storage
from .sources import DATA_SOURCES


class AutoDownloadError(Exception):
    pass


class ArticleMasterNotReady(AutoDownloadError):
    """Defontana abrió el ERP, pero no llegó al Maestro de Artículos."""


class ErpRouteMissing(AutoDownloadError):
    """El menú del ERP de este usuario no incluye la pantalla pedida."""


class TivendoLoginError(AutoDownloadError):
    """El portal rechazó explícitamente las credenciales de Defontana."""
    pass


class DefontanaLoginUnconfirmed(AutoDownloadError):
    """Hubo un envío de acceso cuyo resultado no permite repetir la contraseña."""


def error_detail(exc) -> str:
    """Mensaje del error sin el registro técnico que añade Playwright."""
    return str(exc).split("Call log:", 1)[0].strip() or type(exc).__name__


def _auto_active_price_list_name() -> str:
    key = str(storage.read_json(config.MERCADOHOUSE_SYNC_CONFIG_PATH).get("sucursal", "")).upper().strip()
    return config.AUTO_SYNC_SUCURSALES.get(key, config.AUTO_SYNC_SUCURSALES[config.AUTO_SYNC_DEFAULT_SUCURSAL])


def _save_downloaded_source(key: str, source: Path) -> Path:
    config.AUTO_DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    target = config.AUTO_DOWNLOAD_DIR / f"{key}_{stamp}{source.suffix.lower()}"
    shutil.move(str(source), str(target))
    return target


def _auto_log_path() -> Path:
    config.AUTO_DIAG_DIR.mkdir(parents=True, exist_ok=True)
    return config.AUTO_DIAG_DIR / "carga_automatica.log"


def _auto_log(message: str):
    try:
        with open(_auto_log_path(), "a", encoding="utf-8") as f:
            prefix = f"[{datetime.now().isoformat(timespec='seconds')}] [{config.APP_VERSION} pid={os.getpid()}] "
            for line in str(message).splitlines():
                f.write(prefix + line + "\n")
    except Exception:
        pass


async def _auto_wait_light(page, timeout: int = 15000):
    try:
        await page.wait_for_load_state("domcontentloaded", timeout=timeout)
    except Exception:
        pass


async def _auto_pause(seconds: float = 0.2):
    await asyncio.sleep(seconds)


_tabs_lock = ContextVar("tabs_lock", default=None)


@asynccontextmanager
async def _auto_tab_turn():
    """Turno entre los módulos que avanzan a la vez.

    Mientras el navegador abre o cierra una pestaña puede perder un clic hecho en otra.
    """
    lock = _tabs_lock.get()
    if lock is None:
        yield
    else:
        async with lock:
            yield


async def _auto_cancel_on_event(cancel_event, task):
    while not cancel_event.is_set():
        await asyncio.sleep(0.1)
    task.cancel()


async def _auto_retry(name: str, action, attempts: int = 3, wait: float = 0.8, progress_cb=None):
    start = asyncio.get_running_loop().time()
    last_error = None
    for attempt in range(1, attempts + 1):
        try:
            return await action()
        except (TivendoLoginError, DefontanaLoginUnconfirmed):
            raise
        except Exception as exc:
            last_error = exc
            if attempt >= attempts:
                break
            _auto_log(f"Reintentando {name} ({attempt + 1}/{attempts})")
            if progress_cb:
                progress_cb(f"Falló al {name}. Reintentando… (intento {attempt + 1} de {attempts})")
            await _auto_pause(wait)
    elapsed = asyncio.get_running_loop().time() - start
    # Envolvemos el error final con cuantos intentos hizo y cuanto tardo, para
    # que el mensaje de error que ve el usuario ya no se vea IDENTICO a un
    # fallo de un solo intento -- sin esto no habia forma de distinguir "se
    # reintento 3 veces y aun asi Tivendo estuvo lento/caido" de "el
    # reintento no se ejecuto de verdad".
    raise AutoDownloadError(
        f"{name}: sin éxito tras {attempts} intento(s) en {elapsed:.0f}s. "
        f"Último error: {last_error}"
    ) from last_error


async def _auto_launch_browser(playwright, downloads_path: Path):
    kwargs = {
        "headless": True,
        "downloads_path": str(downloads_path),
        "args": [
            "--headless=new",
            "--incognito",
            "--disable-gpu",
            "--disable-dev-shm-usage",
            "--disable-software-rasterizer",
            "--hide-scrollbars",
            "--mute-audio",
            "--window-position=-32000,-32000",
            "--window-size=1,1",
        ],
    }
    errors = []

    if not getattr(sys, "frozen", False):
        try:
            return await playwright.chromium.launch(**kwargs)
        except Exception as exc:
            errors.append(exc)

    for channel in ("msedge", "chrome"):
        try:
            return await playwright.chromium.launch(channel=channel, **kwargs)
        except Exception as exc:
            errors.append(exc)

    detail = str(errors[-1]) if errors else "sin detalle"
    raise AutoDownloadError(
        "No se pudo abrir un navegador compatible para la carga automática. "
        "Instala Microsoft Edge o Google Chrome.\n\nDetalle: " + detail
    )


async def _auto_new_page(playwright, download_dir: Path):
    browser = await _auto_launch_browser(playwright, download_dir)
    context = await browser.new_context(accept_downloads=True, bypass_csp=True)
    page = await context.new_page()
    return browser, context, page


async def _auto_click_portal_module(page, name: str):
    """Localiza la tarjeta por su nombre, en Recientes o en Todos."""
    try:
        from playwright.async_api import TimeoutError as PlaywrightTimeoutError
    except Exception:
        PlaywrightTimeoutError = TimeoutError

    names = [name]
    if name == "Punto de Ventas":
        names.append("Punto de Venta")
    mark_card = r"""(names) => {
        const normalize = value => (value || '').normalize('NFD')
            .replace(/[\u0300-\u036f]/g, '').replace(/\s+/g, ' ')
            .trim().toLocaleLowerCase('es');
        const options = names.map(normalize);
        const labels = [...document.querySelectorAll(
            'a, button, [role="button"], h1, h2, h3, h4, p, div, span'
        )].filter(element => {
            if (!options.includes(normalize(element.innerText || element.textContent))) return false;
            const style = getComputedStyle(element);
            const rect = element.getBoundingClientRect();
            return style.display !== 'none' && style.visibility !== 'hidden'
                && rect.width > 0 && rect.height > 0;
        });
        const label = labels[labels.length - 1];
        if (!label) return false;
        let target = label.closest('a, button, [role="button"], mat-card, .mat-card, .mat-mdc-card');
        if (!target) {
            target = label;
            let ancestor = label.parentElement;
            for (let depth = 0; depth < 4 && ancestor && ancestor !== document.body; depth++) {
                if (getComputedStyle(ancestor).cursor === 'pointer' || ancestor.onclick) {
                    target = ancestor;
                    break;
                }
                ancestor = ancestor.parentElement;
            }
        }
        document.querySelectorAll('[data-buscador-module]')
            .forEach(element => element.removeAttribute('data-buscador-module'));
        target.setAttribute('data-buscador-module', names[0]);
        return true;
    }"""

    async def find_card():
        try:
            await page.wait_for_function(mark_card, arg=names, timeout=4000)
            return True
        except PlaywrightTimeoutError:
            return False

    if not await find_card():
        _auto_log(f"Buscando {name} en Todos los módulos")
        try:
            await page.get_by_text("Todos", exact=True).filter(visible=True).first.click(timeout=4000)
        except PlaywrightTimeoutError:
            pass
        if not await find_card():
            raise AutoDownloadError(
                f"No se encontró {name} en Módulos recientes ni en Todos del portal de Defontana. "
                "Comprueba que tu usuario tenga acceso al módulo y que conserve ese nombre."
            )
    await page.locator("[data-buscador-module]").click(timeout=8000)


def _auto_at_defontana_portal(page, path):
    location = urlsplit(page.url)
    return (location.scheme == "https" and location.hostname == "portal.defontana.com"
            and location.path.rstrip("/").lower() == path)


async def _auto_wait_defontana_login(page, *, timeout=30):
    ready = page.get_by_text(re.compile(
        r"^(M[oó]dulos recientes|Todos|Punto de Ventas?|ERP Digital)$", re.I)).filter(visible=True)
    rejected = page.get_by_text(re.compile(
        r"(?:contrase[ñn]a|clave|credenciales|correo|usuario).{0,60}(?:incorrect[ao]s?|inv[áa]lid[ao]s?)"
        r"|(?:incorrect[ao]s?|inv[áa]lid[ao]s?).{0,60}(?:contrase[ñn]a|clave|credenciales|correo|usuario)",
        re.I)).filter(visible=True)
    blocked = page.get_by_text(re.compile(
        r"cuenta.{0,30}bloquead|demasiados intentos|verifica que eres humano|c[oó]digo de verificaci[oó]n",
        re.I)).filter(visible=True)
    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        if _auto_at_defontana_portal(page, "/dashboard") and await ready.count() > 0:
            _auto_log("Acceso a Defontana confirmado en el menú de módulos")
            return
        if await blocked.count() > 0:
            raise DefontanaLoginUnconfirmed(
                "Defontana requiere una verificación o tiene el acceso bloqueado. "
                "Se detuvo el inicio de sesión sin repetir el envío de la contraseña.")
        if await rejected.count() > 0:
            raise TivendoLoginError("Defontana rechazó el correo o la contraseña.")
        await _auto_pause(0.3)
    raise DefontanaLoginUnconfirmed(
        "No se pudo confirmar la entrada al menú del portal de Defontana. "
        "Se detuvo el inicio de sesión sin reenviar la contraseña. "
        "Esto no confirma que la clave sea incorrecta.")


async def _auto_login_defontana(page, usuario: str, password: str):
    _auto_log("Abriendo el inicio de sesión del portal de Defontana")
    await page.goto(config.DEFONTANA_LOGIN_URL, wait_until="domcontentloaded", timeout=30000)
    if _auto_at_defontana_portal(page, "/dashboard"):
        await _auto_wait_defontana_login(page)
        return
    if not _auto_at_defontana_portal(page, "/login"):
        raise AutoDownloadError("No se abrió el formulario del portal de Defontana. No se enviaron credenciales.")
    # Una sesión vigente puede redirigir después de cargar el documento inicial.
    await page.wait_for_function("""() => location.hostname === 'portal.defontana.com' && (
        location.pathname.replace(/\\/$/, '') === '/dashboard' ||
        Array.from(document.querySelectorAll('input[type="password"]')).some(input =>
            input.getClientRects().length > 0 && getComputedStyle(input).visibility === 'visible'))
        """, timeout=20000)
    if _auto_at_defontana_portal(page, "/dashboard"):
        await _auto_wait_defontana_login(page)
        return

    user = page.get_by_label(re.compile(r"correo|e-?mail|usuario", re.I)).or_(page.locator(
        'input[type="email"], input[autocomplete="username"], input[autocomplete="email"], '
        'input[name="email"], input[name="username"]')).filter(visible=True).first
    secret = page.locator('input[type="password"]').filter(visible=True).first
    await user.wait_for(state="visible", timeout=20000)
    await secret.wait_for(state="visible", timeout=20000)
    if not _auto_at_defontana_portal(page, "/login"):
        raise AutoDownloadError("El portal cambió de pantalla antes de ingresar el acceso. Vuelve a actualizar.")
    try:
        await user.fill(usuario)
        await secret.fill(password)
    except Exception as exc:
        raise AutoDownloadError("No se pudieron completar los campos de acceso del portal de Defontana.") from exc
    if not _auto_at_defontana_portal(page, "/login"):
        raise AutoDownloadError("El portal cambió de pantalla antes de confirmar el acceso. Vuelve a actualizar.")
    confirm = page.get_by_role("button", name=re.compile(r"^Confirmar$", re.I)).filter(visible=True).first
    await confirm.wait_for(state="visible", timeout=10000)
    _auto_log("Confirmando acceso en el portal de Defontana")
    try:
        # A partir del clic no se debe reenviar el formulario automáticamente.
        await confirm.click(timeout=10000)
        await _auto_wait_defontana_login(page)
    except (TivendoLoginError, DefontanaLoginUnconfirmed):
        raise
    except Exception as exc:
        raise DefontanaLoginUnconfirmed(
            "No se pudo confirmar el resultado del acceso a Defontana. "
            "Se detuvo el inicio de sesión sin reenviar la contraseña.") from exc


async def _auto_read_company(page) -> str:
    for text in ("MERCADO HOUSE SPA", "MERCADO HOUSE", "NO USAR"):
        try:
            loc = page.get_by_text(text, exact=False).first
            await loc.wait_for(state="visible", timeout=1200)
            value = (await loc.inner_text()).strip().upper()
            if value:
                return value
        except Exception:
            continue

    selectors = [
        "header p:has-text('MERCADO HOUSE')",
        "header p:has-text('NO USAR')",
        "header span:has-text('MERCADO HOUSE')",
        "header span:has-text('NO USAR')",
        "header div:has-text('MERCADO HOUSE')",
        "header div:has-text('NO USAR')",
        "header [class*='company']",
        "header [class*='empresa']",
    ]
    for selector in selectors:
        try:
            loc = page.locator(selector).first
            await loc.wait_for(state="visible", timeout=900)
            value = (await loc.inner_text()).strip().upper()
            if "MERCADO HOUSE" in value or "NO USAR" in value:
                return value
        except Exception:
            continue
    return ""


async def _auto_ensure_mercado_house(page, usuario: str, password: str, *, require_confirmation=False):
    company = await _auto_read_company(page)
    if not company:
        if require_confirmation:
            raise AutoDownloadError("No se pudo confirmar que la sesión esté en Mercado House.")
        _auto_log("No se pudo leer empresa activa; se continúa de todas formas")
        return
    if "MERCADO HOUSE" in company:
        return

    clicked = False
    for selector in (
        "header p:has-text('NO USAR')",
        "header span:has-text('NO USAR')",
        "header div:has-text('NO USAR')",
        "text=NO USAR",
    ):
        try:
            loc = page.locator(selector).first
            if await loc.count() > 0:
                await loc.click()
                clicked = True
                break
        except Exception:
            continue
    if not clicked:
        raise AutoDownloadError("No se pudo abrir el selector de empresa en Defontana.")

    await _auto_pause(0.3)
    try:
        await page.wait_for_selector("text=MERCADO HOUSE SPA", state="visible", timeout=10000)
    except Exception:
        await page.wait_for_selector("text=MERCADO HOUSE", state="visible", timeout=10000)

    for action in (
        lambda: page.get_by_text("MERCADO HOUSE SPA", exact=True).click(),
        lambda: page.locator("text=MERCADO HOUSE SPA").first.click(),
        lambda: page.locator("text=MERCADO HOUSE").last.click(),
    ):
        try:
            await action()
            break
        except Exception:
            continue
    else:
        raise AutoDownloadError("No se pudo seleccionar MERCADO HOUSE SPA.")

    await _auto_wait_light(page, timeout=20000)
    await _auto_pause(0.5)
    if "login" in page.url.lower():
        await _auto_login_defontana(page, usuario, password)

    new_company = await _auto_read_company(page)
    if "MERCADO HOUSE" not in new_company:
        raise AutoDownloadError(f"No se pudo confirmar MERCADO HOUSE. Empresa actual: {new_company or 'desconocida'}")


async def _auto_open_pos(context, page):
    return await _auto_open_defontana_module(
        context, page, "Punto de Ventas", "tivendoapp.defontana.com",
        re.compile(r"^Art[ií]culos$", re.I),
    )


async def _auto_open_pos_section(pos_page, section_link, menu_text: str = "Artículos", timeout: int = 15000):
    """Abre una sección del menú "Artículos" en el POS de Tivendo. Solo hace
    clic en el menú si el enlace de la sección todavía no aparecio en el
    DOM; si ya aparecio pero tarda en volverse visible (animación/carga
    lenta), NO vuelve a hacer clic — es un menú tipo toggle, asi que un
    segundo clic podria CERRARLO de nuevo justo cuando estaba a punto de
    quedar listo."""
    async with _auto_tab_turn():
        if await section_link.count() == 0:
            await pos_page.locator(f"text={menu_text}").first.click()
    await section_link.wait_for(state="visible", timeout=timeout)


def _auto_page_location(page):
    url = urlsplit(page.url)
    location = f"{url.hostname or ''}{url.path}"
    route = url.fragment.split("?", 1)[0]
    if route.startswith("/"):
        location += "#" + route
    return location


async def _auto_navigation_diagnostic(page, stage):
    """Registra la ubicación y controles visibles, sin leer campos de acceso."""
    try:
        location = _auto_page_location(page)
        buttons = await page.get_by_role("button").all_text_contents()
        headings = await page.get_by_role("heading").all_text_contents()
        controls = ", ".join(" ".join(text.split())[:70] for text in buttons[:12])
        titles = ", ".join(" ".join(text.split())[:70] for text in headings[:6])
        _auto_log(f"Diagnóstico de navegación · {stage} · Pantalla {location} · Títulos {titles} · Botones {controls}")
    except Exception:
        _auto_log(f"No se pudo leer el diagnóstico de navegación en la etapa {stage}")


async def _auto_download_from_pos(pos_page, section_name: str, fallback_name: str, download_dir: Path,
                                  *, progress_cb=None) -> Path:
    report = progress_cb or _auto_log
    stage = "abrir el menú de Artículos"

    def step(text):
        nonlocal stage
        stage = text
        report(f"{section_name} · {text}…")

    try:
        step("Abrir el menú de Artículos")
        section_link = pos_page.get_by_role("link", name=section_name, exact=True)
        await _auto_retry(
            f"abrir sección '{section_name}' en Artículos",
            lambda: _auto_open_pos_section(pos_page, section_link),
            attempts=4,
            wait=1.5,
        )
        href = await section_link.get_attribute("href")
        destination = urljoin(pos_page.url, href) if href else ""
        if urlsplit(destination).hostname != "tivendoapp.defontana.com":
            destination = ""
        export = pos_page.get_by_role("button", name="Exportar").filter(visible=True).first
        step("Entrar en la pantalla del listado" if section_name != "Packs" else "Entrar en la pantalla de packs")
        async with _auto_tab_turn():
            await section_link.click()
        try:
            if destination:
                await pos_page.wait_for_url(destination, timeout=15000)
            step("Esperar el botón Exportar")
            await export.wait_for(state="visible", timeout=20000)
        except Exception:
            if not destination:
                raise
            step("Volver a abrir la pantalla porque no apareció Exportar")
            await _auto_navigation_diagnostic(pos_page, stage)
            await pos_page.goto(destination, wait_until="domcontentloaded", timeout=30000)
            step("Esperar el botón Exportar después de reabrir")
            await export.wait_for(state="visible", timeout=30000)

        step("Pulsar Exportar y esperar el archivo")
        async with pos_page.expect_download(timeout=300000) as download_info:
            async with _auto_tab_turn():
                # Sin esperar la respuesta: el servidor tarda y retendría el turno.
                await export.click(no_wait_after=True)
        download = await download_info.value
        step("Guardar el archivo descargado")
        file_name = download.suggested_filename or fallback_name
        target = Path(download_dir) / file_name
        await download.save_as(str(target))
        if not target.is_file() or target.stat().st_size == 0:
            raise AutoDownloadError("Defontana no entregó un archivo completo.")
        report(f"{section_name} · Archivo recibido.")
        return target
    except Exception as exc:
        await _auto_navigation_diagnostic(pos_page, stage)
        detail = error_detail(exc)
        raise AutoDownloadError(f"Falló en la etapa «{stage}». {detail}") from exc


async def _auto_open_erp(context, page, *, direct_url=config.ERP_DASHBOARD_URL):
    return await _auto_open_defontana_module(
        context, page, "ERP Digital", "erp.defontana.com",
        re.compile(r"^(Inventario|Ventas|Clientes y Productos|Listado de Documentos|Categor[ií]as|Maestro de Art[ií]culos)$", re.I),
        direct_url=direct_url,
    )


_ERP_HOME_ROUTES = {"", "/", "/Home", "/dashboard"}


def _auto_erp_route(page):
    location = urlsplit(page.url)
    return location.fragment.split("?", 1)[0] if location.hostname == "erp.defontana.com" else None


async def _auto_wait_erp_home(page, limit=8):
    """Al terminar de arrancar, el ERP va solo a #/Home y descarta la pantalla que se haya abierto."""
    loop = asyncio.get_running_loop()
    started = loop.time()
    while loop.time() - started < limit and _auto_erp_route(page) != "/Home":
        await _auto_pause(0.2)
    _auto_log(f"ERP Digital listo tras {loop.time() - started:.1f} s · Ubicación {_auto_page_location(page)}")


async def _auto_open_erp_route(page, route):
    """Abre la pantalla por su dirección: los enlaces del menú suelen quedar tapados."""
    if _auto_erp_route(page) != route:
        await page.goto(f"https://erp.defontana.com/#{route}", wait_until="domcontentloaded", timeout=30000)


async def _auto_keep_erp_route(page, route):
    """Vuelve a abrir la pantalla si el ERP regresó a su inicio. Devuelve si seguía abierta."""
    current = _auto_erp_route(page)
    if current in {"/PaginaNoEncontrada", "/PaginaSinAcceso"}:
        raise ErpRouteMissing("El ERP no muestra esta pantalla a tu usuario.")
    if current not in _ERP_HOME_ROUTES:
        return True
    await _auto_open_erp_route(page, route)
    await _auto_pause(0.5)
    return False


async def _auto_open_defontana_module(context, page, name, expected_host, ready_text, *, direct_url=None):
    """Confirma el módulo de destino en la misma pestaña o en una nueva."""
    def at_destination(candidate):
        location = urlsplit(candidate.url)
        return (location.hostname == expected_host
                and "/login" not in (location.path + location.fragment).lower())

    old_pages = set(context.pages) - {page}
    last_click = {}
    tried_direct = False
    last_error = None
    destination_seen = False
    destination_page = None
    seen_locations = set()
    loop = asyncio.get_running_loop()
    started = loop.time()
    while loop.time() - started < 45:
        module_loading = any(
            not tab.is_closed() and at_destination(tab)
            for tab in context.pages
        )
        for candidate in reversed(context.pages):
            if candidate.is_closed():
                continue
            host = urlsplit(candidate.url).hostname
            try:
                location = _auto_page_location(candidate)
                if location not in seen_locations:
                    seen_locations.add(location)
                    _auto_log(f"Abrir {name} · Ubicación {location}")
                if at_destination(candidate):
                    destination_seen = True
                    destination_page = candidate
                    if await candidate.get_by_text(ready_text).filter(visible=True).count():
                        _auto_log(f"{name} confirmado; menú de trabajo visible")
                        return candidate
                    continue
                if candidate in old_pages:
                    continue
                if (host in {"portal.defontana.com", "tivendoapp.defontana.com"}
                        and host != expected_host
                        and not module_loading
                        and loop.time() - last_click.get(candidate, started - 8) >= 8):
                    last_click[candidate] = loop.time()
                    _auto_log(f"Seleccionando {name} en el portal de Defontana")
                    await _auto_click_portal_module(candidate, name)
            except Exception as exc:
                # La pestaña puede cerrarse o navegar al completar la autenticación.
                last_error = exc
                continue

        if direct_url and not tried_direct and loop.time() - started >= 12:
            tried_direct = True
            _auto_log(f"{name} sigue en el portal; intentando abrir la ruta directa con la misma sesión")
            fallback = await context.new_page()
            try:
                await fallback.goto(direct_url, wait_until="commit", timeout=10000)
            except Exception:
                pass  # Una redirección puede interrumpir goto y continuar en otra pestaña.
        await _auto_pause(0.4)

    await _auto_navigation_diagnostic(destination_page or page, f"Abrir {name}")
    if destination_seen:
        raise AutoDownloadError(
            f"Se abrió {name}, pero no apareció su menú de trabajo. "
            "La aplicación de Defontana no terminó de cargar."
        )
    if isinstance(last_error, AutoDownloadError):
        raise last_error
    raise AutoDownloadError(
        f"Defontana no terminó de abrir {name}. "
        "Comprueba el acceso a ese módulo o vuelve a intentar la actualización."
    )


async def _auto_click_classic_sales_report(page):
    exact_links = page.get_by_role("link", name="Informes de Ventas", exact=True)
    if await exact_links.count() > 0:
        target = exact_links.last
        await target.scroll_into_view_if_needed(timeout=5000)
        try:
            await target.click(timeout=5000)
        except Exception as exc:
            # El menú desplegable de Tivendo a veces queda encima del enlace.
            # Playwright espera que reciba el clic físico y termina agotando el
            # tiempo; activar el enlace directamente evita esa superposición.
            if "intercepts pointer events" not in str(exc):
                raise
            _auto_log("Menú de Tivendo superpuesto a Informes de Ventas; activando el enlace directamente")
            try:
                await target.evaluate("element => element.click()", timeout=5000)
            except Exception as fallback_exc:
                _auto_log(f"También falló el clic directo de Informes de Ventas: {fallback_exc}")
                raise AutoDownloadError(
                    "No se pudo abrir Informes de Ventas porque el menú de Tivendo quedó superpuesto."
                ) from fallback_exc
        return

    result = await page.evaluate(
        """
        () => {
            const normalize = (txt) => (txt || '').replace(/\\s+/g, ' ').trim();
            const visible = Array.from(document.querySelectorAll('a, [role="link"], li, div, span'))
                .filter((el) => {
                    const text = normalize(el.innerText || el.textContent);
                    if (text !== 'Informes de Ventas') return false;
                    const style = window.getComputedStyle(el);
                    const rect = el.getBoundingClientRect();
                    return style.display !== 'none'
                        && style.visibility !== 'hidden'
                        && rect.width > 0
                        && rect.height > 0;
                });
            const target = visible[visible.length - 1];
            if (!target) return { ok: false, count: visible.length };
            target.scrollIntoView({ block: 'center', inline: 'nearest' });
            target.click();
            return { ok: true, count: visible.length };
        }
        """
    )
    if not result.get("ok"):
        raise AutoDownloadError("No se encontró el enlace clásico 'Informes de Ventas'.")


async def _auto_click_lista_precios_tab(page):
    locator = page.locator("text=Lista de Precios").last
    await _auto_retry(
        "esperar pestaña 'Lista de Precios'",
        lambda: locator.wait_for(state="visible", timeout=25000),
    )
    await locator.scroll_into_view_if_needed()

    for action in (
        lambda: locator.click(timeout=5000),
        lambda: locator.click(timeout=5000, force=True),
    ):
        try:
            await action()
            await _auto_pause(0.5)
            return
        except Exception as exc:
            _auto_log(f"Click Lista de Precios reintentado: {exc}")

    clicked = await page.evaluate(
        """
        () => {
            const normalize = (txt) => (txt || '').replace(/\\s+/g, ' ').trim();
            const visible = (el) => {
                const style = window.getComputedStyle(el);
                const rect = el.getBoundingClientRect();
                return style.display !== 'none'
                    && style.visibility !== 'hidden'
                    && rect.width > 0
                    && rect.height > 0;
            };
            const candidates = Array.from(document.querySelectorAll('a, [role="tab"], [role="link"], li, span, div'))
                .filter((el) => normalize(el.innerText || el.textContent) === 'Lista de Precios' && visible(el));
            const target = candidates[candidates.length - 1];
            if (!target) return false;
            target.scrollIntoView({ block: 'center', inline: 'nearest' });
            target.click();
            return true;
        }
        """
    )
    if not clicked:
        raise AutoDownloadError("No se pudo hacer clic en la pestaña Lista de Precios.")
    await _auto_pause(0.5)


async def _auto_get_price_report_frame(base_page, route=None):
    limit = asyncio.get_running_loop().time() + 30
    while asyncio.get_running_loop().time() < limit:
        if route and not await _auto_keep_erp_route(base_page, route):
            continue
        for frame in base_page.frames:
            try:
                if (await frame.locator("input[type='radio']:visible").count() > 0
                        and await frame.locator("select").count() > 0):
                    return frame
            except Exception:
                pass  # El ERP puede reemplazar el iframe mientras lo carga.
        await _auto_pause(0.3)
    raise AutoDownloadError("El ERP no terminó de mostrar el formulario de Lista de Precios.")


async def _auto_open_price_report(page, step):
    """Abre el informe por su dirección; si no aparece, recarga y llega por el menú."""
    for attempt in range(2):
        try:
            if attempt == 0:
                route = config.ERP_LISTA_PRECIOS_RUTA
                step("Abrir el informe Lista de Precios")
                await _auto_open_erp_route(page, route)
                step("Esperar el formulario de Lista de Precios")
                return await _auto_get_price_report_frame(page, route)
            step("Abrir Informes de Ventas")
            tab = page.locator("text=Lista de Precios").last
            if not await tab.is_visible():
                await page.locator("text=Ventas").first.click()
                await _auto_pause(0.2)
                sales_items = page.locator("text=Ventas")
                if await sales_items.count() >= 2:
                    await sales_items.nth(1).click()
                await _auto_pause(0.2)
                await _auto_click_classic_sales_report(page)
            step("Abrir la pestaña Lista de Precios")
            await _auto_click_lista_precios_tab(page)
            step("Esperar el formulario de Lista de Precios")
            return await _auto_get_price_report_frame(page)
        except Exception:
            if attempt:
                raise
            step("Volver a abrir el informe porque no terminó de cargar")
            await _auto_navigation_diagnostic(page, "Reabrir Lista de Precios")
            await page.reload(wait_until="domcontentloaded", timeout=30000)


async def _auto_try_confirm_popup_download(popup):
    labels = ("Descargar", "Guardar", "Aceptar", "Excel", "Exportar", "Generar", "Continuar")
    for label in labels:
        locators = (
            popup.get_by_role("button", name=label),
            popup.get_by_role("link", name=label),
            popup.locator(f"button:has-text('{label}'), a:has-text('{label}'), input[value*='{label}']"),
        )
        for locator in locators:
            try:
                if await locator.count() > 0:
                    await locator.first.click(timeout=3000, force=True)
                    _auto_log(f"Confirmación en popup: {label}")
                    return True
            except Exception:
                continue
    return False


async def _auto_wait_price_export_download(erp_page, rframe, *, progress_cb=None):
    report = progress_cb or _auto_log
    export_locator = rframe.locator(
        "a:has-text('Exportar'), button:has-text('Exportar'), input[value='Exportar']"
    ).last
    await export_locator.wait_for(state="visible", timeout=15000)
    received = asyncio.get_running_loop().create_future()
    popups, confirmations = [], []

    def on_download(download):
        if not received.done():
            received.set_result(download)

    async def confirm(popup):
        try:
            report("Precios · Esperar la confirmación de la ventana de exportación…")
            await _auto_wait_light(popup, timeout=15000)
            deadline = asyncio.get_running_loop().time() + 15
            while not received.done() and not popup.is_closed():
                if await _auto_try_confirm_popup_download(popup):
                    return  # Confirmar una vez; el archivo puede llegar en cualquiera de las páginas.
                if asyncio.get_running_loop().time() >= deadline:
                    return
                await _auto_pause(0.3)
        except Exception as exc:
            _auto_log(f"Lista de Precios: confirmación pendiente ({type(exc).__name__})")
            await _auto_navigation_diagnostic(popup, "Confirmar exportación de precios")

    def on_popup(popup):
        popups.append(popup)
        # Registrar antes de esperar que cargue: algunos informes descargan al abrirse.
        popup.on("download", on_download)
        confirmations.append(asyncio.create_task(confirm(popup)))

    erp_page.on("download", on_download)
    erp_page.on("popup", on_popup)
    try:
        report("Precios · Pulsar Exportar y esperar el archivo…")
        async with _auto_tab_turn():
            await export_locator.click(force=True, no_wait_after=True)
            deadline = asyncio.get_running_loop().time() + 5
            while not popups and not received.done() and asyncio.get_running_loop().time() < deadline:
                await _auto_pause(0.05)
            if popups and not popups[0].is_closed():
                await _auto_wait_light(popups[0], timeout=2000)
        try:
            download = await asyncio.wait_for(received, timeout=90)
        except asyncio.TimeoutError as exc:
            detail = ("Se abrió la ventana de exportación, pero no entregó el archivo."
                      if popups else "No comenzó la descarga ni apareció una ventana de exportación.")
            raise AutoDownloadError(detail) from exc
        report("Precios · Archivo detectado; esperando que termine la descarga…")
        # Cerrar el popup antes de recibir todos los bytes puede cancelar el archivo.
        failure = await asyncio.wait_for(download.failure(), timeout=300)
        if failure:
            raise AutoDownloadError(f"Defontana no completó la descarga de precios: {failure}")
        return download
    finally:
        erp_page.remove_listener("download", on_download)
        erp_page.remove_listener("popup", on_popup)
        for popup in popups:
            popup.remove_listener("download", on_download)
        for task in confirmations:
            if not task.done():
                task.cancel()
        await asyncio.gather(*confirmations, return_exceptions=True)
        async with _auto_tab_turn():
            await asyncio.gather(*(popup.close() for popup in popups), return_exceptions=True)
        if not received.done():
            received.cancel()


async def _auto_download_price_ranges(erp_page, download_dir: Path, *, progress_cb=None) -> Path:
    report = progress_cb or _auto_log
    stage = "Abrir Informes de Ventas"

    def step(text):
        nonlocal stage
        stage = text
        report(f"Precios · {text}…")

    try:
        rframe = await _auto_open_price_report(erp_page, step)
        step("Seleccionar la lista de precios configurada")
        radio_result = await rframe.evaluate(
            """
        () => {
            const radios = document.querySelectorAll('input[type="radio"]');
            for (const r of radios) {
                const txt = (r.parentElement?.innerText || r.labels?.[0]?.innerText || '');
                if (txt.toLowerCase().includes('una en particular')) {
                    r.click();
                    return 'ok-text';
                }
            }
            if (radios.length >= 2) {
                radios[1].click();
                return 'ok-fallback';
            }
            return 'not-found';
        }
            """
        )
        if radio_result == "not-found":
            raise AutoDownloadError("No se encontró la opción para seleccionar una lista de precios en particular.")

        select_loc = rframe.locator("select").first
        await select_loc.wait_for(state="visible", timeout=10000)
        list_name = _auto_active_price_list_name()
        keyword = list_name.split()[1] if len(list_name.split()) > 1 else list_name
        # La lista puede poblarse después de que aparezca el selector.
        try:
            await select_loc.locator("option").filter(
                has_text=re.compile(re.escape(keyword), re.I)).first.wait_for(state="attached", timeout=15000)
        except Exception:
            pass  # Mostrar abajo las opciones disponibles si falta la lista configurada.
        options = await rframe.evaluate(
            "() => Array.from(document.querySelectorAll('select option')).map(o => ({v: o.value, t: o.text.trim()}))"
        )
        match = next((o for o in options if list_name.upper() in o["t"].upper()), None)
        if not match:
            match = next((o for o in options if keyword.upper() in o["t"].upper()), None)
        if not match:
            found = ", ".join(o["t"] for o in options[:12])
            raise AutoDownloadError(f"No se encontró '{list_name}' en Lista de Precios. Opciones visibles: {found}")

        await select_loc.select_option(value=match["v"])
        await _auto_pause(0.2)
        step("Exportar la lista de precios")
        download = await _auto_wait_price_export_download(erp_page, rframe, progress_cb=report)
        step("Guardar el archivo descargado")
        file_name = download.suggested_filename or "lista_precios.xlsx"
        target = Path(download_dir) / file_name
        await download.save_as(str(target))
        if not target.is_file() or target.stat().st_size == 0:
            raise AutoDownloadError("Defontana no entregó un archivo de precios completo.")
        report("Precios · Archivo recibido.")
        return target
    except Exception as exc:
        await _auto_navigation_diagnostic(erp_page, stage)
        detail = error_detail(exc)
        raise AutoDownloadError(f"Falló en la etapa «{stage}». {detail}") from exc


async def _auto_download_provider_categories(erp_page, staging, progress):
    stage = "Abrir ERP Digital → Inventario → Artículos"

    def step(text):
        nonlocal stage
        stage = text
        progress(f"Proveedores · {text}…")

    erp_page.on("requestfailed", _auto_log_provider_navigation_failure)
    try:
        await erp_page.set_viewport_size({"width": 1920, "height": 960})
        for attempt in range(2):
            export = await _auto_reach_category_export(erp_page, step)
            step("Pulsar Categorías y esperar el archivo")
            try:
                async with erp_page.expect_download(timeout=90000) as download_info:
                    await export.click(timeout=15000)
                break
            except Exception:
                if attempt or _auto_erp_route(erp_page) not in _ERP_HOME_ROUTES:
                    raise  # Solo se repite si el ERP cerró la pantalla antes del clic.
            finally:
                await export.dispose()
        download = await download_info.value
        step("Guardar el archivo descargado")
        target = Path(staging) / "categorias.xlsx"
        await download.save_as(str(target))
        if not target.is_file() or target.stat().st_size == 0:
            raise AutoDownloadError("Defontana no entregó un archivo de Categorías completo.")
        step("Comprobar el Excel de Categorías")
        return sources.read("proveedores", target)
    except Exception as exc:
        await _auto_navigation_diagnostic(erp_page, stage)
        detail = error_detail(exc)
        error_type = ValueError if isinstance(exc, ValueError) else AutoDownloadError
        raise error_type(f"Falló en la etapa «{stage}». {detail}") from exc
    finally:
        erp_page.remove_listener("requestfailed", _auto_log_provider_navigation_failure)


async def _auto_reach_category_export(erp_page, step):
    """Prueba cada entrada a Artículos hasta dar con la descarga de Categorías."""
    tried, failure, reloaded = [], None, False
    while True:
        known = config.ERP_ARTICULOS_RUTAS
        routes = [*(route for route in known if not route.endswith("Beta")),
                  *await _auto_menu_article_routes(erp_page), *known]
        route = next((route for route in routes if route not in tried), None)
        if route is None:
            break
        tried.append(route)
        place = " → ".join(route.strip("/").split("/"))
        try:
            step(f"Abrir ERP Digital → {place}")
            await _auto_open_erp_route(erp_page, route)
            step("Esperar el botón Categorías junto a Limpiar en Resultados")
            return await _auto_find_category_export(erp_page, route)
        except ErpRouteMissing:
            _auto_log(f"Categorías ERP: el menú de este usuario no incluye {place}")
        except Exception as exc:
            await _auto_navigation_diagnostic(erp_page, f"Buscar Categorías en {place}")
            failure = failure or exc
            if not reloaded:
                reloaded = True
                tried.remove(route)
                step("Volver a abrir Artículos porque no terminó de cargar Categorías")
                await erp_page.reload(wait_until="domcontentloaded", timeout=30000)
    if failure:
        raise failure
    raise ErpRouteMissing(
        "Tu usuario de Defontana no tiene la pantalla Artículos en el menú del ERP. "
        "Pide al administrador de Defontana que habilite Inventario → Artículos.")


async def _auto_menu_article_routes(page):
    """Rutas que el menú visible ofrece con el nombre exacto «Artículos»."""
    try:
        return await page.evaluate(r"""() => [...document.querySelectorAll("a[href*='#/']")]
            .filter(link => /^art[ií]culos$/i.test((link.innerText || link.textContent || "").trim()))
            .map(link => link.getAttribute("href").split("#")[1].split("?")[0])""")
    except Exception:
        return []


def _auto_log_provider_navigation_failure(request):
    if not request.is_navigation_request():
        return
    host = urlsplit(request.url).hostname
    failure = request.failure or ""
    if host and host.endswith(".defontana.com") and re.fullmatch(r"net::ERR_[A-Z0-9_]+", failure):
        _auto_log(f"Categorías ERP: no se pudo navegar a {host} ({failure})")


_CATEGORY_EXPORT_CONTROL = r"""
() => {
    const normalize = text => (text || "").normalize("NFD")
        .replace(/[\u0300-\u036f\u200b-\u200f\ufeff]/g, "").replace(/\s+/g, " ").trim().toLowerCase();
    const visible = element => element.getClientRects().length > 0 &&
        getComputedStyle(element).visibility === "visible";
    const icons = "mat-icon, i, svg, [aria-hidden='true']";
    const label = element => {
        const copy = element.cloneNode(true);
        copy.querySelectorAll(icons).forEach(icon => icon.remove());
        return [copy.textContent, element.getAttribute("aria-label"), element.getAttribute("title")].map(normalize);
    };
    const headings = Array.from(document.querySelectorAll("h1,h2,h3,h4,h5,h6,[role=heading],div,span,strong,p"));
    const hasHeading = name => headings.some(element => normalize(element.textContent) === name && visible(element));
    const master = hasHeading("maestro de articulos");
    const results = hasHeading("resultados");
    const actions = Array.from(document.querySelectorAll("button,a,[role=button]")).filter(visible);
    const clear = actions.filter(element => label(element).includes("limpiar"));
    const categories = actions.filter(element => label(element).some(value => value === "categorias" || value === "categoria") &&
        !element.closest("[aria-haspopup],[aria-expanded],[role=combobox],mat-select,[data-bs-toggle=dropdown]"));
    const scored = [];
    for (const action of categories) {
        const bounds = action.getBoundingClientRect();
        const nextToClear = clear.some(reset => {
            const left = reset.getBoundingClientRect();
            return Math.abs((bounds.top + bounds.bottom) - (left.top + left.bottom)) <= 24 &&
                bounds.left >= left.right - 4 && bounds.left - left.right <= 100;
        });
        const downloadIcon = /download|descarg|save_alt|get_app|arrow[_ -]?downward/i.test(action.outerHTML);
        const score = (nextToClear ? 2 : 0) + (downloadIcon ? 1 : 0);
        if (score && (master || results)) scored.push({action, score});
    }
    scored.sort((a, b) => b.score - a.score);
    const target = scored.length && (scored.length === 1 || scored[0].score > scored[1].score)
        ? scored[0].action : null;
    return {target, details: {master, results, clear: clear.length, categories: categories.length,
        buttons: actions.map(element => (label(element).find(Boolean) || "").slice(0, 40)).filter(Boolean).slice(0, 20)}};
}
"""


async def _auto_find_category_export(erp_page, route):
    """El Maestro de Artículos vive dentro del iframe main del ERP."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + 30
    seen = {}
    while loop.time() < deadline:
        if erp_page.is_closed():
            raise AutoDownloadError("Se cerró el navegador antes de abrir la descarga de Categorías.")
        if not await _auto_keep_erp_route(erp_page, route):
            continue
        for frame in sorted(erp_page.frames, key=lambda frame: frame.name != "main"):
            try:
                result = await frame.evaluate_handle(_CATEGORY_EXPORT_CONTROL)
                try:
                    target = await result.get_property("target")
                    export = target.as_element()
                    if export is not None:
                        return export
                    await target.dispose()
                    details = await result.get_property("details")
                    try:
                        seen[frame] = await details.json_value()
                    finally:
                        await details.dispose()
                finally:
                    await result.dispose()
            except Exception:
                continue  # El ERP puede sustituir el iframe mientras lo carga.
        await _auto_pause(0.3)
    screens = [{"host": urlsplit(frame.url).hostname, "main": frame.name == "main", **info}
               for frame, info in seen.items()]
    _auto_log(f"Categorías ERP: diagnóstico de pantallas {screens}")
    if any(info["master"] or (info["results"] and info["clear"])
           for frame, info in seen.items() if frame in erp_page.frames):
        raise AutoDownloadError("El ERP abrió Artículos, pero no identificó la descarga de Categorías junto a Limpiar en Resultados.")
    raise ArticleMasterNotReady("El ERP no terminó de mostrar el Maestro de Artículos. Comprueba el acceso a Inventario → Artículos.")


async def auto_download_sources(usuario: str, password: str, keys, progress_cb=None, *,
                                on_start=None, on_result=None, cancel_event=None):
    """Descarga y valida las fuentes elegidas con un solo inicio de sesión.

    Punto de Ventas y el ERP avanzan a la vez, cada uno en su pestaña y en orden.
    """
    def check_cancelled():
        if cancel_event is not None and cancel_event.is_set():
            raise asyncio.CancelledError

    current = {}  # Último aviso de cada módulo: se muestran juntos mientras avanzan a la vez.

    def progress(text, module=None):
        check_cancelled()
        _auto_log(text)
        if module is None:
            current.clear()
        else:
            current.pop(None, None)
        current[module] = text
        if progress_cb:
            progress_cb("\n".join(current.values()))

    try:
        from playwright.async_api import async_playwright
    except ImportError as exc:
        raise AutoDownloadError("Usa el ejecutable actualizado para descargar los datos automáticamente.") from exc

    async def download(session, key, attempt, folder, progress):
        """Descarga una fuente, la valida y solo entonces la guarda."""
        title = DATA_SOURCES[key].lower()
        report = lambda text: progress(f"Intento {attempt} de 3 · {text}")
        if key in {"articulos", "packs"}:
            pos = await session.pos(progress)
            progress(f"Descargando {title} (intento {attempt} de 3)…")
            section = "Packs" if key == "packs" else "Listado de artículos"
            source = await _auto_download_from_pos(pos, section, f"{key}.xlsx", folder, progress_cb=report)
        else:
            if key == "proveedores" and session.provider_error is not None:
                raise session.provider_error
            erp = await session.erp(progress)
            if key == "proveedores":
                suppliers = await _auto_download_provider_categories(erp, folder, report)
                check_cancelled()
                return suppliers
            progress(f"Descargando {title} (intento {attempt} de 3)…")
            source = await _auto_download_price_ranges(erp, folder, progress_cb=report)
        check_cancelled()
        progress(f"Comprobando el Excel de {title}…")
        parsed = await _auto_read_source(key, source)
        check_cancelled()
        progress(f"Guardando {title}…")
        return _save_downloaded_source(key, source), parsed

    async def download_module(session, module, module_keys, staging):
        report = lambda text: progress(text, module)
        for key in module_keys:
            check_cancelled()
            if on_start:
                on_start(key)
            for attempt in range(1, 4):
                try:
                    with tempfile.TemporaryDirectory(prefix=f"{key}-", dir=staging) as folder:
                        result = await download(session, key, attempt, Path(folder), report)
                except Exception as exc:
                    _auto_log(f"{DATA_SOURCES[key]}: intento {attempt} de 3 fallido. {exc}")
                    if attempt == 3:
                        errors[key] = exc
                        report(f"{DATA_SOURCES[key]}: falló después de 3 intentos.")
                    else:
                        report(f"{DATA_SOURCES[key]}: Falló. Reintentando… (intento {attempt + 1} de 3)")
                        await _auto_pause(2)
                else:
                    loaded[key] = result
                    break
            if on_result:
                on_result(key, loaded.get(key), errors.get(key))
        current.pop(module, None)

    loaded, errors = {}, {}
    watcher = (asyncio.create_task(_auto_cancel_on_event(cancel_event, asyncio.current_task()))
               if cancel_event is not None else None)
    try:
        check_cancelled()
        config.APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="descarga-", dir=config.APP_DATA_DIR) as folder:
            staging = Path(folder)
            async with async_playwright() as playwright:
                browser, context, page = await _auto_new_page(playwright, staging)
                try:
                    progress("Iniciando sesión en el portal de Defontana…")
                    await _auto_retry("iniciar sesión en Defontana",
                                      lambda: _auto_login_defontana(page, usuario, password),
                                      attempts=3, wait=2, progress_cb=progress)
                    session = _Session(context, page)
                    try:
                        await _auto_ensure_mercado_house(page, usuario, password,
                                                         require_confirmation="proveedores" in keys)
                    except (TivendoLoginError, DefontanaLoginUnconfirmed):
                        raise
                    except AutoDownloadError as exc:
                        if "proveedores" not in keys or len(keys) == 1:
                            raise
                        await _auto_ensure_mercado_house(page, usuario, password)
                        session.provider_error = exc

                    modules = [[key for key in keys if key in _POS_SOURCES],
                               [key for key in keys if key not in _POS_SOURCES]]
                    _tabs_lock.set(asyncio.Lock())
                    async with asyncio.TaskGroup() as group:
                        for index, module_keys in enumerate(modules):
                            if module_keys:
                                group.create_task(download_module(session, index, module_keys, staging))
                finally:
                    try:
                        await browser.close()
                    except Exception as exc:
                        _auto_log(f"No se pudo cerrar el navegador de descarga: {type(exc).__name__}")
    except asyncio.CancelledError:
        if cancel_event is None or not cancel_event.is_set():
            raise
    finally:
        if watcher is not None:
            watcher.cancel()
            await asyncio.gather(watcher, return_exceptions=True)
    return loaded, errors


_POS_SOURCES = {"articulos", "packs"}


async def _auto_read_source(key, path):
    """Lee el Excel en otro hilo para no detener la descarga del otro módulo."""
    reading = asyncio.ensure_future(asyncio.to_thread(sources.read, key, path))
    try:
        return await asyncio.shield(reading)
    except asyncio.CancelledError:
        await asyncio.wait({reading})  # Windows no deja borrar el archivo mientras se lee.
        raise


class _Session:
    """Pestañas ya abiertas de una actualización; cada módulo se abre una sola vez."""
    def __init__(self, context, page):
        self.context, self.page = context, page
        self.provider_error = None
        self._pos = self._erp = None

    async def _portal_page(self):
        """Pestaña del portal; otra nueva si un módulo se abrió en la misma y la está usando."""
        if self.page in (self._pos, self._erp):
            self.page = await self.context.new_page()
            await self.page.goto(urljoin(config.DEFONTANA_LOGIN_URL, "/dashboard"),
                                 wait_until="domcontentloaded", timeout=30000)
        return self.page

    async def pos(self, progress):
        async with _auto_tab_turn():
            if self._pos is None:
                progress("Abriendo Punto de Ventas…")
                self._pos = await _auto_open_pos(self.context, await self._portal_page())
        return self._pos

    async def erp(self, progress):
        opened = False
        async with _auto_tab_turn():
            if self._erp is None:
                progress("Abriendo ERP Digital de Defontana…")
                self._erp = await _auto_open_erp(self.context, await self._portal_page())
                opened = True
        if opened:
            await _auto_wait_erp_home(self._erp)
        return self._erp
