# Compilación v181 (local, sin publicar)

Mismo entorno y comando que la v177 (`docs/compilacion-v177.md`), con `BuscadorCodigos-v181.spec` y salida en `dist/BuscadorCodigos-v181`.

## Comprobaciones (2026-12-29)

- `--check-installation`: salida 0, sin borrar nada. Análisis de Defender: ninguna detección, lo que no garantiza su comportamiento posterior.
- El ejecutable, abierto en una carpeta temporal con copias vacías de las descargas reales, borró solo las antiguas.
- El código del ejecutable coincide con la fuente. ZIP comprobado con los lanzadores 1.0 y 1.1, desde la v180 y sin instalación previa.
- El usuario la probó el 29-12-2026: quedaron 6 archivos de 86 y la búsqueda sigue funcionando.

- SHA-256 del ejecutable: `64c0f7a56790a5d79cd215bfd4944e9ad157ca1b99018652bc3701a48d4787ea`
- SHA-256 del ZIP: `a24077245641d480fbec20c76624610ad493ae325064d468f0e0c5780bb1537f`
