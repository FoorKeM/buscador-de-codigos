"""Asistente de ingreso masivo de artículos."""
import csv
import re
import tkinter as tk
import tkinter.font as tkfont
from tkinter import filedialog, messagebox, ttk

import pandas as pd

from .. import config, storage
from ..articles import (COLUMNAS_INGRESO, calcular_secuencia_articulos, codigos_reservados, crear_fila_articulo,
                        siguiente_codigo_libre)
from ..pasted import parse_table
from ..sources import load as load_source
from ..text import normalize_code, only_digits
from .theme import ERROR_COLOR, STRIPE_COLOR
from .widgets import (CellEditor, WizardView, center_over, filter_combobox, open_dialog, paste_text_column,
                      show_errors, text_lines)

_CODE = re.compile(r"A[0-9]{6}")
_PRICE = re.compile(r"[\d$.,\s]+")
_HEADINGS = {"Código barra interno": "Barra interna", "Código barra externo": "Barra externa", "Id Categoría": "Categoría"}
_MAIN_COLUMNS = ("Código", "Nombre", "Precio", "Código barra interno", "Código barra externo")
_HELP = (
    ("1. Confirmar listado", "Actualiza el listado de Tivendo y revisa la fecha. Se continúa después del mayor A + 6 números activo, excluyendo NO DISPONIBLE. La categoría es opcional y queda vacía."),
    ("2. Pegar artículos", "Copia de Excel nombre, precio y barra interna. La cuarta columna, código de proveedor, es opcional. Usa Pegar tabla de Excel o pega las columnas por separado. El ejemplo es para practicar y no se exporta."),
    ("3. Revisar y guardar", "Corrige con doble clic y guarda el Excel. Después impórtalo en el ingreso masivo de Tivendo. Guardarlo aquí todavía no crea artículos. Se necesitan al menos dos filas."),
)


class ArticleCreationView(WizardView):
    STEPS = ("Confirmar listado", "Pegar artículos", "Revisar y guardar")

    def __init__(self, master, articles_path, on_home):
        super().__init__(master, "Ingreso masivo de artículos", on_home)
        master.title(f"Tivendo - Ingreso Masivo de Artículos ({config.APP_VERSION})")
        self.catalog = None
        self.reserved = set()      # códigos ya usados en Tivendo
        self.replace_code = ""     # código existente que el usuario aceptó reemplazar
        self.rows = []             # filas del Excel de salida
        self.practice = False
        self.categories = {name: key for key, name in storage.load_empresas().items()}
        self._build_list_step(self.steps[0])
        self._build_paste_step(self.steps[1])
        self._build_review_step(self.steps[2])
        self.show_step(1)
        if articles_path is not None:
            self.load_articles(articles_path)
        else:
            self.lbl_estado.config(text="Todavía no hay un listado cargado")
            self.lbl_ultimo.config(text="Pulsa Actualizar listado y último código para comenzar.",
                                   style="Card.Warning.TLabel")

    @staticmethod
    def _step_heading(step, title, text):
        ttk.Label(step, text=title, style="Section.TLabel", wraplength=1150, justify="left").pack(
            fill="x", padx=10, pady=(10, 5))
        ttk.Label(step, text=text, style="Muted.TLabel").pack(anchor="w", padx=10)

    # ---- Paso 1: listado y numeración ----
    def _build_list_step(self, step):
        self._step_heading(step, "Primero confirma desde qué artículo continuar",
                           "Prepararás un Excel para importar en Tivendo. Aquí todavía no se crean artículos.")
        box = ttk.Frame(step, style="Card.TFrame", padding=12)
        box.pack(fill="x", padx=10, pady=(12, 8))
        box.columnconfigure(0, weight=1)
        self.lbl_estado = ttk.Label(box, text="Comprobando listado…", style="Card.Section.TLabel")
        self.lbl_estado.grid(row=0, column=0, sticky="w")
        self.btn_actualizar = ttk.Button(box, text="Actualizar listado y último código", style="Primary.TButton",
                                         command=self.update_articles)
        self.btn_actualizar.grid(row=0, column=1, sticky="e", padx=(10, 0))
        self.lbl_archivo = ttk.Label(box, text="", style="Card.Muted.TLabel", wraplength=850)
        self.lbl_archivo.grid(row=1, column=0, columnspan=2, sticky="w", pady=(5, 0))
        self.lbl_fecha = ttk.Label(box, text="", style="Card.Muted.TLabel")
        self.lbl_fecha.grid(row=2, column=0, columnspan=2, sticky="w", pady=(3, 0))
        self.lbl_ultimo = ttk.Label(box, text="", style="Card.Success.TLabel", wraplength=850)
        self.lbl_ultimo.grid(row=3, column=0, columnspan=2, sticky="w", pady=(8, 0))
        ttk.Label(box, text="Mismo listado que en Inicio. Esta actualización descarga solo artículos.",
                  style="Card.Muted.TLabel").grid(row=4, column=0, columnspan=2, sticky="w", pady=(5, 0))

        form = ttk.LabelFrame(step, text="Numeración y categoría")
        form.pack(fill="x", padx=10, pady=5)
        form.columnconfigure(1, weight=1)
        self.var_codigo = tk.StringVar(self)
        self.var_manual = tk.BooleanVar(self, False)
        ttk.Label(form, text="Empezar desde:").grid(row=0, column=0, padx=5, pady=5, sticky="e")
        self.entry_codigo = ttk.Entry(form, textvariable=self.var_codigo, width=15, state="readonly")
        self.entry_codigo.grid(row=0, column=1, padx=5, pady=5, sticky="w")
        ttk.Checkbutton(form, text="Cambiar código manualmente", variable=self.var_manual,
                        command=self.toggle_manual_code).grid(row=0, column=2, columnspan=2, padx=8, pady=5, sticky="w")
        ttk.Label(form, text="Se continúa después del mayor A + 6 números activo; no se rellenan huecos antiguos.",
                  style="Muted.TLabel").grid(row=1, column=0, columnspan=4, padx=8, pady=(0, 8), sticky="w")

        names = sorted(self.categories)
        self.var_categoria = tk.StringVar(self)
        ttk.Label(form, text="Categoría / proveedor (opcional):").grid(row=2, column=0, padx=5, pady=5, sticky="e")
        self.combo_categoria = ttk.Combobox(form, textvariable=self.var_categoria, values=["", *names],
                                            state="readonly", width=35)
        self.combo_categoria.grid(row=2, column=1, padx=5, pady=5, sticky="w")
        ttk.Button(form, text="Dejar sin categoría", command=lambda: self.var_categoria.set("")).grid(
            row=2, column=2, columnspan=2, padx=8, pady=5, sticky="w")
        ttk.Label(form, text="Buscar categoría:").grid(row=3, column=0, padx=5, pady=5, sticky="e")
        self.var_buscar_categoria = tk.StringVar(self)
        search = ttk.Entry(form, textvariable=self.var_buscar_categoria, width=20)
        search.grid(row=3, column=1, padx=5, pady=5, sticky="w")
        search.bind("<KeyRelease>", lambda _event: self.filter_categories())
        ttk.Button(form, text="Ver instrucciones", command=self.show_help).grid(row=3, column=2, padx=8, pady=5, sticky="w")

        nav = ttk.Frame(step)
        nav.pack(side="bottom", fill="x", padx=10, pady=10)
        ttk.Button(nav, text="← Anterior", state="disabled").pack(side="left")
        self.btn_paso2 = ttk.Button(nav, text="Continuar: pegar artículos →", command=self.go_to_paste,
                                    style="Primary.TButton", state="disabled")
        self.btn_paso2.pack(side="right")
        self.var_codigo.trace_add("write", lambda *_: self._refresh_buttons())

    def filter_categories(self):
        filter_combobox(self.var_buscar_categoria.get().strip().lower(), sorted(self.categories),
                        self.combo_categoria, self.var_categoria)

    def prepare_articles(self, path):
        """Se ejecuta en segundo plano: no toca la interfaz."""
        catalog = load_source("articulos", path)
        return catalog, codigos_reservados(catalog), calcular_secuencia_articulos(catalog)

    def articles_loading(self, path):
        self.btn_actualizar.config(state="disabled")
        self._refresh_buttons()

    def articles_ready(self, path, result):
        self.catalog, self.reserved, self.sequence = result
        self.replace_code = ""
        self.btn_actualizar.config(state="normal")
        self.lbl_estado.config(text=f"Listado comprobado · {len(self.catalog):,} artículos")
        self.lbl_archivo.config(text=f"Archivo: {path.name}")
        self.lbl_fecha.config(text=f"Última descarga del listado: {storage.source_date('articulos', path)}")
        if self.sequence["siguiente"]:
            text = (f"Último válido: {self.sequence['ultimo']} · {self.sequence['nombre']}\n"
                    f"Siguiente para crear: {self.sequence['siguiente']}")
        else:
            text = ("No se encontró una secuencia activa A + 6 números con espacio para continuar."
                    if self.sequence["estado_disponible"]
                    else "No se puede proponer un código: falta la columna Activo/Estado.")
            text += " Actualiza el listado o revisa el código manualmente."
        self.lbl_ultimo.config(text=text, style="Card.Success.TLabel" if self.sequence["siguiente"]
                               else "Card.Warning.TLabel")
        if not self.var_manual.get():
            self.var_codigo.set(self.sequence["siguiente"])
        self._refresh_buttons()

    def articles_failed(self, error):
        self.btn_actualizar.config(state="normal")
        self.lbl_estado.config(text="No se pudo comprobar el listado")
        self.lbl_ultimo.config(text=str(error), style="Card.Warning.TLabel")
        self._refresh_buttons()

    def update_articles(self):
        """Descarga un listado nuevo; si termina bien, se empieza de nuevo con su numeración."""
        def updated(path):
            self.var_manual.set(False)
            self.entry_codigo.config(state="readonly")
            self.rows = []
            self.fill_review()
            self.load_articles(path)

        self.master.update_articles(updated)

    def toggle_manual_code(self):
        manual = self.var_manual.get()
        self.entry_codigo.config(state="normal" if manual else "readonly")
        if not manual and self.catalog is not None:
            self.var_codigo.set(self.sequence["siguiente"])
        self._refresh_buttons()

    def _refresh_buttons(self):
        ready = self.catalog is not None and not self.articles_busy
        valid = _CODE.fullmatch(self.var_codigo.get().strip().upper()) is not None
        self.btn_paso2.config(state="normal" if ready and valid else "disabled")

    def go_to_paste(self):
        if self.catalog is None or self.articles_busy:
            messagebox.showwarning("Listado pendiente", "Espera a que termine la comprobación o actualiza el listado.")
            return
        code = self.var_codigo.get().strip().upper()
        if not _CODE.fullmatch(code):
            messagebox.showwarning("Revisa el código", "Usa A seguida de 6 números, por ejemplo A022767.")
            return
        if code in self.reserved and code != self.replace_code:
            following = siguiente_codigo_libre(code, self.reserved)
            decision = self.ask_existing_code(code, following)
            if decision == "cancelar":
                return
            if decision == "siguiente":
                code = following
            else:
                self.replace_code = code
        self.var_codigo.set(code)
        self.show_step(2)

    def ask_existing_code(self, code, following) -> str:
        """El código inicial ya existe: devuelve «cancelar», «reemplazar» o «siguiente»."""
        dialog = open_dialog(self.winfo_toplevel(), "Código ya existente")
        existing = self.catalog[self.catalog["codigo"].map(normalize_code) == code].iloc[0]
        ttk.Label(dialog, justify="left", wraplength=600, text=(
            f"El código identificador '{code}' YA existe en el catálogo cargado.\n\n"
            "Artículo actual en Tivendo (vista previa catálogo):\n"
            f"{existing['nombre']} (Precio: {existing['precio']})\n\n"
            "Si usas este código en el archivo de ingreso masivo, Tivendo REEMPLAZARÁ ese artículo por el nuevo.\n\n"
            "Selecciona una opción:")).pack(padx=15, pady=15)
        decision = "cancelar"

        def choose(value):
            nonlocal decision
            decision = value
            dialog.destroy()

        buttons = ttk.Frame(dialog)
        buttons.pack(pady=10)
        options = [("Cancelar", "cancelar"), ("Reemplazar datos", "reemplazar")]
        if following:
            options.append((f"Continuar con {following}", "siguiente"))
        for text, value in options:
            ttk.Button(buttons, text=text, command=lambda value=value: choose(value)).pack(side="left", padx=5)
        center_over(dialog, self.winfo_toplevel())
        dialog.wait_window()
        return decision

    def show_help(self):
        dialog = open_dialog(self.winfo_toplevel(), "Guía de ingreso masivo")
        body = ttk.Frame(dialog, padding=20)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="Cómo preparar el ingreso masivo", style="Title.TLabel").pack(anchor="w")
        ttk.Label(body, text="Sigue los tres pasos antes de guardar el archivo.", style="Muted.TLabel").pack(
            anchor="w", pady=(3, 12))
        for title, detail in _HELP:
            ttk.Label(body, text=title, style="Section.TLabel").pack(anchor="w", pady=(4, 0))
            ttk.Label(body, text=detail, style="Muted.TLabel", wraplength=650, justify="left").pack(
                anchor="w", pady=(2, 10))
        ttk.Button(body, text="Cerrar", command=dialog.destroy, style="Primary.TButton").pack(anchor="e")
        center_over(dialog, self.winfo_toplevel())

    # ---- Paso 2: pegar artículos ----
    def _build_paste_step(self, step):
        self._step_heading(step, "Pega los datos de los artículos",
                           "Una fila por artículo. Copia desde Excel: nombre, precio, barra interna y, si lo tienes, "
                           "código de proveedor.")
        tools = ttk.Frame(step)
        tools.pack(fill="x", padx=10, pady=(8, 0))
        ttk.Button(tools, text="Pegar tabla de Excel", command=self.paste_table, style="Primary.TButton").pack(side="left")
        ttk.Button(tools, text="Probar con un ejemplo", command=self.load_example).pack(side="left", padx=8)
        ttk.Label(tools, text="También puedes pegar cada columna por separado.", style="Muted.TLabel").pack(
            side="left", padx=4)

        nav = ttk.Frame(step)
        nav.pack(side="bottom", fill="x", padx=10, pady=10)
        ttk.Button(nav, text="← Anterior", command=lambda: self.show_step(1)).pack(side="left")
        self.btn_revisar = ttk.Button(nav, text="Comprobar y revisar artículos →", command=self.review,
                                      style="Primary.TButton", state="disabled")
        self.btn_revisar.pack(side="right")
        status = ttk.Frame(step)
        status.pack(side="bottom", fill="x", padx=10, pady=5)
        self.lbl_pegado = ttk.Label(status, text="Pega los datos para comprobarlos aquí.", style="Muted.TLabel",
                                    wraplength=700)
        self.lbl_pegado.pack(side="left")
        ttk.Button(status, text="Limpiar todo", command=lambda: self.load_rows([])).pack(side="right", padx=5)

        area = ttk.LabelFrame(step, text="Ingreso masivo (uno por línea en cada columna)")
        area.pack(side="top", fill="both", expand=True, padx=10, pady=5)
        area.rowconfigure(0, weight=1)
        self.texts = []
        for index, (title, weight) in enumerate((("1. Nombre *", 3), ("2. Precio *", 1), ("3. Barra interna *", 1),
                                                 ("4. Cód. proveedor (opcional)", 1))):
            column = ttk.Frame(area)
            column.grid(row=0, column=index, sticky="nsew", padx=5, pady=5)
            area.columnconfigure(index, weight=weight)
            text = paste_text_column(column, title)
            text.bind("<<Modified>>", self._text_modified)
            self.texts.append(text)
        for keys in ("<Control-v>", "<Control-V>"):
            self.texts[0].bind(keys, self._paste_in_name)

    def _text_modified(self, event):
        if event.widget.edit_modified():
            event.widget.edit_modified(False)
            self.check_pasted()

    def pasted_rows(self):
        """Filas con algún dato (nombre, precio, barra, código de proveedor), junto a su número de línea."""
        columns = list(map(text_lines, self.texts))
        rows = []
        for line in range(max(map(len, columns))):
            values = [column[line].strip() if line < len(column) else "" for column in columns]
            if any(values):
                rows.append((line + 1, values))
        return rows

    def check_pasted(self) -> bool:
        """Marca los datos que faltan y habilita la revisión solo si todo está completo."""
        rows = self.pasted_rows()
        errors = []
        for line, (name, price, barcode, _supplier) in rows:
            if not name:
                errors.append((0, line))
            if not (_PRICE.fullmatch(price) and only_digits(price)):
                errors.append((1, line))
            if not barcode:
                errors.append((2, line))
        show_errors(self.texts, errors)
        if errors:
            column, line = errors[0]
            text = f"{len(rows)} artículo(s) · Revisa fila {line}: {('nombre', 'precio', 'barra interna')[column]}"
            text += f" y {len(errors) - 1} dato(s) más." if len(errors) > 1 else "."
            style = "Warning.TLabel"
        elif rows:
            text = f"{'PRÁCTICA · ' if self.practice else ''}{len(rows)} artículo(s) · Datos completos para revisar."
            style = "Success.TLabel"
        else:
            text, style = "Pega los datos. Los campos con * son obligatorios.", "Muted.TLabel"
        valid = bool(rows) and not errors
        self.lbl_pegado.config(text=text, style=style)
        self.btn_revisar.config(state="normal" if valid else "disabled")
        return valid

    def load_rows(self, rows, practice=False):
        self.practice = practice
        for column, text in enumerate(self.texts):
            text.delete("1.0", "end")
            text.insert("1.0", "\n".join(row[column] for row in rows))
        self.check_pasted()

    def _can_replace(self, title, question) -> bool:
        return not self.pasted_rows() or messagebox.askyesno(title, question)

    def _paste_in_name(self, _event):
        """Pegar una tabla completa en la columna del nombre la reparte en las cuatro."""
        try:
            if "\t" in self.clipboard_get():
                self.paste_table()
                return "break"
        except tk.TclError:
            pass

    def paste_table(self):
        try:
            rows = parse_table(self.clipboard_get(), 4, {"nombre", "nombre del articulo"})
        except (ValueError, tk.TclError, csv.Error) as exc:
            messagebox.showwarning("Cómo pegar desde Excel", f"{exc}\n\nOrden: Nombre | Precio | Barra interna | "
                                                             "Código de proveedor (opcional).")
            return
        if self._can_replace("Reemplazar datos pegados", "¿Reemplazar las columnas actuales con la tabla que copiaste?"):
            self.load_rows(rows)

    def load_example(self):
        if self._can_replace("Probar ejemplo", "¿Reemplazar los datos pegados por dos artículos de práctica?"):
            self.load_rows([["GALLETAS DE EJEMPLO 100 G", "1290", "7800000000001", "GAL001"],
                            ["JUGO DE EJEMPLO 1 L", "1890", "7800000000002", "JUG002"]], practice=True)

    # ---- Paso 3: revisar y guardar ----
    def _build_review_step(self, step):
        self._step_heading(step, "Revisa los artículos y genera el Excel",
                           "Haz doble clic para corregir. Al guardar obtendrás un Excel: después debes importarlo en Tivendo.")
        self.lbl_resumen = ttk.Label(step, text="", style="Success.TLabel", wraplength=900)
        self.lbl_resumen.pack(anchor="w", padx=10, pady=(6, 0))
        output = ttk.LabelFrame(step, text="Configuración del archivo de salida")
        output.pack(fill="x", padx=10, pady=5)
        ttk.Label(output, text="Nombre archivo salida:").grid(row=0, column=0, padx=5, pady=5, sticky="e")
        self.var_archivo = tk.StringVar(self, "ingreso_masivo_articulos.xlsx")
        ttk.Entry(output, textvariable=self.var_archivo, width=40).grid(row=0, column=1, padx=5, pady=5, sticky="w")
        self.btn_generar = ttk.Button(output, text="Guardar Excel para Tivendo", command=self.export,
                                      style="Primary.TButton")
        self.btn_generar.grid(row=0, column=2, padx=10, pady=5, sticky="w")
        self.var_ver_todos = tk.BooleanVar(self, False)
        ttk.Checkbutton(output, text="Ver todos los campos del Excel", variable=self.var_ver_todos,
                        command=self.toggle_columns).grid(row=1, column=0, columnspan=3, padx=8, pady=(0, 5), sticky="w")

        nav = ttk.Frame(step)
        nav.pack(side="bottom", fill="x", padx=10, pady=10)
        ttk.Button(nav, text="← Anterior", command=self.go_to_paste).pack(side="left")
        area = ttk.LabelFrame(step, text="Vista previa archivo de ingreso masivo")
        area.pack(side="top", fill="both", expand=True, padx=10, pady=5)
        area.rowconfigure(0, weight=1)
        area.columnconfigure(0, weight=1)
        self.tree = ttk.Treeview(area, columns=COLUMNAS_INGRESO, show="headings")
        self.tree.grid(row=0, column=0, sticky="nsew")
        vertical = ttk.Scrollbar(area, orient="vertical", command=self.tree.yview)
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal = ttk.Scrollbar(area, orient="horizontal", command=self.tree.xview)
        horizontal.grid(row=1, column=0, sticky="ew")
        self.tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        for column in COLUMNAS_INGRESO:
            self.tree.heading(column, text=_HEADINGS.get(column, column))
        self.tree.tag_configure("fila_par", background=STRIPE_COLOR)
        self.tree.tag_configure("error_fila", background=ERROR_COLOR)
        CellEditor(self.tree, lambda column: column != "Código", self._save_cell)
        self.toggle_columns()
        self.fill_review()

    def toggle_columns(self):
        self.tree.configure(displaycolumns="#all" if self.var_ver_todos.get() else _MAIN_COLUMNS)

    def review(self):
        """Asigna los códigos, arma las filas del Excel y muestra la revisión."""
        if not self.check_pasted():
            messagebox.showwarning("Revisa las columnas", "Completa los datos marcados antes de continuar.")
            return
        code = self.var_codigo.get().strip().upper()
        category = self.categories.get(self.var_categoria.get(), "")
        rows = []
        for _line, (name, price, barcode, supplier_code) in self.pasted_rows():
            if not code:
                messagebox.showwarning("Código fuera de secuencia", "No quedan códigos A + 6 números para todos los "
                                       "artículos. Revisa el código inicial y la cantidad de artículos.")
                return
            rows.append(crear_fila_articulo(code, name, int(only_digits(price)), barcode, supplier_code, category))
            code = siguiente_codigo_libre(code, self.reserved)
        self.rows = rows
        self.fill_review()
        self.show_step(3)

    def _errors(self) -> set:
        """Posición de las filas que Tivendo rechazaría."""
        return {index for index, row in enumerate(self.rows)
                if not str(row["Nombre"]).strip() or not str(row["Código barra interno"]).strip()
                or not re.fullmatch(r"[0-9]+", str(row["Precio"]).strip()) or not _CODE.fullmatch(row["Código"])}

    def fill_review(self):
        total, errors = len(self.rows), self._errors()
        ready = total >= 2 and not errors and not self.practice
        if self.practice:
            text = "PRÁCTICA · No se exporta. Vuelve y pega tus datos reales."
        else:
            state = (f"{len(errors)} fila(s) por corregir" if errors else
                     "Listo para guardar" if total >= 2 else "Se necesitan al menos 2 para guardar")
            text = f"{total} artículo(s) · {state}"
        if total:
            category = self.var_categoria.get()
            text += f" · {self.rows[0]['Código']} → {self.rows[-1]['Código']}"
            text += f" · Categoría: {category}" if category else " · Sin categoría"
        self.lbl_resumen.config(text=text, style="Success.TLabel" if ready else "Warning.TLabel")
        self.btn_generar.config(state="normal" if ready else "disabled")
        self.tree.delete(*self.tree.get_children())
        for index, row in enumerate(self.rows):
            tag = "error_fila" if index in errors else "fila_impar" if index % 2 else "fila_par"
            self.tree.insert("", "end", iid=str(index), values=[row[column] for column in COLUMNAS_INGRESO], tags=(tag,))
        font = tkfont.Font(font=("Segoe UI", 10, "bold"))
        for column in COLUMNAS_INGRESO:
            longest = max([len(column), *(len(str(row[column])) for row in self.rows)])
            width = max(90, min(420, longest * 7 + 24), font.measure(self.tree.heading(column, "text")) + 24)
            self.tree.column(column, width=width, minwidth=90, stretch=column == "Nombre", anchor="w")

    def _save_cell(self, item, column, value):
        self.rows[int(item)][column] = value
        self.fill_review()

    def export(self):
        if self.practice:
            messagebox.showinfo("Modo práctica", "Vuelve a Pegar artículos, limpia el ejemplo y pega los datos reales para guardar un Excel.")
            return
        if self._errors():
            messagebox.showwarning("Revisa los datos", "Corrige las filas marcadas en rojo antes de guardar el Excel.")
            return
        if len(self.rows) < 2:
            messagebox.showwarning("Atención", "Tivendo exige un mínimo de 2 artículos para el ingreso masivo.\n\n"
                                   f"Actualmente tienes {len(self.rows)} artículos válidos en la lista.")
            return
        path = filedialog.asksaveasfilename(
            title="Guardar archivo de ingreso masivo", defaultextension=".xlsx", filetypes=[("Excel", "*.xlsx")],
            initialfile=self.var_archivo.get().strip() or "ingreso_masivo_articulos.xlsx")
        if not path:
            return
        try:
            data = pd.DataFrame(self.rows, columns=list(COLUMNAS_INGRESO))
            data["Precio"] = data["Precio"].astype(int)  # Un precio editado en la tabla llega como texto.
            data.to_excel(path, index=False, engine="openpyxl")
        except Exception as exc:
            messagebox.showerror("Error", f"No se pudo guardar el archivo.\n\nDetalle: {exc}")
            return
        messagebox.showinfo("Excel listo para importar",
                            f"Se guardaron {len(data)} artículos en:\n{path}\n\n"
                            "Siguiente: importa este Excel en el ingreso masivo de artículos de Tivendo.")
