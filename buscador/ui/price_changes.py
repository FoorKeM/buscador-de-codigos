"""Asistente de cambios masivos de precios."""
import csv
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import pandas as pd

from .. import config, storage
from ..pasted import SeveralColumns, parse_column
from ..price_ranges import resumen_rango_venta
from ..prices import COLUMNAS_TIVENDO, articulos_por_barra, clean_price, preparar_fila_precio
from ..sources import load as load_source, rangos_guardados_para_revision
from ..text import normalize_code, normalize_text
from .theme import ERROR_COLOR, STRIPE_COLOR, UI, style_text
from .widgets import CellEditor, WizardView, ask_choice, show_errors, text_lines

# Columnas para pegar: (título, ancho, ancho del texto del título, encabezados que se descartan)
PASTE_COLUMNS = (
    ("Barras internas", 24, 180, {"barra", "barras", "barra interna", "barras internas", "codigo barra interno",
                                  "codigobarrainterno", "codigo"}),
    ("Rango inicial 1", 8, 86, {"rango inicial 1", "rangoinicial1"}),
    ("Rango final 1", 8, 86, {"rango final 1", "rangofinal1"}),
    ("Precios 1", 14, 120, {"precio", "precios", "precio 1", "precio1"}),
    ("Rango inicial 2", 8, 86, {"rango inicial 2", "rangoinicial2"}),
    ("Rango final 2", 8, 86, {"rango final 2", "rangofinal2"}),
    ("Precios 2", 14, 120, {"precio 2", "precio2", "precios 2"}),
)

# Tabla de revisión: columna -> (título, ancho)
REVIEW_COLUMNS = {
    "Código": ("Código", 100), "Nombre": ("Artículo", 265), "CodigoBarraInterno": ("Barra interna", 150),
    "RangoInicial1": ("Rango inicial 1", 125), "RangoFinal1": ("Rango final 1", 125), "Precio1": ("Precio 1", 100),
    "RangoInicial2": ("Rango inicial 2", 125), "RangoFinal2": ("Rango final 2", 125), "Precio2": ("Precio 2", 100),
    "RangoExistente": ("¿Tiene otro rango?", 195),
}
SECOND_RANGE = ("RangoInicial2", "RangoFinal2", "Precio2")


class PriceChangesView(WizardView):
    STEPS = ("Listado", "Pegar precios", "Revisar y exportar")

    def __init__(self, master, articles_path, ranges_path, on_home):
        super().__init__(master, "Cambios masivos de precios", on_home, step_padding=16)
        master.title(f"Tivendo - Cambios masivos de precios ({config.APP_VERSION})")
        self.ranges_path = ranges_path
        self.products = None   # barra interna -> artículos; None mientras no haya listado
        self.ranges = {}
        self.rows = []         # filas de la revisión, incluidas las ocultas por el filtro
        self.practice = False
        self.second_range = tk.BooleanVar(self, False)
        self._build_list_step(self.steps[0])
        self._build_paste_step(self.steps[1])
        self._build_review_step(self.steps[2])
        self._show_second_range()
        self.show_step(1)
        if articles_path is not None:
            self.load_articles(articles_path)

    # ---- Paso 1: listado ----
    def _build_list_step(self, step):
        self.btn_to_paste = ttk.Button(step, text="Continuar: pegar precios →", style="Primary.TButton",
                                       state="disabled", command=lambda: self.show_step(2))
        self.btn_to_paste.pack(side="bottom", anchor="e", pady=12)
        ttk.Label(step, text="Cambia precios de productos que ya existen", style="Section.TLabel").pack(anchor="w")
        ttk.Label(step, text="1. Confirma el listado.  2. Pega barras y precios nuevos.  "
                             "3. Revisa y guarda el Excel para Tivendo.", foreground="#444").pack(anchor="w", pady=(4, 12))
        box = ttk.Frame(step, style="Card.TFrame", padding=10)
        box.pack(fill="x", pady=(4, 8))
        box.columnconfigure(0, weight=1)
        ttk.Label(box, text="Artículos", style="Card.Section.TLabel").grid(row=0, column=0, sticky="w")
        self.lbl_listado = ttk.Label(box, text="Listado aún no cargado", style="Card.Muted.TLabel", wraplength=850)
        self.lbl_listado.grid(row=1, column=0, sticky="w", pady=(4, 0))
        self.lbl_archivo = ttk.Label(box, text="Todavía no hay un listado cargado.", style="Card.Muted.TLabel",
                                     wraplength=850)
        self.lbl_archivo.grid(row=2, column=0, sticky="w", pady=(4, 0))
        self.lbl_fecha = ttk.Label(box, text="", style="Card.Muted.TLabel")
        self.lbl_fecha.grid(row=3, column=0, sticky="w", pady=(4, 0))
        ttk.Button(box, text="Actualizar artículos", command=self.update_articles,
                   style="Primary.TButton").grid(row=4, column=0, sticky="w", pady=(8, 0))
        ttk.Label(step, text="Usa el listado guardado. Actualiza artículos solo cuando lo necesites.",
                  style="Muted.TLabel").pack(anchor="w", pady=(4, 6))
        self.progress = ttk.Progressbar(step, mode="indeterminate")

    def prepare_articles(self, path):
        """Se ejecuta en segundo plano: no toca la interfaz."""
        return articulos_por_barra(load_source("articulos", path)), *rangos_guardados_para_revision(self.ranges_path)

    def articles_loading(self, path):
        self.lbl_listado.config(text=f"Cargando listado: {path.name} ...", style="Card.Muted.TLabel")
        self.progress.pack(anchor="w", fill="x", pady=(4, 0))
        self.progress.start(10)
        self._refresh_buttons()

    def articles_ready(self, path, result):
        self.products, self.ranges, ranges_text = result
        count = sum(map(len, self.products.values()))
        self._stop_progress()
        self.lbl_rangos_fuente.config(text=ranges_text)
        self.lbl_listado.config(text=f"Listado comprobado · {count:,} artículos con barra interna",
                                style="Card.Success.TLabel")
        self.lbl_archivo.config(text=f"Archivo: {path.name}")
        self.lbl_fecha.config(text=f"Última descarga de artículos: {storage.source_date('articulos', path)}")
        self._refresh_buttons()

    def articles_failed(self, error):
        self._stop_progress()
        self.lbl_listado.config(text="No se pudo cargar el listado", style="Card.Warning.TLabel")
        self._refresh_buttons()
        messagebox.showerror("Error", f"No se pudo cargar el listado.\n{error}")

    def _stop_progress(self):
        self.progress.stop()
        self.progress.pack_forget()

    @property
    def ready(self) -> bool:
        return self.products is not None and not self.articles_busy

    def _refresh_buttons(self):
        self.btn_to_paste.config(state="normal" if self.ready else "disabled")
        self.check_pasted()

    # ---- Paso 2: pegar columnas ----
    def _build_paste_step(self, step):
        ttk.Label(step, text="Pega tus columnas de Excel", style="Section.TLabel").pack(anchor="w")
        ttk.Label(step, text="Primero pega las barras y después los precios. Cada línea corresponde al mismo producto.",
                  style="Muted.TLabel").pack(anchor="w", pady=(3, 8))
        tools = ttk.Frame(step)
        tools.pack(fill="x", pady=(0, 6))
        ttk.Label(tools, text="Rango 1 habilitado", style="Muted.TLabel").pack(side="left")
        self.btn_segundo_rango = ttk.Button(tools, command=self.toggle_second_range)
        self.btn_segundo_rango.pack(side="left", padx=8)
        ttk.Button(tools, text="Ejemplo", command=self.load_example).pack(side="right", padx=6)
        self.lbl_pegado = ttk.Label(step, text="Pega una columna completa en cada cuadro.", style="Muted.TLabel",
                                    wraplength=900)
        self.lbl_pegado.pack(anchor="w", pady=(0, 6))

        bottom = ttk.Frame(step)
        bottom.pack(side="bottom", fill="x", pady=(10, 0))
        ttk.Button(bottom, text="← Volver", command=lambda: self.show_step(1)).pack(side="left")
        ttk.Button(bottom, text="Limpiar columnas", command=self.clear_pasted).pack(side="left", padx=6)
        self.btn_revisar = ttk.Button(bottom, text="Comprobar y revisar precios →", command=self.review,
                                      style="Primary.TButton", state="disabled")
        self.btn_revisar.pack(side="right")
        ttk.Label(step, text="Enter baja una fila. Ctrl+V pega desde el cursor. Ctrl+A selecciona toda la columna. "
                             "Cantidades: hasta 1000.", style="Muted.TLabel").pack(anchor="w", pady=(6, 0))

        area = ttk.Frame(step)
        area.pack(fill="y", expand=True, anchor="n")
        area.rowconfigure(0, weight=1)
        self._scrolling = False
        self.texts, self._shells = [], []
        for index, (title, width, title_width, _headers) in enumerate(PASTE_COLUMNS):
            shell = ttk.Frame(area)
            shell.grid(row=0, column=index, sticky="nsew", padx=(0, 6))
            shell.rowconfigure(0, minsize=36)
            shell.rowconfigure(1, weight=1)
            shell.columnconfigure(0, weight=1)
            ttk.Label(shell, text=title, style="Muted.TLabel", wraplength=title_width).grid(row=0, column=0, sticky="sw")
            text = style_text(tk.Text(shell, wrap="none", width=width, height=12, undo=True))
            text.configure(relief="flat", borderwidth=0, padx=5, pady=5,
                           yscrollcommand=lambda first, last, i=index: self._column_scrolled(i, first, last))
            text.grid(row=1, column=0, sticky="nsew")
            text.bind("<<Modified>>", self._text_modified)
            for keys in ("<Control-v>", "<Control-V>", "<<Paste>>"):
                text.bind(keys, lambda _event, i=index: self.paste_column(i))
            for keys in ("<Return>", "<KP_Enter>"):
                text.bind(keys, self._next_line)
            for keys in ("<Control-a>", "<Control-A>"):
                text.bind(keys, self._select_column)
            self.texts.append(text)
            self._shells.append(shell)
        self._scroll = ttk.Scrollbar(area, orient="vertical", command=self._scroll_columns)
        self._scroll.grid(row=0, column=len(PASTE_COLUMNS), sticky="ns", pady=(36, 0))

    def _active_columns(self):
        return range(len(PASTE_COLUMNS) if self.second_range.get() else 4)

    def toggle_second_range(self):
        self.second_range.set(not self.second_range.get())
        if self.second_range.get():
            self._fill_first_range()
        self._show_second_range()

    def _show_second_range(self):
        """Muestra u oculta el segundo rango en el pegado y en la revisión."""
        active = self._active_columns()
        for index, shell in enumerate(self._shells):
            shell.grid() if index in active else shell.grid_remove()
        self.btn_segundo_rango.config(
            text="− Quitar segundo rango" if self.second_range.get() else "+ Segundo rango y precio")
        self.tree.configure(displaycolumns=[column for column in REVIEW_COLUMNS
                                            if self.second_range.get() or column not in SECOND_RANGE])
        self.check_pasted()

    def _scroll_columns(self, *args):
        """Mueve todas las columnas a la vez para que cada fila siga alineada."""
        self._scrolling = True
        try:
            self.texts[0].yview(*args)
            line = self.texts[0].index("@0,0")
            for index in self._active_columns():
                self.texts[index].yview(line)
        finally:
            self._scrolling = False
        self._scroll.set(*self.texts[0].yview())

    def _column_scrolled(self, index, first, last):
        if self._scrolling or index not in self._active_columns():
            return
        self._scrolling = True
        try:
            self._scroll.set(first, last)
            line = self.texts[index].index("@0,0")
            for other in self._active_columns():
                if other != index:
                    self.texts[other].yview(line)
        finally:
            self._scrolling = False

    @staticmethod
    def _next_line(event):
        text = event.widget
        line = int(text.index("insert").split(".")[0]) + 1
        if line > int(text.index("end-1c").split(".")[0]):
            text.insert("end-1c", "\n")
        text.tag_remove("sel", "1.0", "end")
        text.mark_set("insert", f"{line}.0")
        text.see("insert")
        return "break"

    @staticmethod
    def _select_column(event):
        event.widget.tag_add("sel", "1.0", "end-1c")
        return "break"

    def paste_column(self, index):
        """Pega una columna desde la fila del cursor, conservando las filas vacías."""
        try:
            values = parse_column(self.clipboard_get(), PASTE_COLUMNS[index][3])
        except SeveralColumns as exc:
            messagebox.showwarning("Pega una columna", str(exc))
            return "break"
        except (tk.TclError, ValueError, csv.Error) as exc:
            messagebox.showwarning("No se pudo pegar", f"Copia la columna desde Excel y vuelve a pegarla.\n{exc}")
            return "break"
        if not values:
            return "break"
        text = self.texts[index]
        existing = text.get("1.0", "end-1c").split("\n")
        selection = text.tag_ranges("sel")
        whole_column = selection and str(selection[0]) == "1.0" and str(selection[-1]) == text.index("end-1c")
        start = int(text.index(selection[0] if selection else "insert").split(".")[0])
        last = start + len(values) - 1
        text.replace(f"{start}.0", "end-1c" if whole_column else f"{min(last, len(existing))}.end", "\n".join(values))
        text.tag_remove("sel", "1.0", "end")
        text.mark_set("insert", f"{last}.end")
        if index == 0:
            self._fill_first_range([row for row in range(start - 1, last)
                                    if row >= len(existing) or not existing[row].strip()])
        self.check_pasted()
        text.see("insert")
        return "break"

    def _fill_first_range(self, rows=None):
        """Propone el rango 1 a 1000 en los productos que todavía no tienen rango."""
        codes, initial, final = (text.get("1.0", "end-1c").split("\n") for text in self.texts[:3])
        if rows is None:
            if any(value.strip() for value in initial + final):
                return
            rows = range(len(codes))
        for column in (initial, final):
            column.extend([""] * (len(codes) - len(column)))
        pending = [row for row in rows if codes[row].strip() and not initial[row].strip() and not final[row].strip()]
        if not pending:
            return
        for row in pending:
            initial[row], final[row] = "1", "1000"
        for text, column in zip(self.texts[1:3], (initial, final)):
            cursor = text.index("insert")
            text.replace("1.0", "end-1c", "\n".join(column))
            text.mark_set("insert", cursor)

    def _text_modified(self, event):
        if event.widget.edit_modified():
            event.widget.edit_modified(False)
            self.check_pasted()

    def pasted_rows(self):
        """Filas con algún dato, junto a su número de línea."""
        active = self._active_columns()
        columns = [text_lines(text) if index in active else [] for index, text in enumerate(self.texts)]
        rows = []
        for line in range(max(map(len, columns))):
            values = [column[line].strip() if line < len(column) else "" for column in columns]
            if any(values):
                rows.append((line + 1, values))
        return rows

    def check_pasted(self) -> bool:
        """Marca los errores de lo pegado y habilita la revisión solo si todo está bien."""
        self._level_columns()
        rows = self.pasted_rows()
        errors, first_error = [], ""
        for line, values in rows:
            for column, detail in preparar_fila_precio(values, self.second_range.get())[1].items():
                errors.append((column, line))
                first_error = first_error or f"Fila {line}: {detail}."
        show_errors(self.texts, errors)
        valid = bool(rows) and not errors
        text = "Listo para comprobar en el listado." if valid else (
            first_error or "Completa una barra, su rango y su precio por fila.")
        self.lbl_pegado.config(text=f"{'PRÁCTICA · ' if self.practice else ''}{len(rows)} producto(s) · {text}",
                               style="Success.TLabel" if valid else "Warning.TLabel" if rows else "Muted.TLabel")
        self.btn_revisar.config(state="normal" if valid and self.ready else "disabled")
        return valid

    def _level_columns(self):
        """Iguala el alto de las columnas para que una más corta no se corra al desplazar."""
        active = [self.texts[index] for index in self._active_columns()]
        heights = [text.get("1.0", "end-1c").count("\n") for text in active]
        for text, height in zip(active, heights):
            if height < max(heights):
                cursor = text.index("insert")
                text.insert("end-1c", "\n" * (max(heights) - height))
                text.mark_set("insert", cursor)
                text.edit_modified(False)

    def clear_pasted(self):
        self.load_rows([[""] * len(self._active_columns())])

    def load_rows(self, rows, practice=False):
        """Reemplaza lo pegado. Cada fila tiene 4 valores, o 7 con el segundo rango."""
        width = max(map(len, rows))
        if width not in (4, 7):
            raise ValueError("La tabla debe tener 4 o 7 columnas.")
        self.practice = practice
        self.second_range.set(width == 7)
        for index, text in enumerate(self.texts):
            text.delete("1.0", "end")
            text.insert("1.0", "\n".join(row[index] if index < len(row) else "" for row in rows))
            text.mark_set("insert", "1.0")
        self._show_second_range()

    def load_example(self):
        if not self.products:
            messagebox.showinfo("Espera al listado", "Primero deja que termine de cargarse el listado.")
            return
        if any(text.get("1.0", "end-1c").strip() for text in self.texts) and not messagebox.askyesno(
                "Probar ejemplo", "¿Reemplazar los datos pegados por precios de práctica?"):
            return
        available = (barra for barra, articles in self.products.items()
                     if not normalize_text(articles[0][1]).startswith("no disponible"))
        prices = ["1", "1", "590", "2", "3", "450"] if self.second_range.get() else ["1", "1000", "1290"]
        self.load_rows([[barra, *prices] for barra, _ in zip(available, range(2))], practice=True)

    # ---- Paso 3: revisar y exportar ----
    def _build_review_step(self, step):
        ttk.Label(step, text="Revisa los artículos y genera el archivo", style="Section.TLabel").pack(anchor="w")
        ttk.Label(step, text="Comprueba el artículo y el precio nuevo que ingresaste.\n"
                             "Las filas rojas no están en el listado de artículos. Guarda el Excel e impórtalo en Tivendo.",
                  style="Muted.TLabel").pack(anchor="w", pady=(3, 0))
        self.lbl_rangos_fuente = ttk.Label(step, text=rangos_guardados_para_revision(None)[1], style="Muted.TLabel",
                                           wraplength=1000)
        self.lbl_rangos_fuente.pack(anchor="w", pady=(4, 0))

        filters = ttk.Frame(step)
        filters.pack(fill="x", pady=(4, 6))
        ttk.Label(filters, text="Filtro rápido:").pack(side="left")
        self.var_filter = tk.StringVar(self)
        entry = ttk.Entry(filters, width=24, textvariable=self.var_filter)
        entry.pack(side="left", padx=6)
        ttk.Button(filters, text="Aplicar filtro", command=self.fill_review).pack(side="left", padx=(0, 6))
        ttk.Button(filters, text="Limpiar filtro", command=self.clear_filter).pack(side="left")
        self.var_opciones = tk.BooleanVar(self, False)
        ttk.Checkbutton(filters, text="Opciones de rangos", variable=self.var_opciones,
                        command=self.toggle_options).pack(side="right")
        entry.bind("<KeyRelease>", lambda _event: self.fill_review())
        entry.bind("<Escape>", lambda _event: self.clear_filter())

        totals = ttk.Frame(step)
        totals.pack(fill="x", pady=(6, 6))
        self.totals = {}
        for name in ("Códigos", "Precios", "Encontrados", "No encontrados"):
            self.totals[name] = ttk.Label(totals, text=f"{name}: 0")
            self.totals[name].pack(side="left", padx=(0, 12))

        bottom = ttk.Frame(step)
        bottom.pack(side="bottom", fill="x", pady=(8, 0))
        self.lbl_info = ttk.Label(bottom, text="", foreground="#555")
        self.lbl_info.pack(side="left")
        ttk.Button(bottom, text="← Volver a pegar", command=lambda: self.show_step(2)).pack(side="right", padx=8)
        self.btn_exportar = ttk.Button(bottom, text="Guardar Excel para Tivendo", command=self.export,
                                       style="Primary.TButton")
        self.btn_exportar.pack(side="right")

        body = ttk.Frame(step)
        self.tree = ttk.Treeview(body, columns=tuple(REVIEW_COLUMNS), show="headings", height=22, selectmode="extended")
        for column, (title, width) in REVIEW_COLUMNS.items():
            name = column == "Nombre"
            self.tree.heading(column, text=title)
            self.tree.column(column, width=width, minwidth=180 if name else 80, stretch=name, anchor="w")
        self.tree.tag_configure("nofound", background=ERROR_COLOR)
        self.tree.tag_configure("stripe1", background=STRIPE_COLOR)
        CellEditor(self.tree, self._can_edit, self._save_cell)
        horizontal = ttk.Scrollbar(step, orient="horizontal", command=self.tree.xview)
        horizontal.pack(side="bottom", fill="x", pady=(2, 0))
        body.pack(side="top", fill="both", expand=True, pady=(8, 0))
        self._vertical = ttk.Scrollbar(body, orient="vertical", command=self.tree.yview)
        self._vertical.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=self._vertical.set, xscrollcommand=horizontal.set)
        self.tree.pack(side="left", fill="both", expand=True)
        self._build_options(body)

    def _build_options(self, body):
        """Panel lateral para cambiar los rangos de muchas filas a la vez."""
        self.options = ttk.Frame(body, padding=(10, 0, 0, 0))
        canvas = tk.Canvas(self.options, width=228, background=UI["background"], highlightthickness=0, borderwidth=0)
        canvas.pack(side="left", fill="y")
        scroll = ttk.Scrollbar(self.options, orient="vertical", command=canvas.yview)
        scroll.pack(side="left", fill="y")
        canvas.configure(yscrollcommand=scroll.set)
        side = ttk.Frame(canvas)
        canvas.create_window((0, 0), window=side, anchor="nw")
        side.bind("<Configure>", lambda _event: canvas.configure(scrollregion=canvas.bbox("all")))

        ttk.Checkbutton(side, text="Habilitar Rango 2 (opcional)", variable=self.second_range,
                        command=self._show_second_range).pack(anchor="w", pady=(0, 6))
        self.bulk = {}
        for number, fields, suffix in (
                (1, (("RangoInicial1", "Desde:", "1"), ("RangoFinal1", "Hasta:", "1000")),
                 ("Aplicar (selección)", "Aplicar a todas")),
                (2, (("Precio2", "Precio2:", ""), ("RangoInicial2", "Desde:", ""), ("RangoFinal2", "Hasta:", "")),
                 ("Aplicar Rango 2 (sel.)", "Aplicar Rango 2 a todas"))):
            ttk.Label(side, text=f"Rango {number} por defecto / masivo").pack(anchor="w", pady=(0, 6))
            for column, label, value in fields:
                self.bulk[column] = tk.StringVar(self, value)
                row = ttk.Frame(side)
                row.pack(anchor="w", pady=2)
                ttk.Label(row, text=label).pack(side="left")
                ttk.Entry(row, width=12, textvariable=self.bulk[column]).pack(side="left", padx=6)
            ttk.Button(side, text=suffix[0], command=lambda n=number: self.apply_range(n, self.tree.selection())).pack(
                anchor="w", pady=(6, 3))
            ttk.Button(side, text=suffix[1], command=lambda n=number: self.apply_range(n, self.tree.get_children())).pack(
                anchor="w")
            ttk.Separator(side, orient="horizontal").pack(fill="x", pady=10)
        ttk.Label(side, text="Sugerencias").pack(anchor="w")
        ttk.Label(side, text="- Precio x kilo: usar 0,001 a 1000", foreground="#555").pack(anchor="w")
        self.export_only_valid = tk.BooleanVar(self, True)
        ttk.Checkbutton(side, text="Exportar solo válidas (encontradas)", variable=self.export_only_valid).pack(
            anchor="w", pady=(10, 0))

    def toggle_options(self):
        if self.var_opciones.get():
            self.options.pack(side="right", fill="y", before=self._vertical)
        else:
            self.options.pack_forget()

    def review(self):
        """Cruza lo pegado con el listado y muestra la revisión."""
        if self.products is None:
            messagebox.showwarning("Listado requerido", "Primero selecciona el Listado de artículos.")
            return
        if not self.check_pasted():
            messagebox.showwarning("Revisa las filas", "Corrige las celdas marcadas: barra, rango y precio "
                                                       "deben corresponder a la misma fila.")
            return
        self.rows = []
        for _line, values in self.pasted_rows():
            prices, _errors = preparar_fila_precio(values, self.second_range.get())
            for code, name in self.products.get(prices["CodigoBarraInterno"], [("", "")]):
                self.rows.append({**prices, "Código": code, "Nombre": name, "RangoExistente": resumen_rango_venta(
                    self.ranges.get(normalize_code(code), {}))})
        self.var_filter.set("")
        self.fill_review()
        self.show_step(3)

    def fill_review(self):
        """Muestra las filas que cumplen el filtro. El id de cada una es su posición en `rows`."""
        term = normalize_text(self.var_filter.get())
        shown = [(index, row) for index, row in enumerate(self.rows) if not term or any(
            term in normalize_text(row[column]) for column in ("Código", "Nombre", "CodigoBarraInterno"))]
        self.tree.delete(*self.tree.get_children())
        for position, (index, row) in enumerate(shown):
            tag = "nofound" if not row["Código"] else f"stripe{position % 2}"
            self.tree.insert("", "end", iid=str(index), tags=(tag,), values=[row[column] for column in REVIEW_COLUMNS])
        total = len(shown)
        missing = sum(not row["Código"] for _index, row in shown)
        for name, count, color in (("Códigos", total, ""), ("Precios", total, "#0a0"),
                                   ("Encontrados", total - missing, "#0a0"),
                                   ("No encontrados", missing, "#c00" if missing else "#333")):
            self.totals[name].config(text=f"{name}: {count}", foreground=color)
        self.lbl_info.config(text="PRÁCTICA · No se exporta" if self.practice
                             else f"{total} fila(s) · {missing} sin encontrar")
        self.btn_exportar.config(state="disabled" if self.practice else "normal")

    def clear_filter(self):
        self.var_filter.set("")
        self.fill_review()

    def _can_edit(self, column) -> bool:
        return column in ("RangoInicial1", "RangoFinal1", "Precio1") or (
            self.second_range.get() and column in SECOND_RANGE)

    def _save_cell(self, item, column, value):
        value = value.strip()
        self._set_cell(item, column, clean_price(value) if column.startswith("Precio") else value)

    def _set_cell(self, item, column, value):
        # Se guarda también en `rows` para no perder el cambio al filtrar.
        self.rows[int(item)][column] = value
        self.tree.set(item, column, value)

    def apply_range(self, number, items):
        if number == 2 and not self.second_range.get():
            messagebox.showinfo("Rango 2", "Primero habilita Rango 2.")
            return
        values = {column: variable.get().strip() for column, variable in self.bulk.items() if column.endswith(str(number))}
        if number == 2:
            values["Precio2"] = clean_price(values["Precio2"])
            if not values["Precio2"]:
                del values["Precio2"]  # Sin precio escrito, cada fila conserva el suyo.
        for item in items:
            for column, value in values.items():
                self._set_cell(item, column, value)

    def export(self):
        """Guarda las filas con las 7 columnas que importa Tivendo.

        Si un filtro oculta filas, pregunta antes si se exportan todas o solo las visibles.
        """
        if self.practice:
            messagebox.showinfo("Modo práctica", "Vuelve a pegar, limpia el ejemplo y usa tus precios reales para guardar el Excel.")
            return
        visible, total = len(self.tree.get_children()), len(self.rows)
        if visible < total:
            choice = ask_choice(
                self.winfo_toplevel(), "Hay un filtro puesto",
                f"El filtro «{self.var_filter.get().strip()}» deja a la vista {visible} de {total} filas.\n\n"
                "¿Qué filas quieres guardar en el Excel para Tivendo?",
                (("Exportar todas", "todas", True), ("Solo las visibles", "visibles", visible > 0)),
                recommended="todas")
            if choice is None:
                return
            if choice == "todas":
                self.clear_filter()  # Así también se ven las filas que haya que corregir.
        rows = [self.rows[int(item)] for item in self.tree.get_children()]
        if not rows:
            messagebox.showwarning("Sin datos", "No hay filas para exportar.")
            return
        only_valid = self.export_only_valid.get()
        if only_valid:
            rows = [row for row in rows if row["Código"]]
            if not rows:
                messagebox.showwarning("Sin válidas", "No hay filas válidas para exportar.")
                return
        output = []
        for line, row in enumerate(rows, 1):
            # Se valida de nuevo porque la tabla se puede editar. Un segundo rango
            # desactivado no se exporta, aunque conserve sus datos por si se reactiva.
            checked, errors = preparar_fila_precio([row[column] for column in COLUMNAS_TIVENDO], self.second_range.get())
            if not only_valid:
                errors.pop(0, None)  # El usuario pidió incluir artículos sin código.
            if errors:
                messagebox.showwarning("Revisa los rangos y precios",
                                       f"Fila {line}: {next(iter(errors.values()))}.\nCorrígela antes de guardar.")
                return
            output.append({**checked, "Código": row["Código"]})
        path = filedialog.asksaveasfilename(title="Guardar archivo para importar", defaultextension=".xlsx",
                                            filetypes=[("Excel", "*.xlsx")])
        if not path:
            return
        try:
            pd.DataFrame(output, columns=COLUMNAS_TIVENDO).to_excel(path, index=False, sheet_name="Precios",
                                                                    engine="openpyxl")
        except Exception as exc:
            messagebox.showerror("Error al guardar", f"No se pudo escribir el Excel.\n{exc}")
            return
        messagebox.showinfo("Excel listo para importar",
                            f"Se guardaron {len(output)} cambios en:\n{path}\n\n"
                            "Siguiente: importa este Excel en los cambios masivos de precios de Tivendo.")
