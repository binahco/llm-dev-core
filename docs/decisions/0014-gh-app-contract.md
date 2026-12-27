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
pull = client.pull_files(ref)                   # base_sha, head_sha, files
client.file_text(ref, path, pull.base_sha)      # str, o None si no existe
client.upsert_comment(ref, texto, marker="<!-- mi-bot -->")
```

## 2. Reglas

- **Antes es el ancestro común.** Lo que entró en la rama base después no se le atribuye al PR.
- **Lo que no se leyó no está limpio.** Si el PR supera lo que la API lista (3 000 archivos) se
  lanza `IncompleteReview`.
- **Un solo comentario.** Se actualiza el que empieza por la marca y es de quien ejecuta.
- **Las rutas no son de fiar.** `file_text` rechaza `..` y rutas absolutas.
- **Hoja:** `pydantic`, `httpx` y stdlib; no llama a un LLM ni importa otros módulos.
- **El token no sale en errores** y no se siguen redirecciones.

## 3. Qué NO contrata

- La GitHub App como servicio (webhook, verificación de firma, token de instalación): hoy se
  ejecuta a mano con un token personal. `find_comment` usa `/user`, que un token de
  instalación no tiene: se resolverá al añadirla.
- Las líneas del diff, comentarios sobre líneas concretas, checks y estados.
- Reintentos y límites de la API: un error corta la revisión y se informa.
