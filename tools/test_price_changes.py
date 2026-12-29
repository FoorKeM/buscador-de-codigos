"""Cambios masivos de precios: usa controles reales ocultos, sin descargas ni red."""
import gc
import tempfile
import tkinter as tk
import types
import unittest
from pathlib import Path
from unittest import mock

import pandas as pd

import buscador
from buscador import cache, config, sources
from buscador.price_ranges import load_price_ranges_data, resumen_rango_venta
from buscador.prices import COLUMNAS_TIVENDO, articulos_por_barra, clean_price
from buscador.ui import price_changes
from buscador.ui.app import RootApp
from buscador.ui.price_changes import PriceChangesView

REPORT = '''<table><tr><td>Código artículo</td><td>Rango 1</td><td>Precio Unitario 1</td><td>Rango 2</td><td>Precio Unitario 2</td></tr>
<tr><td>A022766</td><td>(1 - 9,999)</td><td>1,290</td><td>(10 - 999)</td><td>990</td></tr></table>'''


def content(text):
    return text.get("1.0", "end-1c")


class ViewTestCase(unittest.TestCase):
    """Crea la ventana principal sin mostrarla."""
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        # Los restos de esta ventana se limpian aquí; si no, frenarían el hilo de otra prueba.
        self.addCleanup(gc.collect)
        self.addCleanup(self.root.destroy)
        self.root.update_articles = mock.Mock()

    def make_view(self, ready=True):
        view = PriceChangesView(self.root, None, None, mock.Mock())
        if ready:
            view.articles_ready(Path("guardado.xlsx"), (
                {"00123": [("A022766", "PALMERITAS")]},
                {"A022766": {"rango1": "(1 - 1)", "rango2": "(2 - 100)"}}, "Archivo de prueba"))
        return view

    def paste_view(self, rows):
        view = self.make_view()
        if rows:
            view.load_rows(rows)
        return view

    @staticmethod
    def pasted(view):
        rows = [values for _line, values in view.pasted_rows()]
        return [row[0] for row in rows], [clean_price(row[3]) for row in rows]


class PriceChangesTests(ViewTestCase):
    def test_entrar_usa_archivo_guardado_sin_descargas_ni_tareas_programadas(self):
        with mock.patch.object(PriceChangesView, "load_articles") as local_load:
            PriceChangesView(self.root, Path("guardado.xlsx"), None, mock.Mock())
        local_load.assert_called_once_with(Path("guardado.xlsx"))
        self.root.update_articles.assert_not_called()

    def test_solo_el_boton_manual_solicita_articulos(self):
        view = self.make_view()
        view.update_articles()
        self.root.update_articles.assert_called_once_with(view.load_articles)

    def test_continuar_no_depende_de_una_lista_de_precios(self):
        view = self.make_view(ready=False)
        self.assertEqual(str(view.btn_to_paste.cget("state")), "disabled")
        view.articles_ready(Path("x.xlsx"), ({}, {}, "Rangos: sin archivo"))
        self.assertEqual(str(view.btn_to_paste.cget("state")), "normal")
        view.articles_busy = True
        view._refresh_buttons()
        self.assertEqual(str(view.btn_to_paste.cget("state")), "disabled")

    def test_tras_error_de_carga_se_puede_seguir_con_el_listado_anterior(self):
        view = self.make_view()
        previous = view.products
        with mock.patch.object(price_changes.messagebox, "showerror", side_effect=lambda *_: self.root.quit()) as error:
            view.load_articles(Path("no_existe.xlsx"))
            self.assertTrue(view.articles_busy)
            self.root.after(5000, self.root.quit)
            self.root.mainloop()
        error.assert_called_once()
        self.assertIs(view.products, previous)
        self.assertFalse(view.articles_busy)
        self.assertEqual(str(view.btn_to_paste.cget("state")), "normal")

    def export(self, view):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "exportacion.xlsx"
            with mock.patch.object(price_changes.filedialog, "asksaveasfilename", return_value=str(path)), \
                 mock.patch.object(price_changes.messagebox, "showinfo"):
                view.export()
            return pd.read_excel(path, dtype=str).fillna("")

    def test_busca_el_articulo_y_exporta_solo_los_precios_nuevos(self):
        view = self.paste_view([["00123", "1", "1000", "1990"], ["99999", "1", "1000", "2990"]])
        view.review()
        self.assertEqual(len(view.tree.get_children()), 2)
        self.assertEqual(view.rows[0]["Código"], "A022766")
        self.assertEqual(view.rows[0]["Precio1"], "1990")
        self.assertEqual(view.rows[0]["RangoExistente"], "Sí · (2 - 100)")
        self.assertEqual(view.rows[1]["RangoExistente"], "Sin información")
        output = self.export(view)
        self.assertEqual(tuple(output.columns), COLUMNAS_TIVENDO)
        self.assertEqual(output["Código"].tolist(), ["A022766"])
        self.assertEqual(output["Precio1"].tolist(), ["1990"])

    def test_un_cambio_en_la_revision_no_se_pierde_al_filtrar(self):
        view = self.paste_view([["00123", "1", "1000", "1990"], ["99999", "1", "1000", "2990"]])
        view.review()
        view._save_cell("0", "Precio1", "$2.500")
        view.var_filter.set("99999")
        view.fill_review()
        self.assertEqual(view.tree.get_children(), ("1",))
        view.clear_filter()
        self.assertEqual(view.rows[0]["Precio1"], "2500")
        self.assertEqual(self.export(view)["Precio1"].tolist(), ["2500"])

    def test_con_un_filtro_pregunta_si_exporta_todas_o_solo_las_visibles(self):
        rows = [["00123", "1", "1000", "1990"], ["99999", "1", "1000", "2990"], ["88888", "1", "1000", "3990"]]
        for choice, expected in (("todas", ["1990", "2990", "3990"]), ("visibles", ["2990"])):
            with self.subTest(choice=choice):
                view = self.paste_view(rows)
                view.review()
                view.export_only_valid.set(False)
                view.var_filter.set("99999")
                view.fill_review()
                with mock.patch.object(price_changes, "ask_choice", return_value=choice) as ask:
                    self.assertEqual(self.export(view)["Precio1"].tolist(), expected)
                self.assertIn("1 de 3 filas", ask.call_args.args[2])
                self.assertEqual(view.var_filter.get(), "" if choice == "todas" else "99999")

    def test_cancelar_el_aviso_no_guarda_nada_y_conserva_el_filtro(self):
        view = self.paste_view([["00123", "1", "1000", "1990"], ["99999", "1", "1000", "2990"]])
        view.review()
        view.var_filter.set("no existe")
        view.fill_review()
        with mock.patch.object(price_changes, "ask_choice", return_value=None) as ask, \
             mock.patch.object(price_changes.filedialog, "asksaveasfilename") as save:
            view.export()
        save.assert_not_called()
        self.assertEqual([option[2] for option in ask.call_args.args[3]], [True, False])  # No hay visibles que exportar.
        self.assertEqual(view.var_filter.get(), "no existe")

    def test_sin_filas_ocultas_no_pregunta(self):
        view = self.paste_view([["00123", "1", "1000", "1990"]])
        view.review()
        for term in ("", "00123"):  # También cuando el filtro no oculta ninguna.
            view.var_filter.set(term)
            view.fill_review()
            with mock.patch.object(price_changes, "ask_choice") as ask:
                self.assertEqual(self.export(view)["Precio1"].tolist(), ["1990"])
            ask.assert_not_called()

    def test_aplicar_rangos_a_la_seleccion_y_a_todas(self):
        view = self.paste_view([["00123", "1", "2", "100", "3", "4", "90"], ["99999", "1", "2", "100", "3", "4", "90"]])
        view.review()
        view.bulk["RangoFinal1"].set("2.5")
        view.apply_range(1, view.tree.get_children())
        view.bulk["RangoInicial2"].set("5")
        view.bulk["RangoFinal2"].set("9")
        view.apply_range(2, ("0",))
        self.assertEqual([row["RangoFinal1"] for row in view.rows], ["2.5", "2.5"])
        self.assertEqual([(row["RangoInicial2"], row["Precio2"]) for row in view.rows], [("5", "90"), ("3", "90")])

    def test_una_barra_repetida_en_el_listado_muestra_ambos_articulos(self):
        articles = pd.DataFrame({"codigo": ["A1", "A2", "A3"], "barra_interna": ["001", "001", ""],
                                 "nombre": ["UNO", "DOS", "SIN BARRA"]})
        self.assertEqual(articulos_por_barra(articles), {"001": [("A1", "UNO"), ("A2", "DOS")]})
        articles.attrs["columnas"] = ["codigo", "nombre"]
        with self.assertRaisesRegex(ValueError, "barra interno"):
            articulos_por_barra(articles)

    def test_los_rangos_se_leen_y_la_cache_se_renueva_si_el_archivo_cambia(self):
        with tempfile.TemporaryDirectory() as directory, \
             mock.patch.object(config, "CACHE_DIR", Path(directory) / "cache"), mock.patch.dict(cache._memory, clear=True):
            path = Path(directory) / "rangos.xls"
            path.write_text(REPORT, encoding="utf-8")
            expected = {"A022766": {"codigo": "A022766", "rango1": "(1 - 9,999)", "rango2": "(10 - 999)"}}
            self.assertEqual(sources.load("precios", path), expected)
            cache._memory.clear()
            with mock.patch.dict(sources.READERS, {"precios": mock.Mock(side_effect=AssertionError("Debía usar la caché"))}):
                self.assertEqual(sources.load("precios", path), expected)
            path.write_text(REPORT.replace("A022766", "A000001234"), encoding="utf-8")
            self.assertEqual(list(sources.load("precios", path)), ["A000001234"])
            self.assertEqual(load_price_ranges_data(path), sources.load("precios", path))

    def test_distingue_rango_ausente_y_datos_desconocidos(self):
        self.assertEqual(resumen_rango_venta({}), "Sin información")
        self.assertEqual(resumen_rango_venta({"rango2": "(0)"}), "Sin rango adicional")
        self.assertEqual(resumen_rango_venta({"rango2": "(3 - 999)"}), "Sí · (3 - 999)")

    def test_sin_archivo_o_archivo_invalido_no_hay_descargas_y_se_indica(self):
        for path in (None, Path("no_existe_rangos_145.xls")):
            index, label = sources.rangos_guardados_para_revision(path)
            self.assertEqual(index, {})
            self.assertIn("sin archivo", label)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "roto.xls"
            path.write_text("archivo inválido", encoding="utf-8")
            index, label = sources.rangos_guardados_para_revision(path)
            self.assertEqual(index, {})
            self.assertIn("No se pudo leer", label)

    def test_no_existe_ninguna_descarga_de_precios_al_entrar(self):
        self.assertFalse(hasattr(RootApp, "update_prices"))
        source = "".join(path.read_text(encoding="utf-8") for path in Path(buscador.__file__).parent.rglob("*.py"))
        for name in ("auto_download_solo_precios", "precio_actual_catalogo", "price_download_label", "ConvertView"):
            self.assertNotIn(name, source)


if __name__ == "__main__":
    unittest.main()
