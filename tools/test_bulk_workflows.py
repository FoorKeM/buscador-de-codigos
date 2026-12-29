"""Regresiones del ingreso masivo; usa datos temporales y no conecta a Tivendo."""

import asyncio
import sys
import tempfile
import tkinter as tk
import types
import unittest
from pathlib import Path
from tkinter import ttk
from unittest import mock

import pandas as pd

from buscador import articles, config, defontana, storage
from buscador.articles import calcular_secuencia_articulos, leer_catalogo_articulos
from buscador.pasted import parse_table
from buscador.ui import article_creation, price_changes
from buscador.ui.app import RootApp
from buscador.ui.article_creation import ArticleCreationView
from buscador.ui.price_changes import PriceChangesView
from buscador.ui.theme import configure_ui


def catalogo():
    return pd.DataFrame([
        ("A202822", "NO DISPONIBLE", "99999", "No"),
        ("A022764", "GALLETAS", "990", "Si"),
        ("A19119", "NO DISPONIBLE", "111", "No"),
        ("A022766", "PALMERITAS DULCEDIA 150gr", "1290", "Sí"),
        ("A099999", "NO DISPONIBLE.", "111", "Si"),
        ("A022765", "QUESO", "11160", "Si"),
        ("A999998", "OTRO INACTIVO", "111", "Inactivo"),
    ], columns=["codigo", "nombre", "precio", "activo"])


def exportar_catalogo(path):
    df = catalogo().rename(columns={"codigo": "Código", "nombre": "Nombre", "precio": "Precio", "activo": "Activo"})
    df["Código barra interno"] = [f"00{i}" for i in range(len(df))]
    # Encabezado en una fila distinta de la antigua posición fija.
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        df.to_excel(writer, startrow=2, index=False)


class SecuenciaTests(unittest.TestCase):
    def test_continua_tras_maximo_valido_sin_rellenar_huecos(self):
        result = calcular_secuencia_articulos(catalogo())
        self.assertEqual(result["ultimo"], "A022766")
        self.assertEqual(result["siguiente"], "A022767")
        self.assertEqual(result["validos"], 3)

    def test_inactivos_excluidos_siguen_ocupando_codigos(self):
        df = pd.concat([catalogo(), pd.DataFrame([
            ("A022767", "NO DISPONIBLE", "0", "No")], columns=catalogo().columns)], ignore_index=True)
        self.assertEqual(calcular_secuencia_articulos(df)["siguiente"], "A022768")

    def test_sin_estado_o_sin_secuencia_no_inventa_codigo(self):
        self.assertEqual(calcular_secuencia_articulos(catalogo().drop(columns="activo"))["siguiente"], "")
        self.assertEqual(calcular_secuencia_articulos(catalogo().iloc[:1])["siguiente"], "")

    def test_catalogo_lee_encabezado_real_y_conserva_estado(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "listado.xlsx"
            exportar_catalogo(path)
            result = leer_catalogo_articulos(path)
            self.assertEqual(calcular_secuencia_articulos(result)["siguiente"], "A022767")
            self.assertEqual(result.loc[0, "activo"], "No")

    def test_tabla_excel_admite_encabezados_y_columna_opcional_vacia(self):
        rows = parse_table("Nombre\tPrecio\tBarra\nGalletas\t1290\t00123", 4, {"nombre"})
        self.assertEqual(rows, [["Galletas", "1290", "00123", ""]])

    def test_fecha_solo_se_atribuye_al_archivo_correspondiente(self):
        with tempfile.TemporaryDirectory() as directory:
            metadata = Path(directory) / "ultima.json"
            articles = Path(directory) / "articulos.xlsx"
            with mock.patch.object(config, "AUTO_LAST_LOAD_PATH", metadata):
                storage.save_resource_load("packs", Path(directory) / "packs.xlsx")
                storage.save_resource_load("precios", Path(directory) / "precios.xlsx")
                old = storage.load_auto_last_load()
                storage.save_resource_load("articulos", articles)
                new = storage.load_auto_last_load()
                self.assertEqual(new["packs"], old["packs"])
                self.assertEqual(new["precios"], old["precios"])
                self.assertEqual(new["packs_downloaded_at"], old["packs_downloaded_at"])
                self.assertEqual(new["precios_downloaded_at"], old["precios_downloaded_at"])
                self.assertNotIn("sin fecha", storage.source_date("articulos", articles))
                self.assertIn("sin fecha", storage.source_date("articulos", Path(directory) / "otro.xlsx"))


class DescargaTests(unittest.TestCase):
    def test_descarga_solo_articulos_no_borra_packs_ni_precios(self):
        class Context:
            async def __aenter__(self):
                return object()
            async def __aexit__(self, *args):
                return False

        module = types.ModuleType("playwright.async_api")
        module.async_playwright = Context
        browser = types.SimpleNamespace(close=mock.AsyncMock())
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            downloads = data / "downloads"
            downloads.mkdir()
            packs = downloads / "packs.xlsx"
            prices = downloads / "precios.xlsx"
            packs.write_bytes(b"packs originales")
            prices.write_bytes(b"precios originales")

            async def download(page, name, fallback, staging, **_):
                path = staging / "listado.xlsx"
                exportar_catalogo(path)
                return path

            with mock.patch.dict(sys.modules, {"playwright": types.ModuleType("playwright"), "playwright.async_api": module}), \
                 mock.patch.object(config, "APP_DATA_DIR", data), \
                 mock.patch.object(config, "AUTO_DOWNLOAD_DIR", downloads), \
                 mock.patch.object(defontana, "_auto_log"), \
                 mock.patch.object(defontana, "_auto_pause", mock.AsyncMock()), \
                 mock.patch.object(defontana, "_auto_new_page", mock.AsyncMock(return_value=(browser, object(), object()))), \
                 mock.patch.object(defontana, "_auto_login_defontana", mock.AsyncMock()), \
                 mock.patch.object(defontana, "_auto_ensure_mercado_house", mock.AsyncMock()), \
                 mock.patch.object(defontana, "_auto_open_pos", mock.AsyncMock()), \
                 mock.patch.object(defontana, "_auto_download_from_pos", download):
                loaded, errors = asyncio.run(defontana.auto_download_sources("prueba", "prueba", ("articulos",)))
                self.assertEqual(errors, {})
                path, df = loaded["articulos"]
                self.assertTrue(path.is_file())
                self.assertEqual(calcular_secuencia_articulos(df)["siguiente"], "A022767")
                self.assertEqual(packs.read_bytes(), b"packs originales")
                self.assertEqual(prices.read_bytes(), b"precios originales")
                browser.close.assert_awaited_once()
                previous = path.read_bytes()

                async def invalid_download(page, name, fallback, staging, **_):
                    source = staging / "listado.xlsx"
                    pd.DataFrame({"Contenido incorrecto": ["sin artículos"]}).to_excel(source, index=False)
                    return source

                with mock.patch.object(defontana, "_auto_download_from_pos", invalid_download):
                    loaded, errors = asyncio.run(defontana.auto_download_sources("prueba", "prueba", ("articulos",)))
                self.assertEqual(loaded, {})
                self.assertIsInstance(errors["articulos"], ValueError)
                self.assertEqual(path.read_bytes(), previous)
                self.assertEqual(packs.read_bytes(), b"packs originales")
                self.assertEqual(prices.read_bytes(), b"precios originales")


class InterfazTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.geometry("1120x720+15000+15000")
        configure_ui(self.root)
        self.empresas = mock.patch.object(storage, "load_empresas", return_value={7: "PROVEEDOR DE PRUEBA"})
        self.empresas.start()

    def tearDown(self):
        self.root.update_idletasks()
        self.root.destroy()
        self.empresas.stop()

    def articulos(self):
        view = ArticleCreationView(self.root, None, mock.Mock())
        data = catalogo()
        view.articles_ready(Path("listado_prueba.xlsx"),
                            (data, articles.codigos_reservados(data), calcular_secuencia_articulos(data)))
        return view

    def assertVisible(self, widget):
        self.root.update()
        self.assertTrue(widget.winfo_ismapped(), str(widget))
        x, y = widget.winfo_rootx() - self.root.winfo_rootx(), widget.winfo_rooty() - self.root.winfo_rooty()
        self.assertGreaterEqual(x, 0)
        self.assertGreaterEqual(y, 0)
        self.assertLessEqual(x + widget.winfo_width(), self.root.winfo_width() + 1)
        self.assertLessEqual(y + widget.winfo_height(), self.root.winfo_height() + 1)

    def test_categoria_opcional_y_revisar_dos_veces_no_mueve_la_numeracion(self):
        view = self.articulos()
        self.assertEqual(view.var_categoria.get(), "")
        self.assertEqual(view.var_codigo.get(), "A022767")
        view.load_rows([["GALLETAS", "1290", "00123", "G01"], ["JUGO", "1990", "00456", ""]])
        view.review()
        first = view.rows
        self.assertEqual([row["Código"] for row in first], ["A022767", "A022768"])
        self.assertEqual([row["Id Categoría"] for row in first], ["", ""])
        view.review()
        self.assertEqual(view.rows, first)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ingreso.xlsx"
            with mock.patch.object(article_creation.filedialog, "asksaveasfilename", return_value=str(path)), \
                 mock.patch.object(article_creation.messagebox, "showinfo"):
                view.export()
            output = pd.read_excel(path, dtype=str).fillna("")
            self.assertEqual(tuple(output.columns), articles.COLUMNAS_INGRESO)
            self.assertEqual(output["Código"].tolist(), ["A022767", "A022768"])
            self.assertEqual(output["Nombre"].tolist(), ["GALLETAS - G01", "JUGO - 00456"])
            self.assertEqual(output["Código barra interno"].tolist(), ["00123", "00456"])
            self.assertEqual(output["Código barra externo"].tolist(), ["MHG01", "MH00456"])
            self.assertEqual(output["Id Categoría"].tolist(), ["", ""])
        view.var_categoria.set("PROVEEDOR DE PRUEBA")
        view.review()
        self.assertEqual([row["Id Categoría"] for row in view.rows], [7, 7])

    def test_practica_no_se_puede_exportar(self):
        view = self.articulos()
        view.load_example()
        view.review()
        self.assertEqual(len(view.rows), 2)
        with mock.patch.object(article_creation.filedialog, "asksaveasfilename") as save, \
             mock.patch.object(article_creation.messagebox, "showinfo"):
            view.export()
            save.assert_not_called()

    def test_codigo_existente_se_pregunta_una_sola_vez(self):
        view = self.articulos()
        view.var_manual.set(True)
        view.var_codigo.set("a022764")
        view.load_rows([["GALLETAS", "1290", "00123", ""], ["JUGO", "1990", "00456", ""]])
        with mock.patch.object(view, "ask_existing_code", return_value="reemplazar") as ask:
            view.go_to_paste()
            view.review()
            view.go_to_paste()
        ask.assert_called_once_with("A022764", "A022768" if "A022767" in view.reserved else "A022767")
        self.assertEqual([row["Código"] for row in view.rows], ["A022764", "A022767"])
        view.var_codigo.set("A022765")
        with mock.patch.object(view, "ask_existing_code", return_value="siguiente"):
            view.go_to_paste()
        self.assertEqual(view.var_codigo.get(), "A022767")

    def answer(self, label):
        """Pulsa un botón del próximo diálogo. Devuelve los textos que mostró."""
        seen = []

        def press():
            dialog = next(child for child in self.root.winfo_children() if isinstance(child, tk.Toplevel))
            widgets = [dialog]
            for widget in widgets:
                widgets.extend(widget.winfo_children())
            seen.extend(widget.cget("text") for widget in widgets if isinstance(widget, (ttk.Button, ttk.Label)))
            button = next((widget for widget in widgets
                           if isinstance(widget, ttk.Button) and widget.cget("text") == label), None)
            (button.invoke if button else dialog.destroy)()  # Si falta el botón, no dejar la prueba esperando.

        self.root.after(200, press)
        return seen

    def test_el_aviso_del_filtro_muestra_las_filas_y_responde_a_sus_botones(self):
        view = PriceChangesView(self.root, None, None, mock.Mock())
        view.articles_ready(Path("listado.xlsx"), ({"001": [("A022765", "QUESO")], "002": [("A022766", "PALMERITAS")]}, {}, ""))
        for label, expected in (("Exportar todas", 2), ("Solo las visibles", 1), ("Cancelar", None)):
            with self.subTest(label=label), tempfile.TemporaryDirectory() as directory:
                view.load_rows([["001", "1", "1000", "1290"], ["002", "1", "1000", "2990"]])
                view.review()
                view.var_filter.set("queso")
                view.fill_review()
                self.root.update()
                path = Path(directory) / "precios.xlsx"
                seen = self.answer(label)
                with mock.patch.object(price_changes.filedialog, "asksaveasfilename", return_value=str(path)), \
                     mock.patch.object(price_changes.messagebox, "showinfo"):
                    view.export()
                self.assertIn(label, seen)
                self.assertTrue(any("«queso» deja a la vista 1 de 2 filas" in text for text in seen), seen)
                self.assertEqual(len(pd.read_excel(path)) if path.exists() else None, expected)

    def test_el_aviso_de_codigo_existente_responde_a_sus_botones(self):
        view = self.articulos()
        for label, expected in (("Reemplazar datos", "reemplazar"), ("Continuar con A022768", "siguiente"),
                                ("Cancelar", "cancelar")):
            with self.subTest(label=label):
                seen = self.answer(label)
                self.assertEqual(view.ask_existing_code("A022764", "A022768"), expected)
                self.assertIn(label, seen)
                self.assertTrue(any("GALLETAS" in text for text in seen), seen)

    def test_editar_precio_con_columnas_resumidas_modifica_el_precio(self):
        view = self.articulos()
        view.load_rows([["GALLETAS", "1290", "00123", ""], ["JUGO", "1990", "00456", ""]])
        view.review()
        self.root.update()
        row = view.tree.get_children()[0]
        x, y, width, height = view.tree.bbox(row, "Precio")
        for _click in range(2):
            view.tree.event_generate("<Button-1>", x=x + width // 2, y=y + height // 2)
            view.tree.event_generate("<ButtonRelease-1>", x=x + width // 2, y=y + height // 2)
        self.root.update()
        editor = next(child for child in view.tree.winfo_children() if isinstance(child, tk.Entry))
        editor.delete(0, "end")
        editor.insert(0, "2000")
        editor.event_generate("<FocusOut>")
        self.root.update()
        self.assertEqual(str(view.rows[0]["Precio"]), "2000")
        self.assertEqual(view.rows[0]["Unidad"], "UN")

    def test_actualizar_listado_sincroniza_inicio_y_asistente(self):
        self.root.destroy()
        with tempfile.TemporaryDirectory() as directory, \
             mock.patch.object(config, "AUTO_LAST_LOAD_PATH", Path(directory) / "ultima.json"), \
             mock.patch.object(config, "CACHE_DIR", Path(directory) / "cache"):
            path = Path(directory) / "nuevo_listado.xlsx"
            exportar_catalogo(path)
            data = leer_catalogo_articulos(path)
            self.root = RootApp()
            self.root.geometry("1120x720+15000+15000")
            self.root.source_paths["packs"] = Path("packs_anteriores.xlsx")
            self.root.ask_auto_credentials = lambda: ("usuario_prueba", "clave_prueba")
            self.root.open_article_creation()
            view = next(child for child in self.root.winfo_children() if isinstance(child, ArticleCreationView))
            timeout = self.root.after(5000, self.root.quit)

            def wait():
                self.root.quit() if view.catalog is not None else self.root.after(20, wait)

            with mock.patch("buscador.ui.app.auto_download_sources",
                            mock.AsyncMock(return_value=({"articulos": (path, data)}, {}))) as download:
                view.update_articles()
                wait()
                self.root.mainloop()
            self.root.after_cancel(timeout)
            self.assertEqual(download.await_args.args[2], ("articulos",))
            self.assertEqual(self.root.source_paths["articulos"], path)
            self.assertEqual(self.root.source_paths["packs"], Path("packs_anteriores.xlsx"))
            self.assertIn(storage.source_date("articulos", path), view.lbl_fecha.cget("text"))
            self.assertEqual(view.var_codigo.get(), "A022767")
            self.assertFalse([child for child in self.root.winfo_children() if isinstance(child, tk.Toplevel)])

    def test_controles_esenciales_en_ambos_tamanos(self):
        view = self.articulos()
        view.load_rows([["A", "10", "001", ""], ["B", "20", "002", ""]])
        view.review()
        for size in ("1120x720", "960x620"):
            self.root.geometry(size + "+15000+15000")
            for step, controls in ((1, (view.btn_actualizar, view.entry_codigo, view.combo_categoria, view.btn_paso2)),
                                   (2, (view.texts[0], view.texts[3], view.btn_revisar)),
                                   (3, (view.tree, view.btn_generar))):
                view.show_step(step)
                for control in controls:
                    self.assertVisible(control)

    def test_precios_conserva_filas_vacias_y_exporta_formato_original(self):
        view = PriceChangesView(self.root, None, None, mock.Mock())
        self.root.update()
        self.assertTrue(view.steps[0].winfo_ismapped())
        view.articles_ready(Path("listado.xlsx"), ({"001": [("A022765", "QUESO")], "002": [("A022766", "PALMERITAS")]}, {}, ""))
        view.load_rows([["001", "1", "1000", "1290"], ["", "1", "1000", "1990"], ["002", "1", "1000", "2990"]])
        self.assertFalse(view.check_pasted())
        self.assertIn("Fila 2", view.lbl_pegado.cget("text"))
        self.assertEqual([values[0] for _line, values in view.pasted_rows()], ["001", "", "002"])
        view.load_rows([["001", "1", "1000", "1290"], ["002", "1", "1000", "2990"]])
        view.review()
        compact = ("Código", "Nombre", "CodigoBarraInterno", "RangoInicial1", "RangoFinal1", "Precio1", "RangoExistente")
        for shown in (True, False):
            view.var_opciones.set(shown)
            view.toggle_options()
            self.root.update()
            self.assertEqual(bool(view.options.winfo_ismapped()), shown)
            self.assertEqual(tuple(view.tree["displaycolumns"]), compact)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "precios.xlsx"
            with mock.patch.object(price_changes.filedialog, "asksaveasfilename", return_value=str(path)), \
                 mock.patch.object(price_changes.messagebox, "showinfo"):
                view.export()
            output = pd.read_excel(path, dtype=str).fillna("")
            self.assertEqual(output.columns.tolist(), ["Código", "RangoInicial1", "RangoFinal1", "Precio1", "RangoInicial2", "RangoFinal2", "Precio2"])
            self.assertEqual(output["Código"].tolist(), ["A022765", "A022766"])
            self.assertEqual(output["Precio1"].tolist(), ["1290", "2990"])
        for size in ("1120x720", "960x620"):
            self.root.geometry(size + "+15000+15000")
            for step, controls in ((1, (view.btn_to_paste,)), (2, (view.texts[0], view.texts[3], view.btn_revisar)),
                                   (3, (view.tree, view.btn_exportar))):
                view.show_step(step)
                for control in controls:
                    self.assertVisible(control)


if __name__ == "__main__":
    unittest.main(verbosity=2)
