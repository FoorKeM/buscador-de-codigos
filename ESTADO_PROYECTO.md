# Estado del proyecto

Archivo compartido entre **Codex** y **Claude Code**.
Cada agente lo **lee** al bajar la última versión y lo **actualiza** al terminar una tarea, en el mismo commit que el cambio.
Las reglas están en `AGENTS.md` y `CLAUDE.md`, sección «Git».

---

## Ahora mismo

- **Versión publicada:** v176 (release en GitHub del 2026-11-20). Es la que reciben los equipos mediante el lanzador.
- **Versión en el código (`APP_VERSION`):** v176
- **En curso:** nada.
- **Próximo paso acordado:** el usuario elegirá la primera mejora.

## Pendientes e ideas

Se agregan aquí y se quitan cuando estén hechos o descartados.

- [ ] Las credenciales de Defontana se guardan en texto plano (`credenciales_auto.json`). Posible mejora.
- [ ] La raíz del repositorio tiene unos 80 `.spec` de versiones antiguas. Se podría ordenar.
- [ ] Probar el login real con la cuenta de Defontana sigue pendiente; requiere autorización explícita del usuario.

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

### 2026-12-01 · Claude · (este commit)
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
