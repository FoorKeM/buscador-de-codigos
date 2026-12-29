# Estado del proyecto

Archivo compartido entre **Codex** y **Claude Code**.
Cada agente lo **lee** al bajar la última versión y lo **actualiza** al terminar una tarea, en el mismo commit que el cambio.
Las reglas están en `AGENTS.md` y `CLAUDE.md`, sección «Git».

---

## Ahora mismo

- **Versión publicada:** v181 (release en GitHub del 2026-12-29). Es la que reciben los equipos mediante el lanzador.
- **Versión en el código (`APP_VERSION`):** v181, igual a la publicada.
- **En curso:** nada.
- **Próximo paso:** elegir con el usuario una tarea de «Pendientes e ideas».

## Pendientes e ideas

Se agregan aquí y se quitan cuando estén hechos o descartados.

- [ ] `credenciales_mercadohouse.json`, en la carpeta de datos del PC del usuario, no lo usa el programa actual y puede tener una clave legible. No se abrió. Borrarlo requiere su confirmación.
- [ ] Quedan en el PC unos 60 `.spec` antiguos, scripts de ventas que no están en Git y dos pruebas compiladas (`EXPERIMENTO-ACORDEON` y `dev-tivendo`, unos 320 MB en `dist/` y `build/`). Borrarlos requiere confirmación del usuario.
- [ ] `.cache` guarda unos 48 MB de bases de la v176 y anteriores que ya no se usan. Decidir si el programa las borra.

## Avisos importantes

- No hacer inicios de sesión reales en Defontana ni volver a la URL de login de Tivendo (ver `AGENTS.md`).
- Defender puso en cuarentena las compilaciones v170, v171 y v175. No restaurarlas ni publicarlas.
- Las releases, los tags y los borrados requieren confirmación del usuario.

---

## Bitácora

Lo más reciente va arriba. Una entrada por tarea terminada, con el formato:

```
### AAAA-MM-DD · Agente (Codex / Claude) · commit corto
- Qué se hizo y por qué
- Pruebas: qué se corrió y resultado
- Pendiente / siguiente paso
```

### 2026-12-29 · Claude · (este commit)
- Con autorización del usuario se borraron del PC las compilaciones antiguas de `dist/` y `build/` (58 elementos, 5,7 GB): las publicadas hasta la v179, idénticas a GitHub; las que nunca se publicaron; las bloqueadas por Defender (v170, v171 y v175); y las copias del lanzador.
- Quedan la v180 y la v181, `venv-v176`, `toolchain-v176`, las notas y las validaciones. Algunos documentos de `docs/` nombran carpetas de `dist/` que ya no existen.
- Lo conservado coincide con sus hashes y las 166 pruebas pasan. Sin cambios en el programa.

### 2026-12-29 · Claude · 3393422
- Se publicó la v181 con autorización del usuario (etiqueta `v181` en `7ff3932`). Es el mismo EXE que probó. El ZIP y el lanzador descargados de GitHub coinciden con los validados y el lanzador detecta la v181.
- Se quitaron el `.spec` y los scripts de publicación de la v180, que siguen en el historial.

### 2026-12-29 · Claude · 7ff3932
- El usuario abrió la v181: `auto_downloads` pasó de 86 archivos (694 MB) a los 6 esperados (45 MB), se quitaron los restos de descargas y sus datos siguen disponibles al buscar.
- Se prepararon las notas y `tools/publish_v181_release.py`. Sin cambios en el programa.

### 2026-12-29 · Claude · 1410001
- El programa nunca borraba las descargas. Ahora, por decisión del usuario, deja de cada fuente **el archivo en uso y 1 respaldo**, y borra las demás (`storage.remove_old_downloads`). Lo hace al abrirse y después de cada carga, en todos los equipos.
- También quita restos de descargas interrumpidas hace más de un día (`descarga-*`, `auto_downloads_tmp`). Solo toca archivos con los nombres que usó el programa, en su carpeta; nunca el que está en uso.
- Pruebas: 166 correctas y todas las simulaciones del navegador. Ensayo con los nombres reales del PC del usuario: de 86 archivos y 727 MB a 6 archivos y 46 MB. Los verdaderos no se tocaron.
- Se compiló la v181 local. **Falta que el usuario la pruebe.** Al abrirla se borran de verdad las descargas antiguas.

### 2026-12-29 · Claude · eb0ee7b
- Se publicó la v180 con autorización del usuario (etiqueta `v180` en `9738de8`). Es el mismo EXE que probó. El ZIP y el lanzador descargados de GitHub coinciden con los validados y el lanzador detecta la v180.
- Se quitaron el `.spec` y los scripts de publicación de la v179, que siguen en el historial.

### 2026-12-29 · Claude · 9738de8
- El usuario probó la v180 («funciona bien»). Se prepararon las notas y `tools/publish_v180_release.py`. Sin cambios en el programa.

### 2026-12-29 · Claude · b1ef8d1
- Cambios masivos de precios: si un filtro oculta filas al exportar, el programa avisa cuántas se ven y deja elegir «Exportar todas» o «Solo las visibles». Antes guardaba solo las visibles sin decirlo. Al elegir todas se quita el filtro, para ver también las filas que haya que corregir.
- `widgets.ask_choice`: pregunta con botones propios, compartida con el aviso de código existente del ingreso masivo. Ahí cambia el orden de los botones y se destaca «Continuar con…».
- Pruebas: 159 correctas y todas las simulaciones del navegador. Las pruebas de precios limpian ahora sus ventanas: sus restos frenaban el hilo de otra prueba y la hacían fallar.
- Se compiló la v180 local. **Falta que el usuario la pruebe.**

### 2026-12-29 · Claude · 53e20ed
- Se publicó la v179 con autorización del usuario (etiqueta `v179` en `cf0b44b`). Es el mismo EXE que probó. El ZIP y el lanzador descargados de GitHub coinciden con los validados y el lanzador detecta la v179.
- Se quitaron el `.spec` y los scripts de publicación de la v178, que siguen en el historial.

### 2026-12-29 · Claude · cf0b44b
- El usuario probó la v179 con la cuenta real («funciona bien»). Su contraseña quedó cifrada al abrir el programa, y artículos, packs y precios se actualizaron al primer intento en 45 s. Proveedores no estaba marcado; su descarga no cambió desde la v178.
- Se prepararon las notas y `tools/publish_v179_release.py`, que ahora espera a que GitHub muestre el borrador nuevo. Sin cambios en el programa.

### 2026-12-28 · Claude · d8ce787
- La contraseña de Defontana se guarda cifrada con la protección de Windows (DPAPI, `buscador/protection.py`): solo la lee el mismo usuario de Windows en el mismo equipo.
- Al abrir la v179 se cifra sola la que dejó legible una versión anterior. Si no se puede cifrar, no se pierde. Si el cifrado es de otro usuario o equipo, se vuelve a pedir.
- El campo nuevo es `password_cifrada`: así la v178 o anteriores piden la clave en vez de enviar el texto cifrado.
- Pruebas: 154 correctas y todas las simulaciones del navegador. El ejecutable cifró al abrirse una contraseña inventada, en una carpeta temporal. Con el PC al 100 % por otros programas, `test_auto_source_browser` puede fallar con «Tardó demasiado»; solo pasa completa.
- Se compiló la v179 local. **Falta que el usuario la pruebe con su cuenta.** No se leyó su contraseña real.

### 2026-12-28 · Claude · 756e91c
- Se publicó la v178 con autorización del usuario (etiqueta `v178` en `8f0296d`). Es el mismo EXE que probó. El ZIP y el lanzador descargados de GitHub coinciden con los validados y el lanzador detecta la v178.
- Se quitaron el `.spec` y los scripts de publicación de la v177, que siguen en el historial.

### 2026-12-28 · Claude · 8f0296d
- El usuario probó la v178 con la cuenta real («funciona perfecto»): las cuatro fuentes en 52 s, todas al primer intento. Precios abrió por su dirección, sin usar el menú. Antes, artículos, packs y precios tardaban unos 88 s, y proveedores 95 s por separado.
- Se prepararon las notas y `tools/publish_v178_release.py`. Sin cambios en el programa: el EXE probado es el que se publicará.

### 2026-12-28 · Claude · 3ed2114
- «Actualizar todos los datos» descarga a la vez Punto de Ventas (artículos y packs) y ERP (precios y proveedores), con un solo inicio de sesión. Artículos y packs no tenían esperas perdidas: su tiempo es lo que Tivendo demora en generar el Excel.
- `_auto_tab_turn`: el navegador puede perder un clic mientras otra pestaña se abre o se cierra (medido: 14 de 22 en una corrida). Los clics de Punto de Ventas esperan su turno; las descargas siguen a la vez.
- Los Excel se leen en otro hilo. El panel muestra una línea por módulo.
- Prueba nueva: `python -m tools.test_auto_parallel_browser` (portal, Punto de Ventas y ERP simulados; pestañas nuevas o la misma, ERP caído y cancelación).
- Pruebas: 150 correctas; navegador aislado correcto; 16 repeticiones seguidas sin clics perdidos. En la simulación baja de 16 a 13 s.
- Se recompiló la v178 local. El usuario probó antes **solo Proveedores** con la v178 (20 s en total; antes 86 s). **Faltan con la cuenta real:** Precios por su dirección y la actualización completa a la vez.

### 2026-12-28 · Claude · 8dc1158
- Precios más rápido. En todas las actualizaciones revisadas (14 al 28-12-2026) perdía unos 36 s: el programa confundía el texto «Lista de Precios» del menú con la pestaña del informe, y además el ERP volvía a su inicio.
- Ahora se abre el informe por su dirección (`ERP_LISTA_PRECIOS_RUTA`). El camino por el menú queda como respaldo.
- Al abrir el ERP se espera una vez a que termine el regreso a `#/Home` (8 s como máximo). El registro anota «ERP Digital listo tras X s».
- Pruebas: 148 correctas y 18 escenarios del navegador aislado, incluido el menú engañoso.
- Se recompiló la v178 local. La dirección del informe salió de los archivos públicos del ERP: **falta confirmarla con la cuenta real**.

### 2026-12-28 · Claude · f22529b
- Proveedores más rápido. De los 86 s, casi todo eran esperas:
  - 30 s porque el ERP, al terminar de arrancar, vuelve solo a `#/Home` y descarta la pantalla pedida: ahora se detecta y se vuelve a abrir;
  - 30 s en la Beta de Ventas, que no tiene el botón Categorías: ahora se prueba primero Compras y las Beta quedan al final;
  - unos 4 s por pantalla en un clic del menú que quedaba tapado: ahora se abre por su dirección.
- Pruebas: 147 correctas, 14 escenarios del navegador aislado y 29 regresos al inicio en distintos momentos (máximo 5,8 s).
- Se compiló la v178 local. Pendiente: medirla con la cuenta real.

### 2026-12-28 · Claude · 7e9acde — Release v177
- El usuario autorizó publicar la v177. Se publicó el mismo ejecutable que probó (`02e37323…`), con la etiqueta `v177` en `6f31951`.
- El borrador se descargó de GitHub y coincidió con el paquete validado antes de publicarlo. El lanzador detecta la v177.
- Se quitaron de Git el `.spec` y los scripts de publicación de la v176; siguen en el historial.
- `tools/publish_v177_release.py` puede detenerse al crear el borrador si GitHub tarda en mostrarlo; se vuelve a ejecutar y continúa.

### 2026-12-28 · Claude · bddd8d5
- El usuario confirmó que Proveedores funciona con la v177 corregida. Se guardaron 195 proveedores desde `Compras/OrdenCompra/Articulos`; `Inventario/Inventario/Articulos` ya no está en su menú.
- Defender no registra detecciones después del uso real. Solo se cambió documentación.

### 2026-12-28 · Claude · aa1d192
- Proveedores fallaba en la v176 y la v177. El ERP manda a `PaginaNoEncontrada` toda pantalla que no viene en el menú del usuario, y el menú ya no trae `Inventario/Inventario/Articulos`. La ruta sigue existiendo en el ERP, junto a una nueva, `ArticulosBeta`. Funcionó por última vez el 12-11-2026.
- Ahora el programa prueba el enlace «Artículos» del menú y las entradas de Inventario, Ventas y Compras, normales y Beta. Detecta el rechazo de inmediato en vez de esperar 30 s, y si no hay ninguna avisa que falta el permiso.
- Pruebas: 147 correctas y navegador aislado con cuatro menús simulados. **No está confirmado con la cuenta real**: no se sabe qué entrada tiene ahora el usuario ni si la pantalla Beta conserva el botón Categorías.
- Se recompiló la v177 local.

### 2026-12-28 · Claude · 3947cc2
- Se compiló la v177 local con el entorno verificado de la v176. No se publicó ni se creó etiqueta.
- `tools/prepare_v177_release.py` compara el ejecutable con todos los módulos de `buscador/`.
- Pruebas: arranque real con datos temporales, comprobación de instalación, análisis de Defender sin detecciones y paquete probado con los lanzadores 1.0 y 1.1. Detalle en `docs/compilacion-v177.md`.
- Pendiente: la prueba del usuario y su autorización para publicar.

### 2026-12-28 · Claude · 26d08b6
- Auditoría completa. `buscador_codigos.py` (7.423 líneas en un solo archivo) pasó a ser el paquete `buscador/`: un módulo por tema y una pantalla por archivo, con 5.463 líneas en total. El archivo original queda solo como punto de entrada.
- Se quitó el código que ya no se usaba y se unificó lo repetido: el listado se leía de tres formas distintas, había tres cachés, tres ventanas de progreso y dos editores de celdas. Ahora hay uno de cada uno.
- Velocidad con los datos reales (23.000 artículos), antes y después: abrir el buscador por primera vez, 24–26 s y 3–5 s; lista de 190 códigos, 7–10 s y 0,2 s; la misma lista por parecidos, 20–27 s y 0,3 s.
- Errores corregidos:
  - el buscador perdía los 4 primeros artículos del listado;
  - Enter, Ctrl+S y Ctrl+L seguían activos al salir del buscador;
  - los cambios hechos en la revisión de precios se perdían al filtrar;
  - un código muy repetido («SIN ITEM») ocultaba los demás resultados de la lista;
  - la pregunta por un código existente aparecía dos veces;
  - las preferencias se perdían al cambiar de versión.
- El CSV del buscador conserva solo columnas útiles; antes incluía columnas internas del programa.
- Se quitaron de Git los `.spec` y scripts de publicación anteriores a v176; siguen en el historial.
- Pruebas: 147 correctas, más las del navegador aislado. Además se compararon 344 búsquedas, los Excel exportados y las pantallas con la versión anterior: solo cambian los puntos anteriores y el orden entre resultados de igual relevancia.
- Pendiente: no se compiló el `.exe` ni se probó una descarga real de Defontana con este código.

### 2026-12-01 · Claude · 576d06e
- Se creó este archivo para que ambos agentes sepan en qué va el proyecto al sincronizar.
- Pruebas: no aplica (solo documentación).
- Siguiente paso: el usuario elegirá la primera mejora.

### 2026-12-01 · Claude · 1c6f2c3
- Se reescribió `CLAUDE.md` para v176: mapa del archivo, fuentes de datos, reglas de automatización, pruebas y publicación.
- Se agregó a `CLAUDE.md` y `AGENTS.md` el protocolo común: `origin/master` es la fuente de verdad, se baja antes de empezar y se sube al terminar.
- Pruebas: 108 pruebas sin interfaz pasaron en Python 3.13.17 (antes del cambio; solo documentación).

### 2026-11-20 · Codex · 959a843 — Release v176
- Inicio de sesión mediante `portal.defontana.com/login`; compilación limpia con Python 3.13.17 en un entorno aislado.
- El usuario confirmó que v176 funciona y se publicó.

### Historial anterior

Ver `git log` y las releases v138–v174 en GitHub.
