# The Prometheus image compose.yml pins, which Renovate bumps.
IMAGE := $(shell docker compose -f ../compose.yml config --images 2>/dev/null | grep '^prom/prometheus:')
PROMTOOL := docker run --rm --quiet -v $(CURDIR):/etc/prometheus:ro --entrypoint promtool $(IMAGE)

.PHONY: setup check test coverage
setup test coverage: ;

check:
	@echo "==> Validating Prometheus config and testing rules..."
	@$(PROMTOOL) check config /etc/prometheus/prometheus.yml
	@$(PROMTOOL) test rules /etc/prometheus/tests/tarameteo.yml
