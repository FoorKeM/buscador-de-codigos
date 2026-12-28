"""Pantalla del buscador de códigos."""
import csv
import re
import tkinter as tk
import tkinter.font as tkfont
from collections import Counter
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .. import config, storage
from ..search import MAX_RESULTS, Options, Result, looks_like_barcode, parse_codes
from ..text import fold, normalize_code, one_line
from .widgets import filter_combobox

ANY_SUPPLIER = "— Cualquiera —"

# columna: (título, ancho mínimo, ancho máximo, alineación)
COLUMNS = {
    "codigo": ("Código", 95, 220, "w"),
    "nombre": ("Nombre", 240, 760, "w"),
    "barcode_interno": ("Cód. barra interno", 145, 240, "w"),
    "barcode_externo": ("Cód. barra externo", 145, 240, "w"),
    "empresa": ("Empresa", 120, 360, "w"),
    "packs": ("Packs", 70, 105, "center"),
    "rango1": ("Rango 1", 90, 170, "center"),
    "rango2": ("Rango 2", 90, 170, "center"),
}


class SearchView(ttk.Frame):
    """Busca uno o varios códigos y permite copiar o exportar los resultados."""

    def __init__(self, master, path, catalog, ranges, on_home):
        super().__init__(master)
        master.title(f"Buscador de Códigos — MERCADO HOUSE ({config.APP_VERSION})")
        self.pack(fill="both", expand=True)
        self._on_home = on_home
        self.path, self.catalog, self.ranges = path, catalog, ranges
        self.results = []

        # El buscador usa la apariencia nativa de Windows; las demás pantallas, el tema claro.
        self._previous_theme = None
        style = ttk.Style(self)
        if "vista" in style.theme_names():
            self._previous_theme = style.theme_use()
            style.theme_use("vista")
        # Sin sangría, la casilla de cada pack queda alineada con la flecha de su artículo.
        style.configure("Acordeon.Treeview", indent=0)

        header = ttk.Frame(self, padding=(10, 10, 10, 0))
        header.pack(fill="x")
        ttk.Button(header, text="Volver al Menú", command=self.go_home).pack(side="left")
        self._build_query()
        self._build_table()
        self._build_menus()
        self._bind_shortcuts()
        self.txt_query.focus_set()

    # ---- Construcción ----
    def _build_query(self):
        content = ttk.Frame(self, padding=10)
        content.pack(fill="x")
        content.columnconfigure(0, weight=1)
        ttk.Label(content, text="Código(s) (pega varios: uno por línea o separados por coma/tab):").grid(
            row=0, column=0, sticky="w")
        area = ttk.Frame(content)
        area.grid(row=1, column=0, sticky="ew", pady=(4, 0))
        area.columnconfigure(0, weight=1)
        self.txt_query = tk.Text(area, height=5, wrap="word")
        self.txt_query.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(area, orient="vertical", command=self.txt_query.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.txt_query.configure(yscrollcommand=scroll.set)

        options = ttk.Frame(content)
        options.grid(row=2, column=0, sticky="w", pady=(6, 0))
        self.exact = tk.BooleanVar(self, True)
        self.by_barras = tk.BooleanVar(self, False)
        self.by_tivendo = tk.BooleanVar(self, False)
        self.by_packs = tk.BooleanVar(self, True)
        for index, (text, variable) in enumerate((
                ("Coincidencia exacta (código)", self.exact), ("Buscar por códigos de barra", self.by_barras),
                ("Buscar por código Tivendo", self.by_tivendo), ("Buscar código de pack", self.by_packs))):
            ttk.Checkbutton(options, text=text, variable=variable).pack(side="left", padx=(12, 0) if index else 0)

        row = ttk.Frame(content)
        row.grid(row=3, column=0, sticky="w", pady=(8, 0))
        ttk.Label(row, text="Empresa:").pack(side="left")
        ttk.Label(row, text="Buscar:").pack(side="left", padx=(8, 2))
        self.var_emp_search = tk.StringVar(self)
        entry = ttk.Entry(row, textvariable=self.var_emp_search, width=22)
        entry.pack(side="left")
        entry.bind("<KeyRelease>", self.on_emp_search)
        self.var_emp = tk.StringVar(self)
        self.cbo_emp = ttk.Combobox(row, textvariable=self.var_emp, width=40, state="readonly")
        self.cbo_emp.pack(side="left", padx=8)
        self.cbo_emp.bind("<Key>", self.on_emp_key)
        self._load_suppliers()
        buttons = ttk.Frame(row)
        buttons.pack(side="left")
        for text, command in (("Buscar por Proveedor", self.on_search),
                              ("Buscar general", lambda: self.on_search(force_general=True)),
                              ("Limpiar", self.on_clear), ("Copiar...", self.show_copy_menu)):
            ttk.Button(buttons, text=text, command=command).pack(side="left", padx=4)

    def _load_suppliers(self):
        self.empresas = storage.load_empresas()
        self.empresas_choices = [ANY_SUPPLIER] + [
            f"{name} (Id. {key})" for key, name in sorted(self.empresas.items(), key=lambda item: item[1].lower())]
        self.cbo_emp["values"] = self.empresas_choices
        self.cbo_emp.set(ANY_SUPPLIER)

    def _build_table(self):
        self.var_status = tk.StringVar(self, self.status_db_text)
        status = ttk.Label(self, textvariable=self.var_status, anchor="w", cursor="hand2")
        status.pack(side="bottom", fill="x", padx=10, pady=5)
        status.bind("<Button-1>", lambda _event: self.on_change_db())

        self.tree = ttk.Treeview(self, columns=tuple(COLUMNS), show="tree headings", selectmode="extended",
                                 style="Acordeon.Treeview")
        self.tree.column("#0", width=34, minwidth=34, stretch=False, anchor="w")
        for column, (title, minimum, _maximum, anchor) in COLUMNS.items():
            self.tree.heading(column, text=title)
            self.tree.column(column, width=minimum, minwidth=minimum, anchor=anchor, stretch=False)
        self.tree.tag_configure("dup_input", background="#FFF3CD")
        self.tree.tag_configure("pack_row", background="#F1F1FB")
        vertical = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        horizontal = ttk.Scrollbar(self, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        # La barra horizontal va debajo: superpuesta taparía la última fila.
        horizontal.pack(side="bottom", fill="x", padx=10)
        self.tree.pack(fill="both", expand=True, padx=10, pady=(8, 10))
        vertical.place(in_=self.tree, relx=1.0, rely=0, relheight=1.0, anchor="ne")
        self._reset_packs()

    def _build_menus(self):
        self._context_column = None
        self.menu = tk.Menu(self, tearoff=0)
        self.menu.add_command(label="Copiar columna seleccionada", command=self.copy_selected_context_column)
        self.menu.add_separator()
        self.menu.add_command(label="Eliminar fila(s) seleccionada(s)", command=self.remove_selected_rows)

        self.query_menu = tk.Menu(self, tearoff=0)
        self.query_menu.add_command(label="Pegar", command=lambda: self.txt_query.event_generate("<<Paste>>"))
        self.query_menu.add_command(label="Eliminar código seleccionado", command=self.delete_selected_query_code)
        self.query_menu.add_command(label="Limpiar códigos", command=lambda: self.txt_query.delete("1.0", "end"))

        self.copy_menu = tk.Menu(self, tearoff=0)
        for item in (("Códigos de barra internos", self.copy_barcodes_internos),
                     ("Códigos de barra externos", self.copy_barcodes_externos),
                     ("Nombres + código barra interno", self.copy_nombre_interno),
                     ("Nombres", self.copy_nombres), None,
                     ("NO encontrados", self.copy_not_found_inputs), None,
                     ("Copiar codigo pack", self.copy_checked_pack_barcodes)):
            if item is None:
                self.copy_menu.add_separator()
            else:
                self.copy_menu.add_command(label=item[0], command=item[1])

    def _bind_shortcuts(self):
        for button in ("<Button-2>", "<Button-3>"):
            self.tree.bind(button, self.show_context_menu)
            self.txt_query.bind(button, self.show_query_context_menu)
        self.tree.bind("<<TreeviewOpen>>", self._on_tree_open)
        self.tree.bind("<Button-1>", self._on_tree_click)
        self.tree.bind("<Control-c>", lambda _event: self.copy_selected_rows())
        self.tree.bind("<Delete>", lambda _event: self.remove_selected_rows())
        # Atajos de toda la ventana: se retiran al salir para no actuar en otras pantallas.
        window = self.winfo_toplevel()
        self._shortcuts = [(keys, window.bind(keys, lambda _event, action=action: action(), add="+")) for keys, action in (
            ("<Return>", self.on_search), ("<Control-s>", self.export_csv), ("<Control-l>", self.on_clear))]

    def destroy(self):
        window = self.winfo_toplevel()
        for keys, binding in getattr(self, "_shortcuts", ()):
            window.unbind(keys, binding)
        self._shortcuts = ()
        if self._previous_theme:
            ttk.Style(self).theme_use(self._previous_theme)
            self._previous_theme = None
        super().destroy()

    def go_home(self):
        self.destroy()
        self._on_home()

    # ---- Listado y proveedor ----
    @property
    def status_db_text(self) -> str:
        return f"BD: {self.path.name} | Listo."

    def on_change_db(self):
        """Usa otro archivo de artículos en esta búsqueda, sin cambiar el del programa."""
        prefs = storage.load_prefs()
        selected = filedialog.askopenfilename(
            title="Selecciona la base de datos (Excel/CSV)", initialdir=prefs.get("last_dir"),
            filetypes=[("Excel", "*.xlsm *.xlsx *.xls"), ("CSV", "*.csv *.gz *.zip"), ("Todos", "*.*")])
        if not selected:
            return
        path = Path(selected)
        prefs["last_dir"] = str(path.parent)
        storage.save_prefs(prefs)
        self.master.load_search_catalog(path, self._use_catalog)

    def _use_catalog(self, path, catalog, ranges):
        self.path, self.catalog, self.ranges = path, catalog, ranges
        self.on_clear()

    def on_emp_search(self, _event=None):
        filter_combobox(self.var_emp_search.get().strip().lower(), self.empresas_choices, self.cbo_emp, self.var_emp)

    def on_emp_key(self, event):
        """Navega la lista de empresas por la primera letra."""
        values = self.cbo_emp["values"]
        letter = fold(event.char)
        if not letter or not event.char.isprintable() or not values:
            return
        start = self.cbo_emp.current() + 1
        for offset in range(len(values)):
            index = (start + offset) % len(values)
            if fold(values[index].lstrip("— ")).startswith(letter):
                self.cbo_emp.current(index)
                return

    def _selected_emp_id(self) -> str:
        match = re.search(r"\(Id\.?\s*(\d+)\)", self.cbo_emp.get())
        return match.group(1) if match else ""

    def _supplier_name(self, supplier: str) -> str:
        return f"{self.empresas.get(int(supplier), '')} (Id. {supplier})" if supplier else ""

    # ---- Búsqueda ----
    def on_search(self, force_general=False):
        codes = parse_codes(self.txt_query.get("1.0", "end"))
        supplier = "" if force_general else self._selected_emp_id()
        if not codes:
            self.populate(self.catalog.first(supplier))
            return
        options = Options(self.exact.get(), self.by_barras.get(), self.by_tivendo.get(), self.by_packs.get())
        found = self.catalog.search(codes, options, supplier)
        self.populate(found.rows)
        if found.hidden:
            self._append_status(f"Hay {found.hidden} fila(s) más de los códigos muy repetidos.")
        barcode_hint = found.missing and not options.barcodes and any(map(looks_like_barcode, codes))
        if len(codes) > 1:
            if barcode_hint:
                self._append_status("Si estas buscando codigos de barra, marca 'Buscar por codigos de barra'.")
            return
        code = codes[0]
        if found.from_pack:
            self._append_status(f"'{code}' es un código de PACK: se muestran sus {len(found.rows)} artículo(s) componentes.")
        elif found.missing:
            hint = ""
            if barcode_hint:
                hint = "  Parece codigo de barra: marca 'Buscar por codigos de barra' y vuelve a buscar."
            elif similar := self.catalog.suggestions(code, supplier):
                hint = f"  ¿Quisiste decir: {', '.join(similar)}?"
            self.var_status.set(f"{self.status_db_text} | No encontrado: {code}.{hint}")

    def _append_status(self, text):
        self.var_status.set(f"{self.var_status.get()} | {text}")

    def on_clear(self):
        self.txt_query.delete("1.0", "end")
        self.cbo_emp.set(ANY_SUPPLIER)
        self.tree.delete(*self.tree.get_children())
        self._reset_packs()
        self.results = []
        self.var_status.set(self.status_db_text)

    def populate(self, rows):
        """Muestra las filas y resume el resultado en la barra de estado."""
        self.results = rows
        self.tree.delete(*self.tree.get_children())
        self._reset_packs()
        repeated = {code for code, count in Counter(row.buscado for row in rows if row.buscado).items() if count > 1}
        show_packs = self.by_packs.get()
        for row in rows:
            tags = ("dup_input",) if row.buscado in repeated else ()
            if not row.encontrado:
                self.tree.insert("", "end", values=(row.codigo, row.nombre) + ("",) * 6, tags=tags)
                continue
            code = row.identificador or row.codigo
            packs = self.catalog.packs_for(code) if show_packs else []
            pack_text = f"🟢 Si ({len(packs)})" if packs else "No" if show_packs else ""
            ranges = self.ranges.get(normalize_code(code), {})
            item = self.tree.insert("", "end", tags=tags, values=(
                row.codigo, row.nombre, row.barcode_interno, row.barcode_externo, self._supplier_name(row.empresa_id),
                pack_text, ranges.get("rango1", ""), ranges.get("rango2", "")))
            if packs:
                # Un hijo vacío hace visible la flecha; los packs se agregan al abrirla.
                self._pending_packs[item] = packs
                self.tree.insert(item, "end")
        self._autosize_columns()

        missing = sum(not row.encontrado for row in rows)
        text = f"{self.status_db_text} | Resultados: {len(rows)} fila(s). Mostrando hasta {MAX_RESULTS}."
        if missing:
            text += f" | No encontrados: {missing}"
        if repeated:
            text += f" | Duplicados (por código ingresado): {len(repeated)}"
        if self.catalog.packs:
            text += " | Packs activos"
        if self.ranges:
            text += " | Rangos activos"
        self.var_status.set(text)

    def _autosize_columns(self):
        """Ajusta las columnas al texto visible, con topes para mantener la tabla usable."""
        body, heading = tkfont.nametofont("TkDefaultFont"), tkfont.nametofont("TkHeadingFont")
        rows = [self.tree.item(item, "values") for item in self.tree.get_children()]
        for index, (column, (title, minimum, maximum, _anchor)) in enumerate(COLUMNS.items()):
            width = heading.measure(title) + 34
            # Medir texto es lento: basta con los textos más largos de la columna.
            longest = sorted({str(row[index]) for row in rows}, key=len, reverse=True)[:40]
            width = max([width, *(body.measure(text) + 28 for text in longest)])
            self.tree.column(column, width=max(minimum, min(width, maximum)))

    # ---- Packs de cada artículo ----
    def _reset_packs(self):
        self._pending_packs = {}   # artículo -> packs que faltan mostrar
        self._pack_records = {}    # fila de pack -> sus datos
        self._checked_packs = set()

    def _on_tree_open(self, _event):
        """Al abrir un artículo por primera vez, muestra sus packs con una casilla cada uno."""
        item = self.tree.focus()
        packs = self._pending_packs.pop(item, None)
        if packs is None:
            return
        self.tree.delete(*self.tree.get_children(item))
        for record in packs:
            child = self.tree.insert(item, "end", text="☐", tags=("pack_row",), values=(
                record["pack_codigo"], record["pack_nombre"], record["pack_barra"], "", "", "(pack)", "", ""))
            self._pack_records[child] = record
        self.tree.item(item, open=True)

    def _on_tree_click(self, event):
        item = self.tree.identify_row(event.y)
        if not item:
            self.tree.selection_remove(*self.tree.selection())
            self.tree.focus("")
        elif item in self._pack_records and self.tree.identify_region(event.x, event.y) == "tree":
            self._checked_packs ^= {item}
            self.tree.item(item, text="☑" if item in self._checked_packs else "☐")

    def copy_checked_pack_barcodes(self):
        """Copia solo la barra de los packs marcados; sin marcados, avisa y no copia nada."""
        if not self._checked_packs:
            messagebox.showwarning("Atención", "No hay ningun pack marcado. Abre el ▸ de una fila con "
                                               "\U0001F7E2 para ver sus packs y marca ☐ los que quieras copiar.")
            return
        codes = dict.fromkeys(record["pack_barra"] for item, record in self._pack_records.items()
                              if item in self._checked_packs and record["pack_barra"])
        if not codes:
            messagebox.showwarning("Atención", "Los packs marcados no tienen codigo de barra valido.")
            return
        self._copy(codes, f"Copiados {len(codes)} codigo(s) de barra de pack (marcados).")

    # ---- Menús contextuales ----
    def show_context_menu(self, event):
        item = self.tree.identify_row(event.y)
        position = int(self.tree.identify_column(event.x).lstrip("#") or 0) - 1
        self._context_column = tuple(COLUMNS)[position] if position >= 0 else None
        if item:
            self.tree.focus(item)
            if item not in self.tree.selection():
                self.tree.selection_set(item)
        if self.tree.selection():
            title = COLUMNS[self._context_column][0] if self._context_column else "columna"
            self.menu.entryconfig(0, label=f"Copiar {title} seleccionado(s)")
            self._popup(self.menu, event.x_root, event.y_root)

    def show_query_context_menu(self, event):
        """Selecciona el código que está bajo el cursor y ofrece acciones para él."""
        self.txt_query.focus_set()
        index = self.txt_query.index(f"@{event.x},{event.y}")
        selection = self.txt_query.tag_ranges("sel")
        if not (selection and self.txt_query.compare(selection[0], "<=", index)
                and self.txt_query.compare(index, "<=", selection[-1])):
            self._select_query_code_at(index)
        self._popup(self.query_menu, event.x_root, event.y_root)
        return "break"

    def show_copy_menu(self):
        self._popup(self.copy_menu, self.winfo_pointerx(), self.winfo_pointery())

    @staticmethod
    def _popup(menu, x, y):
        try:
            menu.tk_popup(x, y)
        finally:
            menu.grab_release()

    def _select_query_code_at(self, index: str):
        """Selecciona el código (separado por coma, tabulación o línea) que contiene la posición."""
        line, column = map(int, index.split("."))
        text = self.txt_query.get(f"{line}.0", f"{line}.end")
        codes = [match for match in re.finditer(r"[^,\t]+", text) if match.group().strip()]
        if not codes:
            return
        code = next((match for match in codes if column <= match.end()), codes[-1])
        start = code.start() + len(code.group()) - len(code.group().lstrip())
        end = start + len(code.group().strip())
        self.txt_query.tag_remove("sel", "1.0", "end")
        self.txt_query.tag_add("sel", f"{line}.{start}", f"{line}.{end}")
        self.txt_query.mark_set("insert", f"{line}.{end}")

    def delete_selected_query_code(self):
        if self.txt_query.tag_ranges("sel"):
            self.txt_query.delete("sel.first", "sel.last")

    # ---- Copiar y exportar ----
    def _copy(self, lines, message: str):
        self.clipboard_clear()
        self.clipboard_append("\n".join(lines))
        self.update()  # Entrega el texto a Windows antes de seguir.
        self.var_status.set(message)

    def _has_results(self) -> bool:
        if not self.results:
            messagebox.showwarning("Atención", "No hay resultados para copiar. Realiza una búsqueda primero.")
        return bool(self.results)

    def _copy_results(self, value, label: str):
        if self._has_results():
            self._copy([value(row) for row in self.results],
                       f"{self.status_db_text} | {label.format(len(self.results))} al portapapeles.")

    def copy_barcodes_internos(self):
        self._copy_results(lambda row: row.barcode_interno, "Copiados {} códigos internos")

    def copy_barcodes_externos(self):
        self._copy_results(lambda row: row.barcode_externo, "Copiados {} códigos externos")

    def copy_nombres(self):
        self._copy_results(self._plain_name, "Copiados {} nombres")

    def copy_nombre_interno(self):
        self._copy_results(lambda row: f"{self._plain_name(row)}\t{row.barcode_interno}",
                           "Copiadas {} filas (nombre + interno)")

    @staticmethod
    def _plain_name(row) -> str:
        return one_line(row.nombre) if row.encontrado else ""

    def copy_not_found_inputs(self):
        if not self._has_results():
            return
        missing = [row.buscado for row in self.results if not row.encontrado]
        if not missing:
            messagebox.showinfo("Info", "No hay códigos 'No encontrado' en los resultados.")
            return
        self._copy(missing, f"{self.status_db_text} | Copiados {len(missing)} código(s) NO ENCONTRADOS.")

    def copy_selected_context_column(self):
        selected = self.tree.selection()
        if selected and self._context_column:
            title = COLUMNS[self._context_column][0]
            self._copy([self.tree.set(item, self._context_column) for item in selected],
                       f"Copiados {len(selected)} valor(es) de {title} al portapapeles.")

    def copy_selected_rows(self):
        selected = self.tree.selection()
        if selected:
            self._copy(["\t".join(map(str, self.tree.item(item, "values"))) for item in selected],
                       f"Copiadas {len(selected)} fila(s) seleccionada(s) al portapapeles.")

    def remove_selected_rows(self):
        """Quita filas de estos resultados, por ejemplo duplicados. No cambia los datos."""
        selected = set(self.tree.selection())
        if not selected:
            messagebox.showinfo("Info", "Selecciona una o más filas para eliminar de la lista.")
            return
        items = self.tree.get_children()
        if selected.intersection(items):
            self.populate([row for item, row in zip(items, self.results) if item not in selected])

    def export_csv(self):
        if not self.results:
            messagebox.showwarning("Atención", "No hay resultados para exportar. Realiza una búsqueda primero.")
            return
        path = filedialog.asksaveasfilename(title="Guardar resultados como CSV", defaultextension=".csv",
                                            filetypes=[("CSV", "*.csv")], initialdir=storage.load_prefs().get("last_dir"))
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8", newline="") as file:
                writer = csv.writer(file)
                writer.writerow(Result._fields)
                writer.writerows(self.results)
        except OSError as exc:
            messagebox.showerror("Error", str(exc))
            return
        self.var_status.set(f"Resultados exportados a: {Path(path).name}")
