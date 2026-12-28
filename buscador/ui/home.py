"""Pantalla de inicio: tareas y datos cargados."""
import tkinter as tk
from tkinter import ttk

from .. import config, storage
from ..defontana import error_detail
from ..games import GamesWindow
from ..sources import DATA_SOURCES


class StartView(ttk.Frame):
    """Inicio con tareas principales y fuentes de datos claramente separadas."""
    def __init__(
        self,
        master,
        on_choose_db,
        on_open_tivendo,
        on_open_ingreso_masivo,
        on_load_file,
        on_update_source,
        on_auto_load,
        on_open_settings=None,
    ):
        super().__init__(master, style="Home.TFrame")
        self.master.title("Herramientas — MERCADO HOUSE")
        self.pack(fill="both", expand=True)

        # El pie se reserva primero para que permanezca abajo incluso en 960 × 620.
        footer = ttk.Frame(self, style="Home.TFrame")
        footer.pack(side="bottom", fill="x", padx=18, pady=(7, 12))
        ttk.Label(footer, text=f"Versión {config.APP_VERSION}", style="HomeMuted.TLabel").pack(side="right")
        self._games_window = None
        ttk.Button(footer, text="Aburrido", command=self._open_games).pack(side="right", padx=(0, 14))
        self.btn_cargar_auto = ttk.Button(footer, text="Actualizar todos los datos",
                                          command=lambda: on_auto_load(self.selected_sources()),
                                          style="HomeTeal.TButton")
        self.btn_cargar_auto.pack(side="left")
        self.update_controls = [self.btn_cargar_auto]
        self.update_in_progress = False
        self.article_loaded = False

        header = ttk.Frame(self, style="HomeHero.TFrame", padding=(0, 8))
        header.pack(fill="x", padx=18, pady=(12, 9))
        header.columnconfigure(0, weight=1, uniform="header_sides")
        header.columnconfigure(2, weight=1, uniform="header_sides")
        ttk.Label(header, text="MERCADO HOUSE", style="HomeHeroEyebrow.TLabel").grid(row=0, column=1)
        ttk.Label(header, text="Herramientas", style="HomeHeroTitle.TLabel").grid(row=1, column=1, pady=(2, 0))
        ttk.Label(header, text="Artículos, proveedores y archivos para Tivendo.",
                  style="HomeHeroSubtitle.TLabel").grid(row=2, column=1, pady=(2, 0))
        if on_open_settings is not None:
            self.btn_settings = ttk.Button(header, text="⚙ Configuración", command=on_open_settings)
            self.btn_settings.grid(row=0, column=2, rowspan=3, sticky="ne")
            self.update_controls.append(self.btn_settings)

        ttk.Label(self, text="ELIGE UNA TAREA", style="HomeSection.TLabel").pack(
            anchor="w", padx=18, pady=(0, 3))

        tasks = ttk.Frame(self, style="Home.TFrame")
        tasks.pack(fill="x", padx=18)
        for col in range(3):
            tasks.columnconfigure(col, weight=1, uniform="tasks")

        def task(col, tone, title, command):
            card = ttk.Frame(tasks, style=f"Home{tone}.TFrame", padding=7)
            card.grid(row=0, column=col, sticky="nsew", padx=(0, 6) if col < 2 else 0, pady=4)
            button = ttk.Button(card, text=title, command=command,
                                style=f"Home{tone}.TButton")
            button.pack(fill="x")
            self.update_controls.append(button)
            return button

        self.btn_buscar = task(0, "Blue", "Buscar códigos", on_choose_db)
        task(1, "Coral", "Cambios masivos de precios", on_open_tivendo)
        task(2, "Teal", "Ingreso masivo de artículos", on_open_ingreso_masivo)

        sources = ttk.Frame(self, style="HomeData.TFrame", padding=(14, 8))
        sources.pack(fill="x", padx=18, pady=(9, 0))
        sources.columnconfigure(2, weight=1)
        ttk.Label(sources, text="Datos cargados", style="HomeDataTitle.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 4))
        ttk.Label(sources, text="Marca qué actualizar en grupo.",
                  style="HomeDataMuted.TLabel").grid(row=0, column=2, sticky="w", padx=(12, 0))
        self.btn_toggle_sources = ttk.Button(sources, width=15, command=self.toggle_all_sources,
                                             style="HomeSelection.TButton")
        self.btn_toggle_sources.grid(row=0, column=4, sticky="e", pady=(0, 4))
        self.update_controls.append(self.btn_toggle_sources)

        selected = storage.load_prefs().get("update_sources")
        if not isinstance(selected, list):
            selected = DATA_SOURCES
        self.source_selection = {}
        self.source_labels = {}
        self.source_update_buttons = {}
        for row, (key, title) in enumerate(DATA_SOURCES.items(), start=1):
            choice = tk.BooleanVar(master=self, value=key in selected)
            self.source_selection[key] = choice
            select = ttk.Checkbutton(sources, text=title, variable=choice, style="HomeData.TCheckbutton",
                                     command=self.save_source_selection)
            select.grid(row=row, column=0, sticky="w", pady=2)
            label = ttk.Label(sources, width=13, style="HomeDataMuted.TLabel")
            label.grid(row=row, column=1, sticky="w", padx=(8, 0), pady=2)
            date = ttk.Label(sources, style="HomeDataMuted.TLabel")
            date.grid(row=row, column=2, sticky="w", padx=(12, 4))
            self.source_labels[key] = label, date
            choose = ttk.Button(sources, text="Elegir archivo", command=lambda key=key: on_load_file(key))
            choose.grid(row=row, column=3, padx=(8, 0), pady=2)
            update = ttk.Button(sources, text="Actualizar", command=lambda key=key: on_update_source(key))
            update.grid(row=row, column=4, padx=(8, 0), pady=2)
            self.source_update_buttons[key] = update
            self.update_controls.extend((select, choose, update))
        self.refresh_source_selection_controls()

        self.update_panel = ttk.Frame(self, style="HomeData.TFrame", padding=(14, 10))
        self.update_title = ttk.Label(self.update_panel, style="HomeDataTitle.TLabel")
        self.update_title.pack(anchor="w")
        self.update_status = ttk.Label(self.update_panel, style="HomeDataMuted.TLabel", wraplength=830, justify="left")
        self.update_status.pack(fill="x", pady=(4, 0))
        self.update_failures = ttk.Label(self.update_panel, style="HomeDataWarning.TLabel",
                                        wraplength=830, justify="left")
        self.source_failure_details = {}
        self.update_bar = ttk.Progressbar(self.update_panel, mode="indeterminate")

    def _open_games(self):
        if self._games_window is None or not self._games_window.winfo_exists():
            self._games_window = GamesWindow(self)
        else:
            self._games_window.deiconify()
            self._games_window.lift()

    def selected_sources(self):
        return tuple(key for key, choice in self.source_selection.items() if choice.get())

    def refresh_source_selection_controls(self):
        count = len(self.selected_sources())
        all_selected = count == len(DATA_SOURCES)
        title = "Actualizar todos los datos" if all_selected else "Actualizar seleccionados"
        self.btn_cargar_auto.config(text=title, state="normal" if count else "disabled")
        self.btn_toggle_sources.config(text="Desmarcar todas" if all_selected else "Marcar todas")

    def save_source_selection(self):
        prefs = storage.load_prefs()
        prefs["update_sources"] = list(self.selected_sources())
        storage.save_prefs(prefs)
        self.refresh_source_selection_controls()

    def toggle_all_sources(self):
        select = not all(choice.get() for choice in self.source_selection.values())
        for choice in self.source_selection.values():
            choice.set(select)
        self.save_source_selection()

    def begin_source_update(self, title, keys, *, batch=False, on_cancel=None):
        self.update_in_progress = True
        self.source_failure_details.clear()
        self.update_failures.pack_forget()
        for key in DATA_SOURCES:
            if key in keys:
                self.set_source_status(key, "Esperando")
            elif batch:
                self.set_source_status(key, "Omitido")
        self.update_panel.pack(fill="x", padx=18, pady=(12, 0))
        self.update_title.config(text=title)
        self.update_status.config(text="Preparando…", style="HomeDataMuted.TLabel")
        self.update_bar.pack(fill="x", pady=(8, 0))
        self.update_bar.start(10)
        self.update_enabled = [button for button in self.update_controls if not button.instate(("disabled",))]
        for button in self.update_enabled:
            button.state(("disabled",))
        self.cancel_button = None
        self._cancel_button_original = None
        if on_cancel is not None:
            button = self.btn_cargar_auto if batch else self.source_update_buttons[keys[0]]
            self.cancel_button = button
            self._cancel_button_original = button.cget("text"), button.cget("command")
            button.config(text="Cancelar actualización", command=on_cancel, state="normal")

    def report_source_update(self, text):
        self.update_status.config(text=text)

    def report_source_failure(self, key, error):
        self.source_failure_details[key] = f"{DATA_SOURCES[key]} · {error_detail(error)}"
        self.update_failures.config(text="\n".join(self.source_failure_details.values()))
        self.update_failures.pack(fill="x", pady=(8, 0))

    def show_source_cancelling(self):
        self.update_status.config(text="Cancelando la actualización…")
        if self.cancel_button is not None:
            self.cancel_button.config(text="Cancelando…", state="disabled")

    def finish_source_update(self, title, text, warning=False):
        self.update_bar.stop()
        self.update_bar.pack_forget()
        self.update_failures.pack_forget()
        self.update_title.config(text=title)
        self.update_status.config(text=text, style="HomeDataWarning.TLabel" if warning else "HomeDataSuccess.TLabel")
        if self.cancel_button is not None:
            old_text, old_command = self._cancel_button_original
            self.cancel_button.config(text=old_text, command=old_command)
            self.cancel_button = None
            self._cancel_button_original = None
        for button in self.update_enabled:
            button.state(("!disabled",))
        self.update_in_progress = False
        self.btn_buscar.config(state="normal" if self.article_loaded else "disabled")
        self.refresh_source_selection_controls()

    def set_source_status(self, key, status):
        label, _ = self.source_labels[key]
        color = {"Listo": "Success", "Actualizando": "Active", "Error": "Danger"}.get(status, "Muted")
        label.config(text=status, style=f"HomeData{color}.TLabel")

    def set_source_state(self, key, loaded, date):
        self.set_source_status(key, "Listo" if loaded else "Sin cargar")
        _, date_label = self.source_labels[key]
        date_label.config(text=f"Última actualización: {date}" if date else "Última actualización: sin registro")
        if key == "articulos":
            self.article_loaded = loaded
            if not self.update_in_progress:
                self.btn_buscar.config(state="normal" if loaded else "disabled")
