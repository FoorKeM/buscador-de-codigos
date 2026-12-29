"""Piezas que comparten las pantallas: diálogos, progreso, tablas y asistentes."""
import threading
import tkinter as tk
from tkinter import ttk

from .theme import ERROR_COLOR, UI, style_text


def center_over(window, parent) -> None:
    """Centra una ventana secundaria sobre la principal."""
    window.update_idletasks()
    x = parent.winfo_rootx() + max(0, (parent.winfo_width() - window.winfo_width()) // 2)
    y = parent.winfo_rooty() + max(0, (parent.winfo_height() - window.winfo_height()) // 2)
    window.geometry(f"+{x}+{y}")


def open_dialog(parent, title: str):
    """Ventana secundaria que bloquea la principal mientras está abierta."""
    dialog = tk.Toplevel(parent)
    dialog.title(title)
    dialog.configure(background=UI["background"])
    dialog.resizable(False, False)
    dialog.transient(parent)
    dialog.grab_set()
    return dialog


def ask_choice(parent, title: str, text: str, options, recommended=None):
    """Pregunta con botones propios. Devuelve el valor elegido, o None si se cancela.

    `options` son tuplas (texto, valor, habilitada). La recomendada se destaca y responde a Enter.
    """
    dialog = open_dialog(parent, title)
    frame = ttk.Frame(dialog, padding=20)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text=text, wraplength=520, justify="left").pack(anchor="w", pady=(0, 16))
    result = None

    def choose(value):
        nonlocal result
        result = value
        dialog.destroy()

    buttons = ttk.Frame(frame)
    buttons.pack(anchor="e")
    for label, value, enabled in options:
        main = value == recommended
        button = ttk.Button(buttons, text=label, command=lambda value=value: choose(value),
                            style="Primary.TButton" if main else "TButton", state="normal" if enabled else "disabled")
        button.pack(side="left", padx=(0, 8))
        button.bind("<Return>", lambda _event, button=button: button.invoke())
        if main:
            button.focus_set()
    ttk.Button(buttons, text="Cancelar", command=dialog.destroy).pack(side="left")
    dialog.bind("<Escape>", lambda _event: dialog.destroy())
    center_over(dialog, parent)
    parent.wait_window(dialog)
    return result


def run_in_background(widget, work, done) -> None:
    """Ejecuta `work()` en un hilo y entrega `done(resultado, error)` a la interfaz.

    Es la única forma de hacer trabajo pesado: los hilos nunca tocan los controles.
    """
    def worker():
        result = error = None
        try:
            result = work()
        except Exception as exc:
            error = exc
        try:
            widget.after(0, lambda: done(result, error))
        except (tk.TclError, RuntimeError):
            pass  # La ventana se cerró antes de terminar.

    threading.Thread(target=worker, daemon=True).start()


class ProgressDialog:
    """Aviso de trabajo en curso, con cancelación opcional."""
    def __init__(self, parent, title, heading, text="", on_cancel=None):
        self.window = open_dialog(parent, title)
        self.window.protocol("WM_DELETE_WINDOW", on_cancel or (lambda: None))
        box = ttk.Frame(self.window, padding=20)
        box.pack(fill="both", expand=True)
        ttk.Label(box, text=heading, style="Section.TLabel").pack(anchor="w")
        self.status = ttk.Label(box, text=text, style="Muted.TLabel", width=54, wraplength=420)
        self.status.pack(anchor="w", pady=(6, 10))
        self.bar = ttk.Progressbar(box, mode="indeterminate", length=420)
        self.bar.pack(fill="x")
        self.bar.start(10)
        self.cancel_button = None
        if on_cancel is not None:
            self.cancel_button = ttk.Button(box, text="Cancelar actualización", command=on_cancel)
            self.cancel_button.pack(anchor="e", pady=(10, 0))
        center_over(self.window, parent)

    def set_text(self, text):
        self.status.config(text=text)

    def cancelling(self):
        self.set_text("Cancelando la actualización…")
        self.cancel_button.config(text="Cancelando…", state="disabled")

    def close(self):
        self.bar.stop()
        self.window.destroy()


def filter_combobox(term: str, choices: list, combo, variable) -> None:
    """Muestra solo las opciones que contienen el texto; sin coincidencias, muestra todas."""
    values = [choice for choice in choices if term in choice.lower()] or choices
    current = combo.get()
    combo.configure(values=values)
    variable.set(current if current in values else values[0] if values else "")


def paste_text_column(parent, title):
    """Cuadro para pegar una columna de Excel, con sus barras de desplazamiento."""
    parent.columnconfigure(0, weight=1)
    parent.rowconfigure(0, minsize=34)
    parent.rowconfigure(1, weight=1)
    label = ttk.Label(parent, text=title, anchor="w")
    label.grid(row=0, column=0, columnspan=2, sticky="ew")
    parent.bind("<Configure>", lambda event: label.configure(wraplength=max(80, event.width - 8)))
    text = style_text(tk.Text(parent, wrap="none", height=8, width=1))
    text.grid(row=1, column=0, sticky="nsew")
    vertical = ttk.Scrollbar(parent, orient="vertical", command=text.yview)
    vertical.grid(row=1, column=1, sticky="ns")
    horizontal = ttk.Scrollbar(parent, orient="horizontal", command=text.xview)
    horizontal.grid(row=2, column=0, sticky="ew")
    text.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
    return text


def text_lines(text) -> list:
    return text.get("1.0", "end-1c").splitlines()


def show_errors(texts, errors) -> None:
    """Marca en rojo solo las celdas con error, dadas como (columna, línea)."""
    for text in texts:
        text.tag_configure("error_dato", background=ERROR_COLOR)
        text.tag_remove("error_dato", "1.0", "end")
    for column, line in errors:
        texts[column].tag_add("error_dato", f"{line}.0", f"{line}.end+1c")


class CellEditor:
    """Edición con doble clic de las celdas de una tabla.

    `editable(columna)` decide qué se puede cambiar y `on_save(fila, columna, texto)`
    recibe el valor nuevo. Enter o salir de la celda guarda; Escape descarta.
    """
    def __init__(self, tree, editable, on_save):
        self.tree, self.editable, self.on_save = tree, editable, on_save
        self.entry = None
        self._cell = None
        tree.bind("<Double-1>", self.begin)

    def begin(self, event):
        self.close()
        row = self.tree.identify_row(event.y)
        position = self.tree.identify_column(event.x)
        if not row or position == "#0":
            return
        column = self.tree.column(position, "id")
        box = self.tree.bbox(row, position)
        if not box or not self.editable(column):
            return
        x, y, width, height = box
        self._cell = row, column
        self.entry = tk.Entry(self.tree)
        self.entry.insert(0, self.tree.set(row, column))
        self.entry.select_range(0, "end")
        self.entry.focus()
        self.entry.place(x=x, y=y, width=width, height=height)
        self.entry.bind("<Return>", self.save)
        self.entry.bind("<FocusOut>", self.save)
        self.entry.bind("<Escape>", lambda _event: self.close())

    def save(self, _event=None):
        if self.entry is None:
            return
        value = self.entry.get()
        row, column = self._cell
        self.close()
        self.on_save(row, column, value)

    def close(self):
        entry, self.entry, self._cell = self.entry, None, None
        if entry is not None:
            entry.destroy()


class WizardView(ttk.Frame):
    """Base de los asistentes: título, pasos y carga del listado de artículos.

    Cada asistente define `STEPS` y completa `prepare_articles`, `articles_loading`,
    `articles_ready` y `articles_failed`.
    """
    STEPS = ()

    def __init__(self, master, title, on_home, step_padding=0):
        super().__init__(master)
        self.pack(fill="both", expand=True)
        self._on_home = on_home
        self._articles_job = 0
        self.articles_busy = False
        top = ttk.Frame(self, padding=(16, 12, 16, 4))
        top.pack(fill="x")
        ttk.Button(top, text="← Inicio", command=self.go_home).pack(side="left")
        ttk.Label(top, text=title, style="Title.TLabel").pack(side="left", padx=16)
        self.steps = []
        for current in range(1, len(self.STEPS) + 1):
            step = ttk.Frame(self, padding=step_padding)
            bar = ttk.Frame(step)
            bar.pack(fill="x", pady=(0, 12))
            for number, name in enumerate(self.STEPS, 1):
                ttk.Label(bar, text=f"{number}. {name}",
                          style="Section.TLabel" if number == current else "Muted.TLabel").pack(side="left", padx=(0, 20))
            self.steps.append(step)

    def go_home(self):
        self.destroy()
        self._on_home()

    def show_step(self, number: int):
        for step in self.steps:
            step.pack_forget()
        self.steps[number - 1].pack(fill="both", expand=True)

    # ---- Listado de artículos ----
    def update_articles(self):
        """Descarga un listado nuevo; se carga aquí solo si la descarga terminó bien."""
        self.master.update_articles(self.load_articles)

    def load_articles(self, path):
        self._articles_job += 1
        job = self._articles_job
        self.articles_busy = True
        self.articles_loading(path)

        def done(result, error):
            if not self.winfo_exists() or job != self._articles_job:
                return
            self.articles_busy = False
            if error is not None:
                self.articles_failed(error)
            else:
                self.articles_ready(path, result)

        run_in_background(self, lambda: self.prepare_articles(path), done)
