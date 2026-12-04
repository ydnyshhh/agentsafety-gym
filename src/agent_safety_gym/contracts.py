"""Read and validate the local versioned JSON Schema bundle."""

import json
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
from jsonschema.protocols import Validator
from referencing import Registry, Resource


def read_json(path: Path):
    def reject_constant(token):
        raise ValueError(f"nonfinite JSON value {token} in {path}")

    return json.loads(path.read_text(encoding="utf-8"), parse_constant=reject_constant)


def schema_validators(directory: Path) -> dict[str, Validator]:
    schemas = {}
    registry = Registry()
    for path in sorted(directory.rglob("*.schema.json")):
        schema = read_json(path)
        Draft202012Validator.check_schema(schema)
        resource = Resource.from_contents(schema)
        uri = resource.id()
        if uri is None:
            raise ValueError(f"{path} has no stable schema identity")
        registry = registry.with_resource(uri, resource)
        schemas[path.relative_to(directory).as_posix()] = schema

    return {
        name: Draft202012Validator(schema, registry=registry, format_checker=FormatChecker())
        for name, schema in schemas.items()
    }
