"""Lectura del listado, motor de búsqueda y pantalla del buscador, con datos de prueba."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pandas as pd

from buscador import cache, config, sources, storage
from buscador.articles import leer_catalogo_articulos, siguiente_codigo_libre
from buscador.search import NOT_FOUND, Catalog, Options, parse_codes, trailing_codes
from buscador.ui import search_view
from buscador.ui.app import RootApp

ARTICLES = [
    ("A000001", "GALLETAS LIMON - 10/200", "7801", "MH10", "(Id. 7)"),
    ("A000002", "GALLETAS AGUA - 66375", "7802", "066375", "Id. 7"),
    ("A000003", "CAFÉ MOLIDO - CAF1", "7803", "MHCAF1", "(Id. 9)"),
    ("A000004", "SAHNE-NUSS 90 GR - 7582 0/ 791 0", "7804", "", ""),
    ("A000005", "BOLSA PACK - 10", "7805", "", "(Id. 9)"),
]
PACKS = {"A000003": [{"pack_codigo": "P-1", "pack_nombre": "PACK CAFÉ X12", "pack_barra": "999000",
                      "articulo_codigo": "A000003", "cantidad": "12"}]}


def articles(rows=ARTICLES):
    return pd.DataFrame(rows, columns=["codigo", "nombre", "barra_interna", "barra_externa", "categoria"])


def write_listing(path, rows=ARTICLES):
    """Listado como lo exporta Tivendo: cuatro filas de título y el encabezado en la quinta."""
    header = ["Código", "Nombre", "Unidad", "Precio", "Código barra interno", "Código barra externo", "Id Categoría", "Activo"]
    data = [["LISTADO"] + [""] * 7, [""] * 8, [""] * 8, [""] * 8, header]
    data += [[code, name, "UN", "990", internal, external, category, "Si"] for code, name, internal, external, category in rows]
    pd.DataFrame(data).to_excel(path, header=False, index=False)


class SearchEngineTests(unittest.TestCase):
    def setUp(self):
        self.catalog = Catalog(articles(), PACKS)

    def found(self, code, supplier="", **options):
        return [row.identificador for row in self.catalog.search([code], Options(**options), supplier).rows]

    def test_coincidencia_exacta_por_codigo_y_por_parte(self):
        self.assertEqual(self.found("10/200"), ["A000001"])
        self.assertEqual(self.found("10"), ["A000005", "A000001"])
        self.assertEqual(self.found(" caf1 "), ["A000003"])

    def test_parecidos_ordena_por_relevancia_y_acepta_ceros_iniciales(self):
        self.assertEqual(self.found("066375", exact=False), ["A000002"])
        self.assertEqual(self.found("cafe", exact=False), ["A000003"])
        self.assertEqual(self.found("GALLETAS", exact=False), ["A000001", "A000002"])
        self.assertEqual(self.found("(", exact=False), [""])

    def test_barra_y_codigo_tivendo_segun_las_casillas(self):
        self.assertEqual(self.found("7801"), [""])
        self.assertEqual(self.found("7801", barcodes=True), ["A000001"])
        self.assertEqual(self.found("a000002", tivendo=True), ["A000002"])
        self.assertEqual(self.found("a000002"), ["A000002"])

    def test_codigo_al_final_del_nombre_y_marcas_con_guion(self):
        self.assertEqual(trailing_codes("SAHNE-NUSS 90 GR - 7582 0/ 791 0"), ["75820", "7910"])
        self.assertEqual(trailing_codes("CINTA CJ-AO-VDR"), [])
        self.assertEqual(self.found("75820"), ["A000004"])

    def test_pack_por_codigo_o_barra_trae_su_articulo_solo_si_esta_activado(self):
        for code in ("P-1", "p1", "999000"):
            self.assertEqual(self.found(code), ["A000003"])
        self.assertTrue(self.catalog.search(["P-1"]).from_pack)
        self.assertEqual(self.found("P-1", packs=False), [""])

    def test_el_filtro_de_proveedor_afecta_a_todas_las_busquedas(self):
        self.assertEqual(self.found("10", supplier="9"), ["A000005"])
        self.assertEqual(self.found("P-1", supplier="7"), [""])
        self.assertEqual([row.identificador for row in self.catalog.first("7")], ["A000001", "A000002"])

    def test_conserva_el_orden_escrito_y_marca_los_no_encontrados(self):
        result = self.catalog.search(parse_codes("CAF1\nnada\n\nCAF1\n66375"))
        self.assertEqual([(row.buscado, row.nombre) for row in result.rows],
                         [("CAF1", "CAFÉ MOLIDO - CAF1"), ("nada", NOT_FOUND), ("66375", "GALLETAS AGUA - 66375")])
        self.assertEqual(result.missing, 1)

    def test_un_codigo_muy_repetido_no_oculta_los_demas(self):
        rows = [(f"B{index:06d}", f"PRODUCTO {index} - SIN ITEM", "", "", "") for index in range(900)]
        catalog = Catalog(articles(rows + ARTICLES))
        result = catalog.search(["SIN ITEM", "CAF1", "nada", "66375"])
        self.assertEqual(len(result.rows), 500)
        self.assertEqual([row.buscado for row in result.rows[-3:]], ["CAF1", "nada", "66375"])
        self.assertEqual((result.missing, result.hidden), (1, 403))
        many = catalog.search([f"x{index}" for index in range(600)] + ["CAF1"])
        self.assertEqual(many.rows[-1].identificador, "A000003")

    def test_sugerencias(self):
        self.assertEqual(self.catalog.suggestions("66374"), ["66375"])
        self.assertEqual(self.catalog.suggestions("6"), [])

    def test_siguiente_codigo_libre(self):
        self.assertEqual(siguiente_codigo_libre("A000001", {"A000002", "A000003"}), "A000004")
        self.assertEqual(siguiente_codigo_libre("A999999", set()), "")


class ListingTests(unittest.TestCase):
    def test_no_pierde_los_primeros_articulos_despues_del_encabezado(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "listado.xlsx"
            write_listing(path)
            data = leer_catalogo_articulos(path)
        self.assertEqual(data["codigo"].tolist(), [row[0] for row in ARTICLES])
        self.assertEqual(data["barra_externa"].tolist()[1], "066375")

    def test_lee_una_base_ya_convertida(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "base.xlsx"
            pd.DataFrame({"identificador": ["A1"], "codigo": ["XX-9"], "nombre": ["ALGO"], "empresa_id": ["7"]}).to_excel(
                path, sheet_name="BASE DE DATOS", index=False)
            catalog = Catalog(leer_catalogo_articulos(path))
        self.assertEqual((catalog.rows[0].codigo, catalog.rows[0].empresa_id), ("XX-9", "7"))

    def test_una_cache_danada_solo_obliga_a_leer_de_nuevo(self):
        with tempfile.TemporaryDirectory() as directory, mock.patch.object(config, "CACHE_DIR", Path(directory)), \
             mock.patch.dict(cache._memory, clear=True):
            path = Path(directory) / "listado.xlsx"
            write_listing(path)
            (Path(directory) / "fuente_articulos.pkl").write_bytes(b"roto")
            self.assertEqual(len(sources.load("articulos", path)), 5)
            cache._memory.clear()
            with mock.patch.dict(sources.READERS, {"articulos": mock.Mock(side_effect=AssertionError)}):
                data = sources.load("articulos", path)
            self.assertIn("barra_interna", data.attrs["columnas"])


class SearchViewTests(unittest.TestCase):
    """Recorre el buscador completo con la ventana oculta."""
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        folder = Path(self.directory.name)
        for name, value in (("AUTO_LAST_LOAD_PATH", folder / "ultima.json"), ("PREF_PATH", folder / "prefs.json"),
                            ("EMP_PATH", folder / "empresas.json"), ("CACHE_DIR", folder / "cache")):
            patch = mock.patch.object(config, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.listing = folder / "listado.xlsx"
        write_listing(self.listing)
        storage.save_resource_load("articulos", self.listing)
        storage.save_empresas({7: "PROVEEDOR SIETE", 9: "NUEVE"})
        self.root = RootApp()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)

    def open(self):
        self.root.open_search()
        self.root.after(8000, self.root.quit)

        def wait():
            views = [child for child in self.root.winfo_children() if isinstance(child, search_view.SearchView)]
            self.root.quit() if views else self.root.after(10, wait)

        wait()
        self.root.mainloop()
        return next(child for child in self.root.winfo_children() if isinstance(child, search_view.SearchView))

    def test_buscar_copiar_quitar_y_exportar(self):
        view = self.open()
        view.catalog.set_packs(PACKS)
        view.txt_query.insert("1.0", "CAF1\n10\nnada")
        view.on_search()
        items = view.tree.get_children()
        self.assertEqual([view.tree.set(item, "nombre") for item in items],
                         ["CAFÉ MOLIDO - CAF1", "BOLSA PACK - 10", "GALLETAS LIMON - 10/200", NOT_FOUND])
        self.assertEqual(view.tree.set(items[0], "empresa"), "NUEVE (Id. 9)")
        self.assertIn("No encontrados: 1", view.var_status.get())
        copied = []
        view._copy = lambda lines, _message: copied.append(list(lines))
        view.copy_barcodes_internos()
        view.copy_nombre_interno()
        view.copy_not_found_inputs()
        self.assertEqual(copied, [["7803", "7805", "7801", ""], ["CAFÉ MOLIDO - CAF1\t7803", "BOLSA PACK - 10\t7805",
                                  "GALLETAS LIMON - 10/200\t7801", "\t"], ["nada"]])
        view.tree.focus(items[0])
        view._on_tree_open(None)
        child, = view.tree.get_children(items[0])
        view._checked_packs.add(child)
        view.copy_checked_pack_barcodes()
        self.assertEqual(copied[-1], ["999000"])
        view.tree.selection_set(items[1:3])
        view.remove_selected_rows()
        self.assertEqual([row.identificador for row in view.results], ["A000003", ""])
        path = Path(self.directory.name) / "resultado.csv"
        with mock.patch.object(search_view.filedialog, "asksaveasfilename", return_value=str(path)):
            view.export_csv()
        self.assertEqual(path.read_text(encoding="utf-8").splitlines(), [
            "identificador,codigo,nombre,barcode_interno,barcode_externo,empresa_id,buscado",
            "A000003,CAF1,CAFÉ MOLIDO - CAF1,7803,MHCAF1,9,CAF1", ",nada,No encontrado,,,,nada"])

    def test_los_atajos_y_el_tema_no_quedan_activos_al_salir(self):
        before = self.root.bind("<Return>"), search_view.ttk.Style(self.root).theme_use()
        view = self.open()
        self.assertTrue(self.root.bind("<Return>"))
        view.go_home()
        self.assertEqual((self.root.bind("<Return>").strip(), search_view.ttk.Style(self.root).theme_use()), before)
        self.assertIsNotNone(self.root.start_view)

    def test_un_archivo_danado_avisa_y_no_cambia_de_pantalla(self):
        self.listing.write_bytes(b"no es un excel")
        with mock.patch("buscador.ui.app.messagebox.showerror", side_effect=lambda *_: self.root.quit()) as error:
            self.root.open_search()
            self.root.after(5000, self.root.quit)
            self.root.mainloop()
        error.assert_called_once()
        self.assertTrue(self.root.start_view.winfo_exists())


if __name__ == "__main__":
    unittest.main()
