# Expulsión de un módulo sin segundo consumidor

Regla de `ARCHITECTURE.md` §6: un módulo seed sin segundo consumidor en 13 semanas se revisa a
fondo o se expulsa.

## Revisar

1. Contar quién lo declara (`reused_modules` en cada `core-consumer.yml`) y quién lo importa.
2. Decidir y dejarlo escrito en un ADR o en su enmienda:
   - **se queda**, con el consumidor concreto que lo usará y su semana;
   - **se expulsa**.

## Expulsar

El módulo ya está publicado, así que quitarlo es un cambio rompiente.

1. Minor: avisar en el changelog y marcarlo deprecado, con la alternativa.
2. Migrar a sus consumidores (issue con etiqueta `retrofit`).
3. Major: quitarlo de `packages/` y de `pyproject.toml`, con guía de migración.
4. `make validate`, `make compat` y `make verify-baseline`.
