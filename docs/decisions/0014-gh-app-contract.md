# Contrato mínimo — `gh-app`

- **Fecha:** 2026-12-27
- **Estado:** aceptada
- **Origen:** calendario C1–C18 (§5): `gh-app` (C15), semilla de la semana 27.
- **Implementada en:** semana 27 (`packages/gh-app` v0.1.0, nacida dentro de `pr-guard`)

La flota revisa repos locales; `gh-app` le da acceso a lo que se está por incorporar: un
pull request.

## 1. API conceptual

```python
client = GitHubClient(token)                    # transporte inyectable (tests sin red, D4)
ref = PullRequestRef.parse("owner/repo#12")
changes = client.pull_changes(ref)              # final, history{sha}, unreadable
client.upsert_comment(ref, texto, marker="<!-- mi-bot -->")
```

`added_blocks(diff)` convierte un diff unificado en bloques contiguos de líneas añadidas con
`path` y `start_line`.

## 2. Reglas

- **Lo que no se leyó no está limpio.** Si el PR supera lo que la API entrega (250 commits,
  300 archivos) se lanza `IncompleteReview`; los binarios se listan en `unreadable`.
- **El historial cuenta.** Se leen el resultado y cada commit que no sea merge: lo añadido y
  borrado después sigue en el repositorio.
- **Un solo comentario.** Se actualiza el que empieza por la marca y es de quien ejecuta.
- **Hoja:** `pydantic`, `httpx` y stdlib; no llama a un LLM ni importa otros módulos.
- **El token no sale en errores** y no se siguen redirecciones.

## 3. Qué NO contrata

- La GitHub App como servicio (webhook, verificación de firma, token de instalación): hoy se
  ejecuta a mano con un token personal. `find_comment` usa `/user`, que un token de
  instalación no tiene: se resolverá al añadirla.
- Comentarios sobre líneas concretas, checks y estados.
- Reintentos y límites de la API: un error corta la revisión y se informa.
