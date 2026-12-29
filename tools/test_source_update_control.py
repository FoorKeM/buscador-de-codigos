"""Reintentos y cancelación de las descargas con sesiones simuladas."""
import asyncio
import os
import tempfile
import threading
import time
import unittest
from contextlib import ExitStack, asynccontextmanager
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest import mock

from buscador import config, defontana, sources, storage
from buscador.ui import widgets
from buscador.ui.app import RootApp
from buscador.ui.home import StartView


class SourceDownloadControlTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.directory = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.stored = self.directory / "downloads"
        self.stored.mkdir()
        self.browser = SimpleNamespace(close=mock.AsyncMock())
        self.cancel = threading.Event()
        self.messages = []
        self.finished = mock.Mock()
        self.started = mock.Mock()
        self.module = ModuleType("playwright.async_api")

        @asynccontextmanager
        async def playwright():
            yield object()

        self.module.async_playwright = playwright
        self.stack.enter_context(mock.patch.dict("sys.modules", {
            "playwright": ModuleType("playwright"), "playwright.async_api": self.module,
        }))
        self.stack.enter_context(mock.patch.object(config, "APP_DATA_DIR", self.directory))
        self.stack.enter_context(mock.patch.object(config, "AUTO_DOWNLOAD_DIR", self.stored))
        self.stack.enter_context(mock.patch.object(defontana, "_auto_log"))
        self.stack.enter_context(mock.patch.object(defontana, "_auto_pause", mock.AsyncMock()))
        self.stack.enter_context(mock.patch.object(defontana, "_auto_new_page",
            mock.AsyncMock(return_value=(self.browser, object(), object()))))
        self.stack.enter_context(mock.patch.object(defontana, "_auto_login_defontana", mock.AsyncMock()))
        self.stack.enter_context(mock.patch.object(defontana, "_auto_ensure_mercado_house", mock.AsyncMock()))
        self.stack.enter_context(mock.patch.object(defontana, "_auto_open_pos", mock.AsyncMock()))
        self.stack.enter_context(mock.patch.object(defontana, "_auto_wait_erp_home", mock.AsyncMock()))
        self.stack.enter_context(mock.patch.object(defontana, "_auto_open_erp", mock.AsyncMock()))
        self.stack.enter_context(mock.patch.dict(sources.READERS, {
            "articulos": lambda path: "catalogo", "packs": lambda path: "packs", "precios": lambda path: "precios"}))
        self.download = self.stack.enter_context(mock.patch.object(
            defontana, "_auto_download_from_pos", mock.AsyncMock(side_effect=self.write_export)))

    async def write_export(self, _page, _section, name, folder, **_):
        path = folder / name
        path.write_bytes(b"exportacion comprobada")
        return path

    def run_download(self, keys):
        async def run():
            return await asyncio.wait_for(defontana.auto_download_sources(
                "usuario", "clave", keys, self.messages.append,
                on_start=self.started, on_result=self.finished, cancel_event=self.cancel), timeout=3)
        return asyncio.run(run())

    def test_reintenta_y_solo_aplica_el_resultado_exitoso(self):
        attempts = 0

        async def flaky(*args, **kwargs):
            nonlocal attempts
            attempts += 1
            if attempts < 3:
                raise TimeoutError("Carga temporal")
            return await self.write_export(*args, **kwargs)

        self.download.side_effect = flaky
        loaded, errors = self.run_download(("articulos",))
        self.assertEqual(attempts, 3)
        self.assertEqual(errors, {})
        self.assertEqual(loaded["articulos"][1], "catalogo")
        self.started.assert_called_once_with("articulos")
        self.finished.assert_called_once_with("articulos", loaded["articulos"], None)
        retry_messages = [message for message in self.messages if "Falló. Reintentando" in message]
        self.assertEqual(len(retry_messages), 2)
        self.assertIn("2 de 3", retry_messages[0])
        self.assertIn("3 de 3", retry_messages[1])
        self.assertEqual(len(list(self.stored.iterdir())), 1)
        self.browser.close.assert_awaited_once()

    def test_se_detiene_en_tres_intentos_y_continua_con_el_siguiente(self):
        previous = self.stored / "articulos-anteriores.xlsx"
        previous.write_bytes(b"datos anteriores")

        async def fail_articles(page, section, name, folder, **kwargs):
            if section == "Listado de artículos":
                raise TimeoutError("Fallo persistente")
            return await self.write_export(page, section, name, folder, **kwargs)

        self.download.side_effect = fail_articles
        loaded, errors = self.run_download(("articulos", "packs"))
        self.assertEqual(self.download.await_count, 4)
        self.assertEqual(set(errors), {"articulos"})
        self.assertEqual(set(loaded), {"packs"})
        self.assertEqual(self.finished.call_count, 2)
        self.assertEqual(previous.read_bytes(), b"datos anteriores")
        self.assertEqual(list(self.directory.iterdir()), [self.stored])

    def test_cancelar_interrumpe_una_descarga_y_conserva_lo_ya_terminado(self):
        async def cancel_packs(*args, **kwargs):
            if args[1] == "Packs":
                self.cancel.set()
                await asyncio.Event().wait()
            return await self.write_export(*args, **kwargs)

        self.download.side_effect = cancel_packs
        async def wait_prices(*_args, **_kwargs):
            await asyncio.Event().wait()

        with mock.patch.object(defontana, "_auto_download_price_ranges", side_effect=wait_prices):
            loaded, errors = self.run_download(("articulos", "packs", "precios"))
        self.assertEqual(set(loaded), {"articulos"})
        self.assertEqual(errors, {})
        self.assertEqual(self.download.await_count, 2)
        self.finished.assert_called_once_with("articulos", loaded["articulos"], None)
        self.browser.close.assert_awaited_once()
        self.assertEqual(list(self.directory.iterdir()), [self.stored])

    def test_punto_de_ventas_y_erp_avanzan_a_la_vez_y_en_orden(self):
        events, prices_started, packs_done = [], asyncio.Event(), asyncio.Event()

        async def pos(page, section, name, folder, **kwargs):
            events.append(section)
            if section == "Listado de artículos":
                await prices_started.wait()  # Solo termina si precios ya está avanzando.
            kwargs["progress_cb"](f"{section} · Bajando…")
            path = await self.write_export(page, section, name, folder)
            if section == "Packs":
                packs_done.set()
            return path

        async def prices(_page, folder, **kwargs):
            events.append("Precios")
            kwargs["progress_cb"]("Precios · Bajando…")
            prices_started.set()
            await packs_done.wait()
            return await self.write_export(None, None, "precios.xlsx", folder)

        self.download.side_effect = pos
        with mock.patch.object(defontana, "_auto_download_price_ranges", side_effect=prices), \
             mock.patch.object(defontana, "_auto_download_provider_categories", mock.AsyncMock(return_value={7: "Uno"})):
            loaded, errors = self.run_download(("articulos", "packs", "precios", "proveedores"))
        self.assertEqual(errors, {})
        self.assertEqual(set(loaded), {"articulos", "packs", "precios", "proveedores"})
        self.assertEqual(events, ["Listado de artículos", "Precios", "Packs"])
        self.assertTrue(any("Packs ·" in text and "Precios ·" in text and "\n" in text for text in self.messages))
        self.browser.close.assert_awaited_once()

    def test_un_modulo_caido_no_detiene_al_otro(self):
        with mock.patch.object(defontana, "_auto_open_erp", mock.AsyncMock(side_effect=TimeoutError("ERP caído"))):
            loaded, errors = self.run_download(("articulos", "packs", "precios", "proveedores"))
        self.assertEqual(set(loaded), {"articulos", "packs"})
        self.assertEqual(set(errors), {"precios", "proveedores"})
        self.assertEqual(self.finished.call_count, 4)

    def test_cancelar_durante_la_validacion_impide_guardar_el_archivo(self):
        def cancel_parsing(_path):
            self.cancel.set()
            return "catalogo"

        with mock.patch.dict(sources.READERS, {"articulos": cancel_parsing}):
            loaded, errors = self.run_download(("articulos",))
        self.assertEqual((loaded, errors), ({}, {}))
        self.finished.assert_not_called()
        self.assertEqual(list(self.stored.iterdir()), [])

    def test_cancelar_entre_intentos_impide_otro_reintento(self):
        self.download.side_effect = TimeoutError("Carga temporal")

        async def cancel_wait(_seconds):
            self.cancel.set()
            await asyncio.sleep(0)

        with mock.patch.object(defontana, "_auto_pause", side_effect=cancel_wait):
            loaded, errors = self.run_download(("articulos",))
        self.assertEqual((loaded, errors), ({}, {}))
        self.download.assert_awaited_once()

    def test_cancelar_durante_el_login_cierra_la_sesion(self):
        async def wait_login(*_):
            self.cancel.set()
            await asyncio.Event().wait()

        with mock.patch.object(defontana, "_auto_login_defontana", side_effect=wait_login):
            loaded, errors = self.run_download(("articulos",))
        self.assertEqual((loaded, errors), ({}, {}))
        self.download.assert_not_awaited()
        self.browser.close.assert_awaited_once()

    def test_reintenta_el_login_si_el_portal_falla_temporalmente(self):
        with mock.patch.object(defontana, "_auto_login_defontana",
                mock.AsyncMock(side_effect=[TimeoutError("Portal lento"), None])) as login:
            loaded, errors = self.run_download(("articulos",))
        self.assertEqual(login.await_count, 2)
        self.assertEqual(set(loaded), {"articulos"})
        self.assertEqual(errors, {})
        self.assertTrue(any("Falló al iniciar sesión" in text for text in self.messages))

    def test_credenciales_incorrectas_se_informan_sin_repetir_el_login(self):
        with mock.patch.object(defontana, "_auto_login_defontana",
                mock.AsyncMock(side_effect=defontana.TivendoLoginError("Credenciales incorrectas"))) as login:
            with self.assertRaises(defontana.TivendoLoginError):
                self.run_download(("articulos",))
        login.assert_awaited_once()
        self.download.assert_not_awaited()
        self.browser.close.assert_awaited_once()

    def test_respuesta_de_acceso_desconocida_no_reintenta_el_login(self):
        with mock.patch.object(defontana, "_auto_login_defontana", mock.AsyncMock(
                side_effect=defontana.DefontanaLoginUnconfirmed("Esperando confirmación"))) as login:
            with self.assertRaises(defontana.DefontanaLoginUnconfirmed):
                self.run_download(("articulos",))
        login.assert_awaited_once()
        self.download.assert_not_awaited()
        self.browser.close.assert_awaited_once()

    def test_error_de_acceso_al_cambiar_empresa_no_se_reintenta_por_incluir_proveedores(self):
        with mock.patch.object(defontana, "_auto_ensure_mercado_house", mock.AsyncMock(
                side_effect=defontana.DefontanaLoginUnconfirmed("Acceso sin confirmar"))) as company:
            with self.assertRaises(defontana.DefontanaLoginUnconfirmed):
                self.run_download(("articulos", "proveedores"))
        company.assert_awaited_once()
        self.download.assert_not_awaited()
        self.browser.close.assert_awaited_once()


class OldDownloadsTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        self.folder = self.data / "auto_downloads"
        self.folder.mkdir()
        for name, value in (("APP_DATA_DIR", self.data), ("AUTO_DOWNLOAD_DIR", self.folder),
                            ("AUTO_LAST_LOAD_PATH", self.data / "ultima.json")):
            patch = mock.patch.object(config, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def create(self, *names, folder=None):
        paths = [(folder or self.folder) / name for name in names]
        for path in paths:
            path.write_bytes(b"datos")
        return paths

    def names(self):
        return {path.name for path in self.folder.iterdir()}

    def apply(self, key, path):
        root = object.__new__(RootApp)
        root.source_paths = {}
        with mock.patch("buscador.cache.store"):
            root._apply_source(key, (path, "leído"))
        self.assertEqual(root.source_paths[key], path)

    def test_deja_el_archivo_en_uso_y_un_solo_respaldo_de_cada_fuente(self):
        self.create("Listado_De_Articulos_09_11_2026.xlsx", "Maestro_de_packs_09_11_2026.xlsx",
                    "Lista precios 20250314131958705533 09112026 1241.xls", "listado_articulos_20261109_104607_843589.xlsx")
        kept = set()
        for key, suffix in (("articulos", "xlsx"), ("packs", "xlsx"), ("precios", "xls")):
            paths = self.create(*(f"{key}_202611{day:02}_100000_000000.{suffix}" for day in range(10, 16)))
            self.apply(key, paths[-1])
            kept |= {path.name for path in paths[-2:]}
        self.assertEqual(self.names(), kept)

    def test_no_toca_archivos_con_otro_nombre_ni_de_otras_carpetas(self):
        others = ("articulos.xlsx", "articulos_20261101_100000_000000 - copia.xlsx", "articulos_noviembre.xlsx",
                  "mis articulos_20261101_100000_000000.xlsx", "articulos_20261101_100000_000000.xlsx.bak")
        self.create(*others)
        (self.folder / "articulos_20261101_100000_000009.xlsx").mkdir()
        outside = self.create(*(f"articulos_202611{day:02}_100000_000000.xlsx" for day in range(10, 14)), folder=self.data)
        storage.remove_old_downloads()
        self.assertEqual(self.names(), {*others, "articulos_20261101_100000_000009.xlsx"})
        self.assertTrue(all(path.is_file() for path in outside))

    def test_nunca_borra_el_archivo_en_uso_aunque_sea_antiguo(self):
        paths = self.create(*(f"packs_202611{day:02}_100000_000000.xlsx" for day in range(10, 16)))
        self.apply("packs", paths[0])
        self.assertEqual(self.names(), {paths[0].name, paths[-1].name})

    def test_reconoce_el_archivo_en_uso_aunque_la_ruta_este_escrita_distinta(self):
        paths = self.create(*(f"packs_202611{day:02}_100000_000000.xlsx" for day in range(10, 16)))
        other = str(self.folder / ".." / "AUTO_DOWNLOADS" / paths[0].name.upper())
        storage.write_json(config.AUTO_LAST_LOAD_PATH, {"packs": other})
        storage.remove_old_downloads()
        self.assertEqual(self.names(), {paths[0].name, paths[-1].name})

    def test_un_archivo_abierto_no_interrumpe_y_se_borra_la_proxima_vez(self):
        paths = self.create(*(f"precios_202611{day:02}_100000_000000.xls" for day in range(10, 16)))
        with paths[1].open("rb"):  # Windows no deja borrar un archivo abierto.
            self.apply("precios", paths[-1])
            self.assertEqual(self.names(), {path.name for path in (paths[1], *paths[-2:])})
        storage.remove_old_downloads()
        self.assertEqual(self.names(), {path.name for path in paths[-2:]})

    def test_quita_restos_de_descargas_interrumpidas_pero_no_la_que_esta_en_curso(self):
        for name, days in (("descarga-vieja", 2), ("descarga-actual", 0), ("auto_downloads_tmp", 30), ("otra", 30)):
            folder = self.data / name
            folder.mkdir()
            self.create("parcial", folder=folder)
            moment = time.time() - days * 24 * 3600
            os.utime(folder, (moment, moment))
        storage.remove_old_downloads()
        self.assertEqual({path.name for path in self.data.iterdir()}, {"auto_downloads", "descarga-actual", "otra"})

    def test_sin_carpetas_ni_registro_no_falla(self):
        self.folder.rmdir()
        storage.remove_old_downloads()
        self.assertEqual(list(self.data.iterdir()), [])


class SourceCancellationUiTests(unittest.TestCase):
    def test_cancelar_desde_inicio_restaura_controles_y_marca_pendientes(self):
        root = object.__new__(RootApp)
        root._auto_load_busy = False
        root.start_view = mock.Mock()
        root.after = lambda _delay, callback: callback()
        root._apply_source = mock.Mock()
        root._refresh_start_sources = mock.Mock()
        article = (Path("articulos.xlsx"), "catalogo")

        def load(report, started, finished):
            started("articulos")
            finished("articulos", article, None)
            started("packs")
            root.start_view.begin_source_update.call_args.kwargs["on_cancel"]()
            self.assertTrue(root._source_cancel_event.is_set())
            report("Este mensaje tardío no debe ocultar la cancelación")
            return {"articulos": article}, {}

        with mock.patch.object(widgets.threading, "Thread",
                side_effect=lambda target, **_: SimpleNamespace(start=target)):
            root.run_source_job(("articulos", "packs", "precios"), load, batch=True, cancellable=True)
        root.start_view.show_source_cancelling.assert_called_once()
        root.start_view.report_source_update.assert_not_called()
        root._apply_source.assert_called_once_with("articulos", article)
        root.start_view.set_source_status.assert_any_call("packs", "Cancelado")
        root.start_view.set_source_status.assert_any_call("precios", "Cancelado")
        self.assertEqual(root.start_view.finish_source_update.call_args.args[0], "Actualización cancelada")
        self.assertFalse(root._auto_load_busy)
        self.assertIsNone(root._source_cancel_event)

    def test_el_boton_individual_o_general_vuelve_a_su_accion_original(self):
        for batch in (False, True):
            with self.subTest(batch=batch):
                view = object.__new__(StartView)
                view.btn_cargar_auto = mock.Mock()
                view.btn_buscar = mock.Mock()
                view.source_update_buttons = {"articulos": mock.Mock()}
                view.update_controls = [view.btn_cargar_auto, view.btn_buscar,
                                        view.source_update_buttons["articulos"]]
                for button in view.update_controls:
                    button.instate.return_value = False
                    button.cget.side_effect = {"text": "Actualizar", "command": "accion_original"}.__getitem__
                view.update_panel = mock.Mock()
                view.update_title = mock.Mock()
                view.update_status = mock.Mock()
                view.update_failures = mock.Mock()
                view.source_failure_details = {}
                view.update_bar = mock.Mock()
                view.article_loaded = True
                view.set_source_status = mock.Mock()
                view.refresh_source_selection_controls = mock.Mock()
                cancel = mock.Mock()
                view.begin_source_update("Actualizar", ("articulos",), batch=batch, on_cancel=cancel)
                button = view.btn_cargar_auto if batch else view.source_update_buttons["articulos"]
                button.config.assert_called_once_with(
                    text="Cancelar actualización", command=cancel, state="normal")
                view.show_source_cancelling()
                button.config.assert_called_with(text="Cancelando…", state="disabled")
                view.finish_source_update("Actualización cancelada", "Se detuvo")
                button.config.assert_called_with(text="Actualizar", command="accion_original")
                button.state.assert_called_with(("!disabled",))
                self.assertFalse(view.update_in_progress)


if __name__ == "__main__":
    unittest.main()
