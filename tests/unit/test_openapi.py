from pathlib import Path

import yaml
from fastapi.testclient import TestClient

from app.main import app

CONTRACT = Path(__file__).parents[2] / "docs/api/openapi.yaml"


def test_swagger_uses_full_contract():
    with TestClient(app) as api:
        docs = api.get("/docs")
        assert docs.status_code == 200 and "/openapi.yaml" in docs.text
        response = api.get("/openapi.yaml")
        assert response.status_code == 200 and response.content == CONTRACT.read_bytes()
    spec = yaml.safe_load(response.content)
    assert spec["info"]["version"] == "v0"
    assert not spec["paths"]["/api/v1/chat"]["post"].get("x-planned")
    assert "409" in spec["paths"]["/api/v1/patient/bookings/confirm"]["post"]["responses"]
    assert "get" in spec["paths"]["/api/v1/doctor/schedule"]


def without_metadata(node):
    if isinstance(node, dict):
        return {
            k: without_metadata(v)
            for k, v in node.items()
            if k not in {"title", "description", "examples", "example"}
        }
    if isinstance(node, list):
        return [without_metadata(v) for v in node]
    return node


def test_live_operations_match_contract():
    spec = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))
    runtime = app.openapi()
    assert {(path, method) for path, methods in runtime["paths"].items() for method in methods} == {
        (path, method)
        for path, methods in spec["paths"].items()
        for method, operation in methods.items()
        if not operation.get("x-planned")
    }
    for path, methods in spec["paths"].items():
        for method, operation in methods.items():
            if operation.get("x-planned"):
                continue
            live = runtime["paths"][path][method]
            for key in ("operationId", "security", "requestBody"):
                assert without_metadata(operation.get(key)) == without_metadata(live.get(key))
            params = [
                spec["components"]["parameters"][p["$ref"].split("/")[-1]]
                for p in operation.get("parameters", [])
            ]
            assert without_metadata(params) == without_metadata(live.get("parameters", []))
            for code, result in live["responses"].items():
                if code.startswith("2"):
                    assert without_metadata(operation["responses"][code]) == without_metadata(
                        result
                    )
    for name, schema in runtime["components"]["schemas"].items():
        if name not in {"HTTPValidationError", "ValidationError"}:
            assert without_metadata(spec["components"]["schemas"][name]) == without_metadata(schema)


def test_contract_references_resolve():
    spec = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))

    def check(node):
        if isinstance(node, dict):
            if "$ref" in node:
                target = spec
                for key in node["$ref"].removeprefix("#/").split("/"):
                    target = target[key]
            else:
                for child in node.values():
                    check(child)
        if isinstance(node, list):
            for child in node:
                check(child)

    check(spec)
