# Runbooks

Procedimientos para situaciones que no deberían improvisarse.

| Runbook | Cuándo |
|---|---|
| [Degradación](degradacion.md) | el compat check falla o una versión publicada rompe a un consumidor |
| [Re-baseline](re-baseline.md) | cambia un prompt, un modelo o un dataset congelado |
| [Expulsión](expulsion.md) | un módulo sigue sin segundo consumidor tras 13 semanas |

Regla general (§6.1, §8.1): la degradación del core nunca queda rota en `main`; el re-baseline
nunca es un ajuste silencioso; la expulsión siempre va con migración documentada.
