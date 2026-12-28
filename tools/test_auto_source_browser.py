"""Descargas en Edge headless con páginas interceptadas: sin red ni credenciales.

Ejecutar con Playwright instalado: python -m tools.test_auto_source_browser
"""
import json
import asyncio
import io
import tempfile
from pathlib import Path
from urllib.parse import urlsplit
from unittest import mock

from playwright.async_api import async_playwright

import pandas as pd

from buscador import config, defontana


# Menú con el mismo texto que la pestaña del informe, y regreso automático a #/Home al arrancar.
PRICE_SHELL = """<nav><span class="menu-title">Lista de Precios</span><a href="#/Ventas/Ventas/InformesDeVenta">Informes de Ventas</a>
    <span>Ventas</span></nav><div id="view"></div><script>
    const menuOnly = %s;
    const form = "<iframe name=main src=/price-frame style='width:900px;height:400px'></iframe>";
    const show = () => {
        const route = location.hash.slice(1), view = document.querySelector("#view");
        document.querySelector(".menu-title").hidden = route === "/PaginaNoEncontrada";
        if (route.endsWith("/InformeListaPrecio")) {
            if (menuOnly) { location.hash = "/PaginaNoEncontrada"; return; }
            setTimeout(() => { if (location.hash.slice(1) === route) view.innerHTML = form; }, 400);
        } else if (route.endsWith("/InformesDeVenta")) {
            view.innerHTML = "<button>Lista de Precios</button><div></div>";
            view.firstChild.onclick = () => { view.lastChild.innerHTML = form; };
        } else view.innerHTML = "";
    };
    addEventListener("hashchange", show); show();
    if (location.hash === "#/dashboard") setTimeout(() => { location.hash = "/Home"; }, %d);</script>"""


async def check_article_menu(browser, categories, offered, menu_link, home_after=1500):
    """El ERP real manda a PaginaNoEncontrada las pantallas que no están en el menú del usuario."""
    link = f'<a href="#{offered}">Artículos</a>' if menu_link else ""
    shell = """<nav><span>Inventario</span>%s</nav><div id="view"></div><script>
        const show = () => {
            const route = location.hash.slice(1);
            if (!["/dashboard", "/Home", "/PaginaNoEncontrada"].includes(route) && route !== %s) {
                location.hash = "/PaginaNoEncontrada"; return;
            }
            document.querySelector("#view").innerHTML = route === %s
                ? '<iframe name="main" src="/supplier-frame" style="width:100%%;height:600px"></iframe>' : "";
        };
        addEventListener("hashchange", show); show();
        setTimeout(() => { location.hash = "/Home"; }, %d);</script>""" % (link, json.dumps(offered), json.dumps(offered), home_after)

    async def respond(route):
        if urlsplit(route.request.url).path == "/":
            await route.fulfill(content_type="text/html; charset=utf-8", body=shell)
        else:
            await categories(route)

    context = await browser.new_context(accept_downloads=True, service_workers="block")
    try:
        await context.route("**/*", respond)
        page = await context.new_page()
        await page.goto(config.ERP_DASHBOARD_URL)
        with tempfile.TemporaryDirectory() as directory, mock.patch.object(defontana, "_auto_log"):
            started = asyncio.get_running_loop().time()
            try:
                result = await defontana._auto_download_provider_categories(page, Path(directory), lambda _: None)
            except defontana.AutoDownloadError as error:
                assert offered is None and "no tiene la pantalla Artículos" in str(error), error
                assert asyncio.get_running_loop().time() - started < 15, "Tardó demasiado en avisar"
            else:
                assert offered and result == {7: "Proveedor de prueba"}, result
                assert page.url.endswith((offered, "/Home")), page.url
                assert asyncio.get_running_loop().time() - started < 15, "Tardó demasiado"
        print(f"Proveedores: menú con {offered or 'ninguna entrada a Artículos'}: OK")
    finally:
        await context.close()


async def main():
    workbook = io.BytesIO()
    pd.DataFrame({"codigo": [7], "nombre": ["Proveedor de prueba"],
                      "codigoPadre": [None], "nivel": [1]}).to_excel(workbook, sheet_name="data", index=False)
    xlsx = workbook.getvalue()

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(channel="msedge", headless=True)
        try:
            for mode, menu_only, home_after in (
                    ("direct", False, 1500), ("popup-auto", False, 1500), ("popup-confirm", False, 1500),
                    ("popup-origin", False, 1500), ("direct", False, 300), ("direct", False, 60000), ("direct", True, 300)):
                context = await browser.new_context(accept_downloads=True)
                exports = []

                async def serve(route):
                    path = defontana.urlsplit(route.request.url).path
                    if path.endswith(".xlsx"):
                        exports.append(path)
                        await route.fulfill(status=200, headers={
                            "Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                            "Content-Disposition": 'attachment; filename="precios.xlsx"',
                        }, body=xlsx)
                        return
                    if path == "/price-frame":
                        action = ("location.href='/prices.xlsx'" if mode == "direct"
                                  else f"window.open('/{mode}', '_blank')")
                        body = f'''<label><input type="radio" name="lista">Todas</label>
                            <label><input type="radio" name="lista">Una en particular</label>
                            <select><option value="otra">OTRA LISTA</option></select>
                            <script>setTimeout(()=>document.querySelector('select').add(new Option('LISTA CONFIGURADA','correcta')),500)</script>
                            <button onclick="if(document.querySelector('select').value==='correcta'){{{action}}}">Exportar</button>'''
                    elif path == "/popup-auto":
                        body = "<script>setTimeout(()=>location.href='/prices.xlsx',100)</script>"
                    elif path == "/popup-confirm":
                        body = "<script>setTimeout(()=>document.body.innerHTML=`<button onclick=\"location.href='/prices.xlsx'\">Aceptar</button>`,400)</script>"
                    elif path == "/popup-origin":
                        body = '''<button onclick="window.opener.location.href='/prices.xlsx';window.close()">Aceptar</button>'''
                    else:
                        body = PRICE_SHELL % (json.dumps(menu_only), home_after)
                    await route.fulfill(content_type="text/html; charset=utf-8", body="<html><body>" + body + "</body></html>")

                await context.route("**/*", serve)
                page = await context.new_page()
                await page.goto(config.ERP_DASHBOARD_URL)
                with tempfile.TemporaryDirectory() as directory, \
                     mock.patch.object(defontana, "_auto_active_price_list_name", return_value="LISTA CONFIGURADA"), \
                     mock.patch.object(defontana, "_auto_log"):
                    started = asyncio.get_running_loop().time()
                    await defontana._auto_wait_erp_home(page, limit=2)
                    result = await defontana._auto_download_price_ranges(page, Path(directory))
                    assert asyncio.get_running_loop().time() - started < 20, "Tardó demasiado"
                    assert result.read_bytes() == xlsx, mode
                assert exports == ["/prices.xlsx"], (mode, exports)
                report_pages = [p for p in context.pages if defontana.urlsplit(p.url).hostname == "erp.defontana.com"]
                assert report_pages == [page], (mode, [p.url for p in report_pages])
                await context.close()
                print(f"Precios: {mode}, lista correcta, una exportación, ventana temporal cerrada: OK")

            context = await browser.new_context(accept_downloads=True)

            async def categories(route):
                path = defontana.urlsplit(route.request.url).path
                if path.endswith(".xlsx"):
                    await route.fulfill(status=200, headers={
                        "Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        "Content-Disposition": 'attachment; filename="categorias.xlsx"',
                    }, body=xlsx)
                elif path == "/supplier-frame":
                    await route.fulfill(content_type="text/html; charset=utf-8", body='''
                        <h1>Maestro de Artículos</h1><h2>Resultados</h2>
                        <select aria-label="Categorías"><option>Categorías</option></select>
                        <button>Limpiar</button>
                        <button onclick="location.href='/categories.xlsx'"><i>download</i>Categorías</button>''')
                else:
                    await route.fulfill(content_type="text/html; charset=utf-8", body='''
                        <p>ERP Digital</p><iframe name="main" src="/supplier-frame" style="width:100%;height:600px"></iframe>''')

            await context.route("**/*", categories)
            page = await context.new_page()
            await page.goto(config.ERP_ARTICULOS_URL)
            with tempfile.TemporaryDirectory() as directory, mock.patch.object(defontana, "_auto_log"):
                result = await defontana._auto_download_provider_categories(page, Path(directory), lambda _: None)
            assert result == {7: "Proveedor de prueba"}, result
            await context.close()
            print("Proveedores: Categorías en iframe junto a Limpiar, Excel validado: OK")
            for offered, menu_link in (("/Inventario/Inventario/ArticulosBeta", False),
                                       ("/Compras/OrdenCompra/Articulos", False),
                                       ("/Inventario/Maestros/NuevosArticulos", True), (None, False)):
                await check_article_menu(browser, categories, offered, menu_link)
            # El ERP vuelve a su inicio en distintos momentos, también justo antes del clic.
            for home_after in (100, 300, 500, 700, 900):
                await check_article_menu(browser, categories, config.ERP_ARTICULOS_RUTAS[0], False, home_after)
        finally:
            await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
