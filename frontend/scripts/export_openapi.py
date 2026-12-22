"""Write the API description that the frontend types are generated from. Needs no database: the app is built but not started.

A response always contains every field, defaults included, so for schemas used only in responses every property is marked
required. Request schemas keep their optional fields.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.main import create_app  # noqa: E402


def refs(node):
    if isinstance(node, dict):
        if isinstance(node.get("$ref"), str):
            yield node["$ref"].rsplit("/", 1)[-1]
        for value in node.values():
            yield from refs(value)
    elif isinstance(node, list):
        for value in node:
            yield from refs(value)


def reach(start, schemas):
    seen, todo = set(), list(start)
    while todo:
        name = todo.pop()
        if name not in seen and name in schemas:
            seen.add(name)
            todo.extend(refs(schemas[name]))
    return seen


spec = create_app().openapi()
schemas = spec["components"]["schemas"]
operations = [op for path in spec["paths"].values() for op in path.values() if isinstance(op, dict)]
inputs = reach([r for op in operations for part in ("requestBody", "parameters") for r in refs(op.get(part, {}))], schemas)
outputs = reach([r for op in operations for r in refs(op.get("responses", {}).get(next(iter(op.get("responses", {})), ""), {}))
                 if not r.startswith("HTTPValidationError")], schemas)
for name in outputs - inputs:
    properties = schemas[name].get("properties")
    if properties:
        schemas[name]["required"] = sorted(properties)

out = Path(__file__).resolve().parents[1] / "openapi.json"
out.write_text(json.dumps(spec, indent=1, sort_keys=True) + "\n", encoding="utf-8")
