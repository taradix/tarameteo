"""Unit tests for the Prometheus alert rules."""

import re
from pathlib import Path

from hamcrest import assert_that, empty
from prometheus_client import REGISTRY

import tarameteo.metrics  # noqa: F401  # registers the metrics

RULES = Path(__file__).parents[3] / "prometheus" / "rules" / "tarameteo.yml"


def test_alert_rules_use_defined_metrics():
    """The alert rules should only use metrics the API defines, so renaming one fails here."""
    used = set(re.findall(r"\btarameteo_\w+", RULES.read_text()))
    defined = {
        f"{family.name}_total" if family.type == "counter" else family.name
        for family in REGISTRY.collect()
    }

    assert_that(used - defined, empty())
