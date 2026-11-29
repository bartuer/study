#!/usr/bin/env python3
"""Embed a validated deck in one standalone HTML file, without dependencies."""
import argparse
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "__STUDY_DECK_JSON__"


def validate(value, schema, path="deck"):
    """Validate the small JSON Schema vocabulary used by deck.schema.json."""
    kinds = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}
    allowed = schema.get("type", [])
    allowed = [allowed] if isinstance(allowed, str) else allowed
    if allowed and not any(isinstance(value, kinds[k]) for k in allowed):
        raise ValueError(f"{path}: expected {'/'.join(allowed)}")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError(f"{path}: unsupported value")
    if isinstance(value, str):
        if len(value.strip()) < schema.get("minLength", 0):
            raise ValueError(f"{path}: empty string")
        if "pattern" in schema and not re.search(schema["pattern"], value):
            raise ValueError(f"{path}: invalid format")
    if isinstance(value, dict):
        props = schema.get("properties", {})
        missing = set(schema.get("required", [])) - value.keys()
        extra = value.keys() - props.keys()
        if missing or (extra and schema.get("additionalProperties") is False):
            raise ValueError(f"{path}: missing={sorted(missing)}, unknown={sorted(extra)}")
        for key, child in value.items():
            if key in props:
                validate(child, props[key], f"{path}.{key}")
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            raise ValueError(f"{path}: too few items")
        if schema.get("uniqueItems") and len({json.dumps(v, sort_keys=True) for v in value}) != len(value):
            raise ValueError(f"{path}: duplicate values")
        for i, child in enumerate(value):
            validate(child, schema.get("items", {}), f"{path}[{i}]")


def generate(template, deck, student=None):
    deck = dict(deck)
    if student is not None:
        deck["student"] = student
    validate(deck, json.loads((ROOT / "templates/deck.schema.json").read_text()))
    seen = set()
    for item in deck["items"]:
        if item["item"] in seen:
            raise ValueError("deck: duplicate item key")
        seen.add(item["item"])
        if deck["mode"] == "choice" and item["expected"] not in item.get("choices", []):
            raise ValueError("deck: each choice item must offer its expected answer")
    return embed(template, deck)


def embed(template, data):
    """Put any JSON value into the template's one token (also used for the root map, plan 04 D.1)."""
    if template.count(TOKEN) != 1:
        raise ValueError(f"template must contain exactly one {TOKEN}")
    # HTML parses script closing tags even inside application/json.
    text = json.dumps(data, ensure_ascii=True, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    return template.replace(TOKEN, text)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("template")
    parser.add_argument("data", type=Path)
    parser.add_argument("--student")
    parser.add_argument("--raw", action="store_true", help="embed DATA as-is (no deck schema), e.g. the root map")
    parser.add_argument("-o", "--output", required=True, type=Path)
    args = parser.parse_args()
    template = Path(args.template)
    if not template.exists():
        template = ROOT / "templates" / (args.template + ".html")
    try:
        data = json.loads(args.data.read_text(encoding="utf-8"))
        text = template.read_text(encoding="utf-8")
        html = embed(text, data) if args.raw else generate(text, data, args.student)
        args.output.write_text(html, encoding="utf-8")
    except (OSError, ValueError, TypeError) as error:
        print(f"gen: {error}", file=sys.stderr)
        return 2
    print(f"gen: {args.output} ({len(html.encode('utf-8'))} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
