# Re-baseline de un dataset congelado

Cuando cambia el texto de un prompt, sus variables, el modelo o los casos del dataset
(`ARCHITECTURE.md` §8.1, ADR-4).

## Pasos

1. Subir la `version` del prompt y la `prompt_version` de su dataset.
2. Actualizar los casos en `evals/`. Cambiar un caso cambia lo que se exige: el commit dice por qué.
3. Guardar copia del cassette actual y **borrarlo**. `ReplayProvider` en modo grabación añade
   entradas al final y al reproducir devuelve la primera que coincide: sin borrar, una respuesta
   vieja con la misma petición seguiría ganando.
4. Grabar con el modelo real (cada consumidor expone su comando, p. ej. `fleet-bot record`).
   El nombre del cassette depende del modelo y del número de mensajes, no del prompt: si varios
   prompts comparten archivo, hay que regrabar todos sus datasets.
5. Reproducir sin modelo (`fleet-bot replay-check` o `uv run pytest`).
6. **Leer las respuestas grabadas.** El eval comprueba la forma, no que lo dicho sea cierto.
7. Commit de prompt, dataset y cassette juntos, con el motivo.

El cambio en un consumidor mueve las mediciones del core: después, `make verify-baseline`.

## No hacer

- Bajar el umbral o relajar un criterio para que pase.
- Editar un cassette a mano.
