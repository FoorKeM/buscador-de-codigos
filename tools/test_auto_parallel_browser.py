"""Actualización completa en Edge headless: portal, Punto de Ventas y ERP simulados y a la vez.

Todas las solicitudes se contestan aquí; no hay red real ni credenciales verdaderas.
Ejecutar: python -m tools.test_auto_parallel_browser
"""
import asyncio
import io
import tempfile
import threading
import time
from pathlib import Path
from unittest import mock
from urllib.parse import urlsplit

import pandas as pd

from buscador import config, defontana
from tools.test_bulk_workflows import exportar_catalogo

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
FORM = """<label>Correo electrónico<input type="email"></label><label>Contraseña<input type="password"></label>
    <button onclick="location.href='/dashboard'">Confirmar</button>"""
POS = """<h1>Punto de Ventas</h1><a href="#" onclick="document.querySelector('#menu').hidden=false;return false">Artículos</a>
    <div id="menu" hidden><a href="/articulos/listado">Listado de artículos</a> <a href="/articulos/packs">Packs</a></div>%s"""
ERP = """<nav><span>Inventario</span><span class="menu-title">Lista de Precios</span></nav><div id="view"></div><script>
    const show = () => {
        const route = location.hash.slice(1);
        const name = route.endsWith("/InformeListaPrecio") ? "price" : route === "/Compras/OrdenCompra/Articulos" ? "supplier" : "";
        if (!name && !["/dashboard", "/Home", "/PaginaNoEncontrada"].includes(route)) { location.hash = "/PaginaNoEncontrada"; return; }
        document.querySelector("#view").innerHTML = name
            ? `<iframe name=main src=/${name}-frame style="width:900px;height:500px"></iframe>` : "";
    };
    addEventListener("hashchange", show); show();
    setTimeout(() => { location.hash = "/Home"; }, 1200);</script>"""
FRAMES = {
    "/price-frame": """<label><input type="radio" name="lista">Todas</label><label><input type="radio" name="lista">Una en particular</label>
        <select><option value="1">LISTA CONFIGURADA</option></select><button onclick="window.open('/price-popup')">Exportar</button>""",
    "/price-popup": "<script>location.href='/precios.xls'</script>",
    "/supplier-frame": """<h2>Resultados</h2><button>Limpiar</button>
        <button onclick="location.href='/categorias.xlsx'">Categorías</button>""",
}


def build_files(folder):
    exportar_catalogo(Path(folder) / "articulos.xlsx")
    packs, categories = io.BytesIO(), io.BytesIO()
    pd.DataFrame([["P1", "PACK", "", "001", "", "", "A022764", "6"]], columns=[
        "Código", "Nombre", "x", "Código barra interno", "y", "z", "Código producto en pack", "Cantidad producto en pack",
    ]).to_excel(packs, index=False)
    with pd.ExcelWriter(categories, engine="openpyxl") as workbook:
        pd.DataFrame({"codigo": [7], "nombre": ["Proveedor de prueba"], "codigoPadre": [None], "nivel": [1]}).to_excel(
            workbook, sheet_name="data", index=False)
    prices = "<table><tr><td>Código Artículo</td><td>Rango 1</td><td>Rango 2</td></tr><tr><td>A022764</td><td>1-5</td><td>6-10</td></tr></table>"
    return {"/articulos.xlsx": (Path(folder) / "articulos.xlsx").read_bytes(), "/packs.xlsx": packs.getvalue(),
            "/precios.xls": prices.encode("utf-8"), "/categorias.xlsx": categories.getvalue()}


async def check(mode, files):
    """mode: «pestañas» (cada módulo en una nueva), «misma» (en la del portal), «erp caído» o «cancelar»."""
    transfers, unexpected, cancel = {}, [], threading.Event()
    real_new_page = defontana._auto_new_page

    async def serve(route):
        url = urlsplit(route.request.url)
        if url.path in files:
            begin = time.monotonic()
            if mode == "cancelar" and url.path == "/packs.xlsx":
                cancel.set()
            await asyncio.sleep(3 if url.path != "/categorias.xlsx" else 0.5)  # El servidor real tarda en preparar el Excel.
            transfers[url.path] = (begin, time.monotonic())
            try:
                await route.fulfill(headers={"Content-Type": XLSX,
                    "Content-Disposition": f'attachment; filename="{url.path[1:]}"'}, body=files[url.path])
            except Exception:
                assert mode == "cancelar"
            return
        body = None
        if url.hostname == "portal.defontana.com":
            action = "location.href='%s'" if mode == "misma" else "window.open('%s')"
            body = FORM if url.path == "/login" else (
                "<p>MERCADO HOUSE SPA</p><button>Todos</button>"
                f"""<button onclick="{action % 'https://tivendoapp.defontana.com/inicio'}">Punto de Ventas</button>"""
                f"""<button onclick="{action % 'https://erp.defontana.com/#/dashboard'}">ERP Digital</button>""")
        elif url.hostname == "tivendoapp.defontana.com":
            source = {"/articulos/listado": "articulos", "/articulos/packs": "packs"}.get(url.path)
            body = POS % (f"<button onclick=\"location.href='/{source}.xlsx'\">Exportar</button>" if source else "")
        elif url.hostname == "erp.defontana.com":
            body = FRAMES.get(url.path, "<p>Fuera de servicio</p>" if mode == "erp caído" else ERP)
        if body is None:
            unexpected.append(route.request.url)
            await route.abort()
        else:
            await route.fulfill(content_type="text/html; charset=utf-8", body="<!doctype html><body>" + body)

    async def new_page(playwright, folder):
        browser, context, page = await real_new_page(playwright, folder)
        await context.route("**/*", serve)
        return browser, context, page

    async def broken_erp(*_args, **_kwargs):
        raise defontana.AutoDownloadError("ERP fuera de servicio")

    messages, results = [], []
    patches = [mock.patch.object(defontana, "_auto_new_page", new_page), mock.patch.object(defontana, "_auto_log"),
               mock.patch.object(defontana, "_auto_active_price_list_name", return_value="LISTA CONFIGURADA")]
    if mode == "erp caído":
        patches.append(mock.patch.object(defontana, "_auto_open_erp", broken_erp))
    started = time.monotonic()
    with patches[0], patches[1], patches[2], (patches[3] if len(patches) > 3 else mock.MagicMock()):
        loaded, errors = await defontana.auto_download_sources(
            "prueba@example.invalid", "clave-ficticia", ("articulos", "packs", "precios", "proveedores"), messages.append,
            on_result=lambda key, _result, _error: results.append(key), cancel_event=cancel)
    elapsed = time.monotonic() - started
    assert not unexpected, unexpected
    if mode == "cancelar":
        assert "packs" not in loaded and "packs" not in errors, (loaded, errors)
    elif mode == "erp caído":
        assert set(loaded) == {"articulos", "packs"} and set(errors) == {"precios", "proveedores"}, errors
    else:
        assert not errors and set(loaded) == {"articulos", "packs", "precios", "proveedores"}, errors
        assert loaded["proveedores"] == {7: "Proveedor de prueba"}
        for key, name in (("articulos", "/articulos.xlsx"), ("packs", "/packs.xlsx"), ("precios", "/precios.xls")):
            assert loaded[key][0].read_bytes() == files[name], f"{key} recibió otro archivo"
        together = [(pos, erp) for pos in ("/articulos.xlsx", "/packs.xlsx") for erp in ("/precios.xls", "/categorias.xlsx")
                    if max(transfers[pos][0], transfers[erp][0]) < min(transfers[pos][1], transfers[erp][1])]
        assert together, f"No se descargaron a la vez: {transfers}"
        assert any("\n" in text for text in messages)
    assert not list(config.APP_DATA_DIR.glob("descarga-*")), "Quedaron archivos temporales"
    print(f"Actualización completa, {mode}: OK ({elapsed:.0f} s, orden {', '.join(results)})", flush=True)


async def main():
    with tempfile.TemporaryDirectory() as folder:
        files = build_files(folder)
    for mode in ("pestañas", "misma", "erp caído", "cancelar"):
        await check(mode, files)


if __name__ == "__main__":
    asyncio.run(main())
