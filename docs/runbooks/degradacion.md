# Degradación: el core rompe a un consumidor

Protocolo de `ARCHITECTURE.md` §6.1.

## Detectar

- `make compat` (o `REF=<commit>`): sale 1 si un consumidor falla y 2 si no pudo comprobarlo.
  Un 2 no es un aprobado.
- En GitHub, el job `compat-last-5` del pull request. No bloquea el merge: hay que mirarlo.
- Para probar un consumidor concreto: `bash scripts/compat_check.sh HEAD <repo>`.

## Si ya está en `main` y sin publicar

1. `git revert` del merge o de los commits. `main` no se queda roto.
2. Rama de arreglo con un test que reproduzca el fallo.
3. Si el arreglo rompe la major: minor con guía de migración (§6.1).

## Si ya está publicado en PyPI

Una versión publicada no se puede reemplazar.

1. Arreglar y publicar un patch: subir `version` en `pyproject.toml`, entrada en el changelog,
   `make verify-baseline`, `make validate`, merge y tag `vX.Y.Z`.
2. Si la versión rota es peligrosa de instalar, marcarla como *yanked* desde la web de PyPI.
3. Instalar la versión nueva desde PyPI en un entorno limpio y comprobar el fallo.

Los consumidores con pin siguen en su versión hasta que se actualicen.
