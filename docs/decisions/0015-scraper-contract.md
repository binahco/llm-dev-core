# Contrato mínimo — `scraper`

- **Fecha:** 2026-12-27
- **Estado:** aceptada
- **Origen:** calendario C1–C18 (§5): `scraper` (C16), semilla de la semana 28; ADR-9 le deja
  la parte de red y el HTML.
- **Implementada en:** semana 28 (`packages/scraper` v0.1.0, nacida dentro de `page-watch`)

## 1. API conceptual

```python
page = Fetcher().read("https://example.com/precios")    # url, final_url, title, text
```

`Fetcher` admite `user_agent`, `min_interval`, `max_bytes`, `timeout`, `min_chars` y, para
tests, `transport`, `resolver` y `clock` (D4). Errores: `ScrapeError`, con `Blocked` y
`Unreadable`.

## 2. Reglas

- **Solo direcciones públicas.** `http`/`https`, sin usuario ni puerto propio; todas las IP del
  nombre deben ser públicas y se conecta a la IP comprobada, así que un DNS que cambie de
  respuesta no lleva a la red local. Cada redirección se comprueba igual.
- **`robots.txt` (RFC 9309, §3.1):** lo excluido no se pide; 401/403 excluyen todo; si no se
  puede saber (5xx o error), no se lee.
- **Con límites:** pausa mínima por sitio, tope de bytes (sobre lo descomprimido) y de tiempo;
  solo HTML y texto plano.
- **Poco texto no es página vacía:** se lanza `Unreadable`.
- **El texto es de terceros:** quien lo pase a un modelo lo trata como no confiable.
- **Hoja:** `pydantic`, `httpx`, `trafilatura` y stdlib; no llama a un LLM.

## 3. Dependencia opcional

`trafilatura` (Apache-2.0) extrae el texto: escribirlo a mano sería peor. Trae `lxml` y otros,
así que va en el extra `llm-dev-core[scraper]` y el resto de consumidores no la instala.

## 4. Qué NO contrata

- Ejecutar JavaScript: pediría un navegador, mucho más pesado y difícil de aislar. Se añadirá
  como extra si un consumidor lo necesita.
- PDF, imágenes, formularios, sesiones, rastreo de enlaces y proxies.
- Guardar, comparar o programar: lo componen `diff-engine` y `bot-base` en el consumidor.
