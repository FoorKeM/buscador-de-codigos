"""Ventana principal: cambia de pantalla y coordina las cargas y descargas de datos."""
import asyncio
import re
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

from .. import cache, config, storage
from ..defontana import AutoDownloadError, TivendoLoginError, auto_download_sources, error_detail
from ..search import Catalog
from ..sources import DATA_SOURCES, FILE_TYPES, load as load_source, read as read_source
from .article_creation import ArticleCreationView
from .credentials import ask_credentials
from .home import StartView
from .price_changes import PriceChangesView
from .search_view import SearchView
from .theme import configure_ui
from .widgets import ProgressDialog, run_in_background


def reasonable_geometry(root, saved: str = "") -> str:
    """Tamaño y posición guardados, ajustados para que la ventana siempre quepa en la pantalla."""
    min_w, min_h = config.MIN_WINDOW_SIZE
    screen_w, screen_h = root.winfo_screenwidth(), root.winfo_screenheight()
    max_w = max(min_w, min(1280, int(screen_w * 0.82)))
    max_h = max(min_h, min(820, int(screen_h * 0.82)))
    width, height = config.DEFAULT_WINDOW_SIZE
    position = ""
    match = re.fullmatch(r"(\d+)x(\d+)([+-]\d+[+-]\d+)?", str(saved or ""))
    if match:
        saved_w, saved_h = int(match[1]), int(match[2])
        width = min(max(saved_w, min_w), max_w)
        height = min(max(saved_h, min_h), max_h)
        if saved_w <= max_w and saved_h <= max_h:
            position = match[3] or ""
    position = position or f"+{max(0, (screen_w - width) // 2)}+{max(0, (screen_h - height) // 2)}"
    return f"{width}x{height}{position}"


class UpdateDialog(ProgressDialog):
    """Progreso de una actualización pedida desde un asistente.

    Ofrece las mismas operaciones que el panel de la pantalla de inicio, para que
    `RootApp.run_source_job` no tenga que distinguir desde dónde se pidió.
    """
    def __init__(self, parent):
        self.parent = parent

    def begin_source_update(self, title, keys, *, batch=False, on_cancel=None):
        super().__init__(self.parent, title, title, "Preparando…", on_cancel)

    report_source_update = ProgressDialog.set_text
    show_source_cancelling = ProgressDialog.cancelling

    def set_source_status(self, key, status):
        pass

    def report_source_failure(self, key, error):
        pass

    def finish_source_update(self, title, text, warning=False):
        self.close()
        if warning:
            messagebox.showwarning(title, text, parent=self.parent)
        elif title != RootApp.UPDATED:  # Si todo salió bien, el asistente ya muestra el listado nuevo.
            messagebox.showinfo(title, text, parent=self.parent)


class RootApp(tk.Tk):
    UPDATED = "Datos actualizados"

    def __init__(self):
        super().__init__()
        storage.protect_saved_credentials()
        configure_ui(self)
        self.geometry(reasonable_geometry(self, storage.load_prefs().get("geometry")))
        self.minsize(*config.MIN_WINDOW_SIZE)
        # Archivo en uso de cada fuente. Su contenido se lee recién cuando hace falta.
        self.source_paths = {key: storage.saved_source_path(key) for key in ("articulos", "packs", "precios")}
        self.start_view = None
        self._catalog = None
        self._credentials_window = None
        self._auto_load_busy = False
        self._source_cancel_event = None
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.show_start()
        threading.Thread(target=storage.remove_old_downloads, daemon=True).start()

    def _on_close(self):
        prefs = storage.load_prefs()
        prefs["geometry"] = self.geometry()
        storage.save_prefs(prefs)
        self.destroy()

    # ---- Pantallas ----
    def _clear(self):
        for widget in self.winfo_children():
            widget.destroy()
        self.start_view = None

    def show_start(self):
        self._clear()
        self.start_view = StartView(
            self,
            on_choose_db=self.open_search,
            on_open_tivendo=self.open_price_changes,
            on_open_ingreso_masivo=self.open_article_creation,
            on_load_file=self.choose_source_file,
            on_update_source=lambda key: self.update_sources((key,)),
            on_auto_load=lambda keys: self.update_sources(keys, batch=True),
            on_open_settings=self.open_settings,
        )
        self._refresh_start_sources()

    def _refresh_start_sources(self, keys=DATA_SOURCES):
        if self.start_view is None:
            return
        for key in keys:
            if key == "proveedores":
                self.start_view.set_source_state(key, bool(storage.load_empresas()), storage.suppliers_date())
            else:
                path = self.source_paths[key]
                self.start_view.set_source_state(key, path is not None, storage.source_date(key, path, fallback=""))

    def open_price_changes(self):
        self._clear()
        PriceChangesView(self, self.source_paths["articulos"], self.source_paths["precios"], self.show_start)

    def open_article_creation(self):
        self._clear()
        ArticleCreationView(self, self.source_paths["articulos"], self.show_start)

    # ---- Buscador ----
    def open_search(self):
        """Abre el buscador, leyendo antes los archivos que todavía no estén en memoria."""
        path = self.source_paths["articulos"]
        if path is None:
            messagebox.showwarning("Listado no cargado",
                                   "Primero debes seleccionar el Excel LISTADO DE ARTÍCULOS al inicio.")
            return
        self.load_search_catalog(path, self._show_search)

    def load_search_catalog(self, path, on_ready):
        """Prepara el catálogo de búsqueda de `path` y llama a `on_ready(ruta, catálogo, rangos)`."""
        extras = {key: self.source_paths[key] for key in ("packs", "precios")}
        files = {"articulos": path, **{key: value for key, value in extras.items() if value is not None}}
        stamp = tuple((key, str(value), value.stat().st_mtime) for key, value in files.items() if value.exists())
        if self._catalog is not None and self._catalog[0] == stamp:
            on_ready(path, *self._catalog[1:])
            return
        progress = ProgressDialog(self, "Cargando datos", "Preparando el buscador", f"Leyendo {path.name}…")
        failures = []

        def load_extra(key):
            if extras[key] is None:
                return {}
            self.after(0, lambda: progress.set_text(f"Leyendo {DATA_SOURCES[key].lower()}…"))
            try:
                return load_source(key, extras[key])
            except Exception as exc:
                failures.append(f"{DATA_SOURCES[key]}: {exc}")
                return {}

        def work():
            articles = load_source("articulos", path)
            packs, ranges = load_extra("packs"), load_extra("precios")
            return Catalog(articles, packs), ranges

        def done(result, error):
            progress.close()
            if error is not None:
                messagebox.showerror("Error al cargar el listado", str(error))
                return
            if failures:
                messagebox.showerror("Error al cargar packs/precios",
                                     "No se pudieron cargar los archivos asociados.\n\nDetalle: " + "\n".join(failures))
            else:
                self._catalog = stamp, *result
            on_ready(path, *result)

        run_in_background(self, work, done)

    def _show_search(self, path, catalog, ranges):
        self._clear()
        SearchView(self, path, catalog, ranges, self.show_start)

    # ---- Datos ----
    def choose_source_file(self, key):
        prefs = storage.load_prefs()
        selected = filedialog.askopenfilename(
            title=f"Selecciona el archivo de {DATA_SOURCES[key].lower()}",
            initialdir=prefs.get("last_dir"), filetypes=FILE_TYPES[key], parent=self)
        if not selected:
            return
        path = Path(selected)
        prefs["last_dir"] = str(path.parent)
        storage.save_prefs(prefs)

        def load(progress, started, _finished):
            started(key)
            progress(f"Leyendo {path.name}…")
            parsed = read_source(key, path)
            return {key: parsed if key == "proveedores" else (path, parsed)}, {}

        self.run_source_job((key,), load)

    def open_settings(self):
        if not self._auto_load_busy:
            self.ask_auto_credentials(force_prompt=True)

    def ask_auto_credentials(self, *, force_prompt=False):
        saved = storage.load_auto_credentials()
        if not force_prompt and saved["usuario"] and saved["password"]:
            return saved["usuario"], saved["password"]
        if self._credentials_window is not None:
            self._credentials_window.lift()
            return None

        def opened(dialog):
            self._credentials_window = dialog

        try:
            return ask_credentials(self, saved, editing=force_prompt, on_open=opened)
        finally:
            self._credentials_window = None

    def update_articles(self, on_success):
        """Descarga solo el listado de artículos y llama a `on_success(ruta)`."""
        self.update_sources(("articulos",), on_success)

    def update_sources(self, keys, on_success=None, *, batch=False):
        if not keys or self._auto_load_busy:
            return
        credentials = self.ask_auto_credentials()
        if not credentials:
            return
        usuario, password = credentials

        def load(progress, started, finished):
            try:
                return asyncio.run(auto_download_sources(
                    usuario, password, keys, progress, on_start=started, on_result=finished,
                    cancel_event=self._source_cancel_event))
            except TivendoLoginError as exc:
                storage.save_auto_credentials(usuario, "")
                raise AutoDownloadError("Defontana rechazó los datos de acceso. "
                                        "Corrige el correo y la contraseña en Configuración.") from exc

        self.run_source_job(keys, load, on_success, batch=batch, cancellable=True)

    def _apply_source(self, key, result):
        """Empieza a usar una fuente ya leída y validada."""
        if key == "proveedores":
            storage.save_empresas(result)
            return
        path, parsed = result
        storage.save_resource_load(key, path)
        cache.store(key, path, parsed)
        self.source_paths[key] = path
        storage.remove_old_downloads()

    def run_source_job(self, keys, load, on_success=None, *, batch=False, cancellable=False):
        """Ejecuta `load` en segundo plano y aplica cada fuente por separado.

        Una fuente con error conserva sus datos anteriores y no afecta a las demás.
        """
        if self._auto_load_busy:
            return
        self._auto_load_busy = True
        cancel_event = self._source_cancel_event = threading.Event()
        panel = self.start_view or UpdateDialog(self)
        updated, errors = {}, {}

        def names(items):
            return ", ".join(DATA_SOURCES[key] for key in items)

        def cancel():
            if not cancel_event.is_set():
                cancel_event.set()
                panel.show_source_cancelling()

        def unless_cancelled(action):
            self.after(0, lambda: None if cancel_event.is_set() else action())

        def report(text):
            unless_cancelled(lambda: panel.report_source_update(text))

        def started(key):
            unless_cancelled(lambda: panel.set_source_status(key, "Actualizando"))

        def finished(key, result, error):
            self.after(0, lambda: apply_source(key, result, error))

        def apply_source(key, result, error):
            if key in updated or key in errors:
                return
            if error is None:
                try:
                    self._apply_source(key, result)
                except OSError:
                    error = AutoDownloadError("No se pudo guardar la actualización en este equipo.")
                except Exception as exc:
                    error = exc
            if error is None:
                updated[key] = result
                self._refresh_start_sources((key,))
            else:
                errors[key] = error
                panel.set_source_status(key, "Error")
                panel.report_source_failure(key, error)

        def finish(loaded, failures):
            for key in keys:
                if key in loaded or key in failures:
                    apply_source(key, loaded.get(key), failures.get(key))
            self._auto_load_busy = False
            self._source_cancel_event = None
            summary()
            if on_success is not None and "articulos" in updated:
                on_success(updated["articulos"][0])

        def summary():
            if cancel_event.is_set():
                for key in keys:
                    if key not in updated and key not in errors:
                        panel.set_source_status(key, "Cancelado")
                lines = ["La actualización se detuvo."]
                if updated:
                    lines.append(f"Actualizado: {names(updated)}.")
                if errors:
                    lines.append(f"Con error: {names(errors)}.")
                panel.finish_source_update("Actualización cancelada", "\n".join(lines), warning=bool(errors))
            elif errors:
                by_reason = {}
                for key, error in errors.items():
                    by_reason.setdefault(error_detail(error), []).append(key)
                lines = [f"Actualizado: {names(updated)}."] if updated else []
                lines += [f"{names(sources)}: {reason}" for reason, sources in by_reason.items()]
                lines.append("Las fuentes con error conservan sus datos anteriores.")
                panel.finish_source_update("Actualización incompleta", "\n".join(lines), warning=True)
            else:
                panel.finish_source_update(self.UPDATED, names(updated))

        def work():
            try:
                return load(report, started, finished)
            except asyncio.CancelledError:
                return {}, {}
            except Exception as exc:
                return {}, dict.fromkeys(keys, exc)

        if batch:
            title = "Actualizar todos los datos" if len(keys) == len(DATA_SOURCES) else "Actualizar seleccionados"
        else:
            title = f"Actualizar {DATA_SOURCES[keys[0]].lower()}"
        panel.begin_source_update(title, keys, batch=batch, on_cancel=cancel if cancellable else None)
        run_in_background(self, work, lambda result, _error: finish(*result))
