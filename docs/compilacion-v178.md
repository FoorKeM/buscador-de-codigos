# Compilación v178 (local, sin publicar)

Mismo entorno y comando que la v177 (`docs/compilacion-v177.md`), con `BuscadorCodigos-v178.spec` y salida en `dist/BuscadorCodigos-v178`.

## Comprobaciones (2026-12-28)

- El código del ejecutable coincide con `buscador_codigos.py` y todos los módulos de `buscador/`.
- `--check-installation`: salida 0. Análisis de Defender: ninguna detección, lo que no garantiza su comportamiento posterior.
- ZIP comprobado con los lanzadores 1.0 y 1.1, desde la v177 y sin instalación previa.
- Segunda compilación: incluye las mejoras de Proveedores y de Precios.
- Las descargas reales de Precios y Proveedores están pendientes de la prueba del usuario.

- SHA-256 del ejecutable: `504bdd1c51bbed6f614ca0cec55adb05cc28e8a408fcf5b07775543a9b886ae2`
- SHA-256 del ZIP: `d9e25d35e333cae872827813b951b9d62fb113fa8dda20fde8961b629f9d9e5a`
