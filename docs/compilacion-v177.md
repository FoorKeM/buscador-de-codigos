# Compilación v177 (local, sin publicar)

Primera compilación de la reorganización en el paquete `buscador/`.
Usa el mismo entorno verificado de la v176 (`docs/compilacion-v176.md`): Python 3.13.17, PyInstaller 6.22.3 y las dependencias de `requirements-build-v176.lock`.

```powershell
$env:PYINSTALLER_CONFIG_DIR = "$PWD/build/toolchain-v176/pyinstaller-cache"
$env:PYTHONHASHSEED = '0'
& 'build/venv-v176/Scripts/python.exe' -I -m PyInstaller --clean --log-level WARN --noconfirm --distpath dist/v177-correccion BuscadorCodigos-v177.spec
```

## Comprobaciones (2026-12-28)

- El código del ejecutable coincide con la fuente: `buscador_codigos.py` y los 25 módulos de `buscador/` (`tools/prepare_v177_release.py`).
- `--check-installation` con una carpeta de datos temporal: salida 0.
- La primera compilación (`1c536ef6…`, reemplazada) abrió su ventana en 1,7 s con una carpeta de datos temporal, y cerró bien.
- Análisis personalizado de Defender sobre la carpeta: ninguna detección. Tampoco hay registros de v177 después de ejecutarlo. Esto no garantiza el comportamiento posterior de Defender.
- ZIP comprobado con los lanzadores 1.0 y 1.1, con una v176 instalada y sin instalación previa.
- El usuario probó Proveedores con su cuenta en esta compilación y funcionó (195 proveedores). Con la primera había fallado porque el menú del ERP ya no ofrecía Inventario → Artículos.

El paquete tiene 1.760 archivos; el de v176 tenía 1.804. La diferencia son 44 bibliotecas de Windows (`ucrtbase.dll` y `api-ms-win-*.dll`) que la v176 tomó por casualidad del entorno de Codex y que Windows 10 y 11 ya incluyen.

- SHA-256 del ejecutable: `02e37323a1fb11621af7498dd1d1c38f60dd5beb9eb76d201c2f20d5b45a839c`
- SHA-256 del ZIP: `9e71638c2642c961cbf1837cf6b9e977ea6f795df0ec059bff890cd69a6d3dcd`

La compilación vigente es la segunda y está en `dist/v177-correccion/BuscadorCodigos-v177`.

Se publica solo este mismo ejecutable, después de que el usuario lo pruebe y lo autorice. Si se cambia el código, hay que compilar de nuevo y actualizar `EXE_SHA` en `tools/prepare_v177_release.py`.
