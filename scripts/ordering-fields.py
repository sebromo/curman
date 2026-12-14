"""Writes the sortable fields of every list endpoint, taken from the OpenAPI schema.

Usage: ordering-fields.py openapi/schema.yaml frontend/src/shared/api/ordering.json
The frontend's tables use it to offer sorting only on columns the API can sort.
"""

import json
import sys
from pathlib import Path

import yaml


def main(schema_path: str, out_path: str) -> None:
    schema = yaml.safe_load(Path(schema_path).read_text(encoding="utf-8"))
    result: dict[str, list[str]] = {}
    for path, operations in sorted(schema["paths"].items()):
        for param in operations.get("get", {}).get("parameters", []):
            if param.get("name") == "ordering" and "enum" in param.get("schema", {}):
                result[path] = sorted(v for v in param["schema"]["enum"] if not v.startswith("-"))
    Path(out_path).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
