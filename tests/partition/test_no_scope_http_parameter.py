"""No HTTP route parameter sets the scope (Fase 3, S1 crit 8)."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.http

pytest.importorskip("fastapi")
from fastapi.routing import APIRoute  # noqa: E402

from axon.http.app import app as http_app  # noqa: E402
from tests.partition.test_no_scope_parameter import _NAMES, _normal  # noqa: E402


def test_no_http_parameter_names_the_scope():
    found, scanned = set(), 0
    for route in http_app.routes:
        if not isinstance(route, APIRoute):
            continue
        scanned += 1
        dependant = route.dependant
        params = [
            *dependant.path_params, *dependant.query_params, *dependant.header_params,
            *dependant.cookie_params, *dependant.body_params,
        ]
        for param in params:
            for name in {param.name, getattr(param.field_info, "alias", None) or param.name}:
                if _normal(name) in _NAMES:
                    found.add((route.path, name))
            annotation = getattr(param.field_info, "annotation", None)
            fields = getattr(annotation, "model_fields", {}) or {}
            for name in fields:
                if _normal(name) in _NAMES:
                    found.add((route.path, name))

    assert scanned >= 4
    assert found == set()
