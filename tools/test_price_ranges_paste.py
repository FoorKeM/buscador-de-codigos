"""Rangos y precios pegados, con controles reales ocultos, sin navegador ni conexión."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pandas as pd

from buscador.prices import normalizar_cantidad_rango, preparar_fila_precio
from buscador.ui import price_changes
from tools.test_price_changes import ViewTestCase, content


class PriceRangePasteTests(ViewTestCase):
    def test_rangos_unitarios_decimales_y_limites(self):
        for text, expected in (('1', '1'), ('1000', '1000'), ('0,001', '0.001'), ('2.500', '2.5')):
            with self.subTest(text=text):
                self.assertEqual(normalizar_cantidad_rango(text), expected)
        for text in ('', '0', '-1', '1001', '1 - 2', 'NaN', 'mil', '1,2.3'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                normalizar_cantidad_rango(text)

    def test_dos_rangos_habilitan_siete_campos_y_respetan_los_precios(self):
        view = self.paste_view([['00123', '1', '2', '1290', '3', '1000', '990']])
        self.assertTrue(view.second_range.get())
        self.assertTrue(view._shells[4].winfo_manager())
        self.assertTrue(view.check_pasted())
        view.review()
        row = view.rows[0]
        self.assertEqual([row[c] for c in ('RangoInicial1','RangoFinal1','Precio1','RangoInicial2','RangoFinal2','Precio2')],
                         ['1','2','1290','3','1000','990'])

    def test_al_pegar_barras_se_propone_el_rango_por_defecto(self):
        view = self.paste_view([])
        view.clipboard_get = lambda: '00123'
        view.paste_column(0)
        view.clipboard_get = lambda: '1990'
        view.paste_column(3)
        self.assertFalse(view.second_range.get())
        self.assertTrue(view.check_pasted())
        view.review()
        row = view.rows[0]
        self.assertEqual((row['RangoInicial1'],row['RangoFinal1'],row['Precio1']), ('1','1000','1990'))

    def test_activar_segundo_rango_activa_primero_y_precio_sin_borrar_textos(self):
        view = self.paste_view([['00123', '1', '2', '1290', '3', '1000', '990']])
        view.toggle_second_range()
        self.assertFalse(view.second_range.get())
        self.assertFalse(view._shells[4].winfo_manager())
        self.assertEqual(content(view.texts[6]), '990')
        view.second_range.set(True)
        view._show_second_range()
        self.assertEqual(content(view.texts[4]), '3')
        self.assertEqual(content(view.texts[5]), '1000')

    def test_columna_de_rango_vacia_no_desplaza_filas(self):
        view = self.paste_view([['00123','1','2','1290'], ['00456','','1000','1990'], ['00789','3','1000','990']])
        self.assertFalse(view.check_pasted())
        self.assertIn('Fila 2', str(view.lbl_pegado.cget('text')))
        self.assertEqual(self.pasted(view), (['00123','00456','00789'], ['1290','1990','990']))
        self.assertEqual(str(view.texts[1].tag_ranges('error_dato')[0]), '2.0')

    def test_rango_sin_barra_marca_fila(self):
        view = self.paste_view([['','1','2','1290']])
        self.assertFalse(view.check_pasted())
        self.assertIn('falta barra', str(view.lbl_pegado.cget('text')))

    def test_rango_dos_incompleto_o_superpuesto_no_permite_continuar(self):
        for initial2, final2, price2 in (('3','1000',''), ('','','990'), ('2','1000','990'), ('4','3','990'), ('3','','990')):
            view = self.paste_view([['00123','1','2','1290',initial2,final2,price2]])
            with self.subTest(initial2=initial2, final2=final2, price2=price2):
                self.assertFalse(view.check_pasted())
                self.assertEqual(str(view.btn_revisar.cget('state')), 'disabled')

    def test_segundo_rango_opcional_por_producto(self):
        view = self.paste_view([['00123','1','2','1290','3','1000','990'], ['00456','1','1000','2990','','','']])
        self.assertTrue(view.check_pasted())
        view.review()
        self.assertEqual(view.rows[1]['Precio2'], '')
        self.assertEqual(view.rows[1]['RangoInicial2'], '')

    def test_rangos_decimales_no_se_limpian_como_un_precio(self):
        view = self.paste_view([['00123','0,001','0,999','1.290','1','1000','990']])
        view.review()
        row = view.rows[0]
        self.assertEqual(row['RangoInicial1'], '0.001')
        self.assertEqual(row['RangoFinal1'], '0.999')
        self.assertEqual(row['Precio1'], '1290')

    def test_exporta_siete_columnas_con_ambos_rangos(self):
        view = self.paste_view([['00123','1','2','1290','3','1000','990']])
        view.review()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'precios.xlsx'
            with mock.patch.object(price_changes.filedialog, 'asksaveasfilename', return_value=str(path)), mock.patch.object(price_changes.messagebox, 'showinfo'):
                view.export()
            output = pd.read_excel(path, dtype=str).fillna('')
        self.assertEqual(output.columns.tolist(), ['Código','RangoInicial1','RangoFinal1','Precio1','RangoInicial2','RangoFinal2','Precio2'])
        self.assertEqual(output.iloc[0].tolist(), ['A022766','1','2','1290','3','1000','990'])

    def test_desactivar_segundo_rango_excluye_datos_ocultos_del_excel(self):
        view = self.paste_view([['00123','1','2','1290','3','1000','990']])
        view.review()
        view.second_range.set(False)
        view._show_second_range()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'precios.xlsx'
            with mock.patch.object(price_changes.filedialog, 'asksaveasfilename', return_value=str(path)), mock.patch.object(price_changes.messagebox, 'showinfo'):
                view.export()
            output = pd.read_excel(path, dtype=str).fillna('')
        self.assertEqual(output.iloc[0][['RangoInicial2','RangoFinal2','Precio2']].tolist(), ['', '', ''])
        self.assertEqual(content(view.texts[6]), '990')

    def test_edicion_de_tabla_con_rangos_cruzados_impide_exportar(self):
        view = self.paste_view([['00123','1','2','1290','3','1000','990']])
        view.review()
        view._save_cell('0','RangoInicial2','2')
        with mock.patch.object(price_changes.filedialog, 'asksaveasfilename') as save, mock.patch.object(price_changes.messagebox, 'showwarning') as warning:
            view.export()
            save.assert_not_called()
            self.assertIn('después', warning.call_args.args[1])

    def test_revisar_varias_veces_no_pierde_rangos(self):
        view = self.paste_view([['00123','1','2','1290','3','1000','990']])
        view.review()
        first = dict(view.rows[0])
        view.review()
        self.assertEqual(view.rows[0], first)

    def test_limpiar_borra_las_siete_columnas_y_la_practica(self):
        view = self.paste_view([['00123','1','2','1290','3','1000','990']])
        view.practice = True
        view.clear_pasted()
        self.assertFalse(view.practice)
        self.assertTrue(all(content(widget) == '' for widget in view.texts))

    def test_segundo_rango_se_muestra_sin_abrir_opciones_avanzadas(self):
        view = self.paste_view([['00123','1','2','1290','3','1000','990']])
        self.assertFalse(view.var_opciones.get())
        self.assertEqual(view.tree['displaycolumns'][3:9],
                         ('RangoInicial1','RangoFinal1','Precio1','RangoInicial2','RangoFinal2','Precio2'))

    def test_rango_inicial_y_final_incompletos_marcan_su_propio_campo(self):
        for initial, final, column in (('', '1000', 1), ('1', '', 2), ('3', '2', 2)):
            view = self.paste_view([['00123', initial, final, '1290']])
            with self.subTest(initial=initial, final=final):
                self.assertFalse(view.check_pasted())
                self.assertTrue(view.texts[column].tag_ranges('error_dato'))

    def test_un_rango_usa_cuatro_columnas_y_oculta_el_segundo_bloque(self):
        view = self.paste_view([['00123','1','1000','1290']])
        self.assertFalse(view._shells[4].winfo_manager())
        self.assertTrue(view._shells[1].winfo_manager())
        self.assertTrue(view._shells[2].winfo_manager())

    def test_ejemplo_con_las_cantidades_de_tivendo_es_practica(self):
        view = self.paste_view([['00123','1','1','590','2','3','450']])
        for widget in view.texts:
            widget.delete('1.0', 'end')
        view.load_example()
        self.assertTrue(view.practice)
        self.assertEqual([content(widget) for widget in view.texts], ['00123','1','1','590','2','3','450'])
        with mock.patch.object(price_changes.filedialog, 'asksaveasfilename') as save, mock.patch.object(price_changes.messagebox, 'showinfo'):
            view.export()
            save.assert_not_called()

    def test_pega_diez_barras_y_despues_diez_precios_sin_agregar_uno_por_uno(self):
        view = self.paste_view([])
        codes = [f'00000{i:02}' for i in range(10)]
        prices = [str(990 + i * 100) for i in range(10)]
        view.products = {code: [(f'A{i:06}', f'PRODUCTO {i}')] for i, code in enumerate(codes)}
        view.clipboard_get = lambda: '\r\n'.join(codes) + '\r\n'
        self.assertEqual(view.paste_column(0), 'break')
        self.assertEqual(content(view.texts[3]).strip(), '')
        view.clipboard_get = lambda: '\r\n'.join(prices) + '\r\n'
        view.paste_column(3)
        self.assertEqual(self.pasted(view), (codes, prices))
        self.assertTrue(view.check_pasted())
        view.review()
        self.assertEqual(len(view.tree.get_children()), 10)
        self.assertEqual([row['Precio1'] for row in view.rows], prices)
        self.assertEqual([row['CodigoBarraInterno'] for row in view.rows], codes)

    def test_precio_vacio_intermedio_no_se_corre_a_otro_producto(self):
        view = self.paste_view([])
        view.clipboard_get = lambda: '00123\n00456\n00789'
        view.paste_column(0)
        view.clipboard_get = lambda: '1290\n\n2990'
        view.paste_column(3)
        self.assertEqual(self.pasted(view), (['00123','00456','00789'], ['1290','','2990']))
        self.assertFalse(view.check_pasted())
        self.assertIn('Fila 2', str(view.lbl_pegado.cget('text')))

    def test_reemplazar_una_columna_no_toca_las_otras(self):
        view = self.paste_view([['00123','1','1000','1290'], ['00456','1','1000','1990']])
        view.texts[3].tag_add('sel', '1.0', 'end-1c')
        view.clipboard_get = lambda: '1490'
        view.paste_column(3)
        self.assertEqual(content(view.texts[0]), '00123\n00456')
        self.assertEqual(content(view.texts[1]), '1\n1')
        self.assertEqual(content(view.texts[2]), '1000\n1000')
        self.assertEqual(self.pasted(view), (['00123', '00456'], ['1490', '']))

    def test_enter_y_segundo_pegado_conservan_barras_precios_y_rangos_previos(self):
        view = self.paste_view([])
        for index, widget, first, second in (
            (0, view.texts[0], '00123\n00456', '00789\n00011'),
            (3, view.texts[3], '1290\n1990', '2990\n990'),
        ):
            view.clipboard_get = lambda: first
            view.paste_column(index)
            self.assertEqual(widget.index('insert'), widget.index('2.end'))
            view._next_line(SimpleNamespace(widget=widget))
            view.clipboard_get = lambda: second
            view.paste_column(index)
        self.assertEqual(self.pasted(view),
                         (['00123', '00456', '00789', '00011'], ['1290', '1990', '2990', '990']))
        self.assertEqual(content(view.texts[1]), '1\n1\n1\n1')
        self.assertEqual(content(view.texts[2]), '1000\n1000\n1000\n1000')
        self.assertTrue(view.check_pasted())

    def test_pegar_en_fila_intermedia_del_segundo_rango_no_desplaza_las_demas(self):
        view = self.paste_view([
            ['00123', '1', '2', '1290', '3', '1000', '990'],
            ['00456', '1', '2', '1990', '3', '1000', ''],
            ['00789', '1', '2', '2990', '3', '1000', '2490'],
        ])
        view.texts[6].mark_set('insert', '1.end')
        view._next_line(SimpleNamespace(widget=view.texts[6]))
        view.clipboard_get = lambda: '1490'
        view.paste_column(6)
        self.assertEqual(content(view.texts[6]), '990\n1490\n2490')
        self.assertTrue(view.check_pasted())

    def test_habilitar_rangos_rellena_las_diez_filas_y_pueden_pegarse_por_separado(self):
        view = self.paste_view([[f'00{i}', '', '', '1290'] for i in range(10)])
        view.toggle_second_range()
        view.toggle_second_range()
        self.assertEqual(content(view.texts[1]).splitlines(), ['1'] * 10)
        self.assertEqual(content(view.texts[2]).splitlines(), ['1000'] * 10)
        view.clipboard_get = lambda: '\n'.join(['1'] * 10)
        view.paste_column(2)
        view.toggle_second_range()
        for index, value in ((4,'2'), (5,'1000'), (6,'990')):
            view.clipboard_get = lambda v=value: '\n'.join([v] * 10)
            view.paste_column(index)
        self.assertTrue(view.second_range.get())
        self.assertTrue(view.check_pasted())
        self.assertEqual(content(view.texts[3]).splitlines(), ['1290'] * 10)
        records = [preparar_fila_precio(values, True)[0] for _, values in view.pasted_rows()]
        self.assertTrue(all(row['RangoFinal1'] == '1' and row['Precio2'] == '990' for row in records))

    def test_encabezados_individuales_y_ceros_iniciales(self):
        view = self.paste_view([])
        view.clipboard_get = lambda: 'Barras internas\r\n00123\r\n00456\r\n'
        view.paste_column(0)
        view.clipboard_get = lambda: 'Precio1\r\n1290\r\n1990\r\n'
        view.paste_column(3)
        self.assertEqual(self.pasted(view), (['00123','00456'], ['1290','1990']))

    def test_varias_columnas_no_se_reparten_en_ningun_cuadro(self):
        view = self.paste_view([['00123','1','2','1290','3','1000','990']])
        original = [content(widget) for widget in view.texts]
        view.clipboard_get = lambda: '00123\t1990'
        for index in range(7):
            with self.subTest(index=index), mock.patch.object(price_changes.messagebox, 'showwarning') as warning:
                self.assertEqual(view.paste_column(index), 'break')
                warning.assert_called_once()
                self.assertEqual([content(widget) for widget in view.texts], original)

    def test_el_rango_maximo_es_1000_tambien_en_pegado_individual(self):
        view = self.paste_view([['00123','1','1000','1290']])
        view.clipboard_get = lambda: '1001'
        view.paste_column(2)
        self.assertFalse(view.check_pasted())
        self.assertIn('1000', str(view.lbl_pegado.cget('text')))

    def test_activar_rango_no_reemplaza_cantidades_ya_pegadas(self):
        view = self.paste_view([['00123','1','2','1290']])
        view.toggle_second_range()
        self.assertEqual(content(view.texts[2]), '2')

    def test_primer_rango_siempre_habilitado_y_solo_segundo_opcional(self):
        view = self.paste_view([])
        self.assertEqual(list(view._active_columns()), [0,1,2,3])
        view._show_second_range()
        self.assertTrue(view._shells[1].winfo_manager())
        self.assertTrue(view._shells[2].winfo_manager())
        view.toggle_second_range()
        self.assertEqual(list(view._active_columns()), list(range(7)))
        view.toggle_second_range()
        self.assertEqual(list(view._active_columns()), [0,1,2,3])

    def test_columnas_no_se_ensanchan_al_activar_segundo_rango(self):
        view = self.paste_view([])
        area = view._shells[0].master
        for second in (True, False):
            view.second_range.set(second)
            view._show_second_range()
            for index in range(7):
                self.assertEqual(int(area.columnconfigure(index)['weight']), 0)


if __name__ == '__main__':
    unittest.main()
