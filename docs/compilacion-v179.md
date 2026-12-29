# Compilación v179 (local, sin publicar)

Mismo entorno y comando que la v177 (`docs/compilacion-v177.md`), con `BuscadorCodigos-v179.spec` y salida en `dist/BuscadorCodigos-v179`.

## Comprobaciones (2026-12-28)

- `--check-installation`: salida 0, ahora incluye un cifrado y descifrado con Windows.
- El ejecutable, abierto con una carpeta de datos temporal y una contraseña inventada, la cifró al iniciar.
- Análisis de Defender: ninguna detección, lo que no garantiza su comportamiento posterior.
- El código del ejecutable coincide con la fuente. ZIP comprobado con los lanzadores 1.0 y 1.1, desde la v178 y sin instalación previa.
- El usuario la probó con su cuenta el 29-12-2026: la contraseña quedó cifrada, y artículos, packs y precios se actualizaron en 45 s.

- SHA-256 del ejecutable: `0c2b6e399f1c2fb721a808c4804b744202d506f416d0c434c009d6f77ba42ab5`
- SHA-256 del ZIP: `9f67183a548b502aa27a8118015a876d9b0e1f350d116f496872ceed7da33839`
