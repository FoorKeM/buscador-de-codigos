"""Diálogo del acceso a Defontana."""
import tkinter as tk
from tkinter import messagebox, ttk

from .. import storage
from .widgets import center_over, open_dialog


def ask_credentials(parent, saved: dict, *, editing: bool, on_open=lambda dialog: None):
    """Pide y guarda usuario y contraseña. Devuelve ambos, o None si se cancela."""
    dialog = open_dialog(parent, "Configuración de acceso" if editing else "Carga automática")
    on_open(dialog)
    frame = ttk.Frame(dialog, padding=20)
    frame.pack(fill="both", expand=True)
    frame.columnconfigure(1, weight=1)
    ttk.Label(frame, text="Acceso a Defontana", style="Section.TLabel").grid(
        row=0, column=0, columnspan=2, sticky="w", pady=(0, 10))

    ttk.Label(frame, text="Usuario:").grid(row=1, column=0, sticky="w", padx=(0, 8), pady=4)
    user_var = tk.StringVar(value=saved["usuario"])
    user_entry = ttk.Entry(frame, textvariable=user_var, width=38)
    user_entry.grid(row=1, column=1, sticky="ew", pady=4)

    ttk.Label(frame, text="Contraseña:").grid(row=2, column=0, sticky="w", padx=(0, 8), pady=4)
    pass_var = tk.StringVar(value=saved["password"])
    pass_entry = ttk.Entry(frame, textvariable=pass_var, width=34, show="*")
    pass_entry.grid(row=2, column=1, sticky="ew", pady=4)
    ttk.Button(frame, text="👁", width=3, command=lambda: pass_entry.config(
        show="" if pass_entry.cget("show") == "*" else "*")).grid(row=2, column=2, padx=(4, 0), pady=4)

    ttk.Label(frame, text="Se guardan en este equipo, con la contraseña cifrada: la próxima vez no se volverán a pedir.",
              style="Muted.TLabel", wraplength=360).grid(row=3, column=0, columnspan=3, sticky="w", pady=(8, 12))
    result = None

    def accept():
        nonlocal result
        usuario, password = user_var.get().strip(), pass_var.get()
        if not usuario or not password:
            messagebox.showwarning("Datos requeridos", "Ingresa usuario y contraseña.", parent=dialog)
        elif not storage.save_auto_credentials(usuario, password):
            messagebox.showerror("No se pudo guardar", "No se pudo guardar el acceso. Inténtalo nuevamente.",
                                 parent=dialog)
        else:
            result = usuario, password
            dialog.destroy()

    buttons = ttk.Frame(frame)
    buttons.grid(row=4, column=0, columnspan=3, sticky="e")
    ttk.Button(buttons, text="Cancelar", command=dialog.destroy).pack(side="left", padx=(0, 8))
    ttk.Button(buttons, text="Guardar" if editing else "Guardar y actualizar", command=accept,
               style="Primary.TButton").pack(side="left")
    dialog.protocol("WM_DELETE_WINDOW", dialog.destroy)
    dialog.bind("<Return>", lambda _event: accept())
    dialog.bind("<Escape>", lambda _event: dialog.destroy())

    center_over(dialog, parent)
    (pass_entry if user_var.get() else user_entry).focus_set()
    parent.wait_window(dialog)
    return result
