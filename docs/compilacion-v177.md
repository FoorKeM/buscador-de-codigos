# Compilación v177 (local, sin publicar)

Primera compilación de la reorganización en el paquete `buscador/`.
Usa el mismo entorno verificado de la v176 (`docs/compilacion-v176.md`): Python 3.13.17, PyInstaller 6.22.3 y las dependencias de `requirements-build-v176.lock`.

```powershell
$env:PYINSTALLER_CONFIG_DIR = "$PWD/build/toolchain-v176/pyinstaller-cache"
$env:PYTHONHASHSEED = '0'
& 'build/venv-v176/Scripts/python.exe' -I -m PyInstaller --clean --log-level WARN --noconfirm BuscadorCodigos-v177.spec
```

## Comprobaciones (2026-12-28)

- El código del ejecutable coincide con la fuente: `buscador_codigos.py` y los 25 módulos de `buscador/` (`tools/prepare_v177_release.py`).
- `--check-installation` con una carpeta de datos temporal: salida 0.
- El programa abrió su ventana en 1,7 s con una carpeta de datos temporal, y cerró bien.
- Análisis personalizado de Defender sobre la carpeta: ninguna detección. Tampoco hay registros de v177 después de ejecutarlo. Esto no garantiza el comportamiento posterior de Defender.
- ZIP comprobado con los lanzadores 1.0 y 1.1, con una v176 instalada y sin instalación previa.
- No se probó una descarga real de Defontana.

El paquete tiene 1.760 archivos; el de v176 tenía 1.804. La diferencia son 44 bibliotecas de Windows (`ucrtbase.dll` y `api-ms-win-*.dll`) que la v176 tomó por casualidad del entorno de Codex y que Windows 10 y 11 ya incluyen.

- SHA-256 del ejecutable: `1c536ef6804361a9df211359c1932ae1a9b817bc5480a889be3cb866ff698b38`
- SHA-256 del ZIP: `acea7c2d48bd1884269f8e175bab2d55ec09b5576e3e2219746ae9c5605345d1`

Se publica solo este mismo ejecutable, después de que el usuario lo pruebe y lo autorice. Si se cambia el código, hay que compilar de nuevo y actualizar `EXE_SHA` en `tools/prepare_v177_release.py`.
