"""Buscador de Códigos — punto de entrada.

El programa está en el paquete `buscador`. Este archivo solo lo inicia y
comprueba, al publicar, que el ejecutable tenga todo lo necesario.
"""
import io
import json
import sys
import tkinter as tk
from pathlib import Path

import numpy as np
import pandas as pd

from buscador import config, protection
from buscador.ui.app import RootApp


def check_installation(report_path: Path):
    """Comprueba el paquete sin ventanas, red, credenciales ni datos del usuario."""
    from playwright.async_api import async_playwright

    output = io.BytesIO()
    expected = {"codigo": "A000001", "barra": "00123", "precio": "1290"}
    pd.DataFrame([expected]).to_excel(output, index=False, engine="openpyxl")
    output.seek(0)
    actual = pd.read_excel(output, dtype=str, keep_default_na=False, engine="openpyxl")
    if actual.iloc[0].to_dict() != expected:
        raise RuntimeError("La comprobación de lectura y escritura de Excel falló.")
    sample = "prueba de cifrado ñ"
    protected = protection.protect(sample)
    if sample in protected or protection.unprotect(protected) != sample:
        raise RuntimeError("La comprobación del cifrado de Windows falló.")
    report = {"version": config.APP_VERSION, "python": sys.version.split()[0],
              "numpy": np.__version__, "pandas": pd.__version__,
              "excel": "correcto", "cifrado": "correcto", "tk": tk.TkVersion,
              "playwright": "importado" if callable(async_playwright) else "no disponible",
              "login_url": config.DEFONTANA_LOGIN_URL}
    with report_path.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)


def main():
    if "--check-installation" in sys.argv[1:]:
        if len(sys.argv) != 3 or sys.argv[1] != "--check-installation":
            raise SystemExit("Uso: --check-installation <archivo-json-nuevo>")
        check_installation(Path(sys.argv[2]))
        return
    app = RootApp()
    app.mainloop()

if __name__ == "__main__":
    main()
