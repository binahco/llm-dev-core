#!/usr/bin/env bash
# compat_check.sh — core probado contra sus consumidores (D8, §6.1).
#
# uso: compat_check.sh <ref_del_core> [consumidores...]
#
# Sin consumidores explícitos elige 5 no deprecados (3 recientes + 2 con pins
# antiguos) y corre sus suites con el core de esa ref, sin API keys.
# Salida: 0 = verde · 1 = algún consumidor falla · 2 = no se pudo comprobar.
# La lógica vive en compat_check.py.

set -euo pipefail

exec uv run --project "$(dirname "$0")/.." python "$(dirname "$0")/compat_check.py" "$@"
