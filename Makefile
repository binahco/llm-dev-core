PY := uv run python
PYTEST := uv run pytest
CHECK := scripts/check_consumers.py

.PHONY: validate validate-consumer verify-baseline verify-perf compat

validate: ## Invariantes del core: estructura, plantillas, ADR-0, sintaxis, evidencia
	bash -n scripts/compat_check.sh
	$(PY) $(CHECK) --self
	$(PY) scripts/collect_metrics.py --self-auto
	$(PYTEST) -q

verify-baseline: ## Ejecuta el baseline de verificación y escribe docs/verification/{baseline.json,BASELINE.md}
	$(PY) scripts/verification_baseline.py --markdown

verify-perf: ## Ejecuta el baseline de rendimiento y escribe docs/verification/{perf.json,PERF.md}
	$(PY) scripts/verification_perf.py --markdown

compat: ## Suites de 5 consumidores contra un core: make compat [REF=HEAD]
	bash scripts/compat_check.sh $(or $(REF),HEAD)

validate-consumer: ## Invariantes de un repo consumidor: make validate-consumer CONSUMER=../mi-repo
	@test -n "$(CONSUMER)" || { echo "uso: make validate-consumer CONSUMER=<ruta>"; exit 2; }
	$(PY) $(CHECK) $(CONSUMER)