"""Inventory documented OpenAPI routes without contacting APIs or resolving remote references."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from urllib.parse import unquote

METHODS = ("get", "put", "post", "delete", "options", "head", "patch", "trace", "query")
MAX_BYTES = 8 * 1024 * 1024


def obj(value):
    return value if isinstance(value, dict) else {}


def array(value):
    return value if isinstance(value, list) else []


def words(value, limit=500):
    return " ".join(value.split())[:limit] if isinstance(value, str) else ""


def strings(value):
    return [x for x in array(value) if isinstance(x, str)]


def resolve(root, value, warnings):
    seen = set()
    node = obj(value)
    while "$ref" in node:
        ref = node["$ref"]
        if not isinstance(ref, str) or not ref.startswith("#/"):
            warnings.add("External or invalid reference left unresolved.")
            return {}
        if ref in seen or len(seen) >= 24:
            warnings.add("Repeated or over-deep local reference left unresolved.")
            return {}
        seen.add(ref)
        pointed = root
        for segment in unquote(ref[2:]).split("/"):
            key = segment.replace("~1", "/").replace("~0", "~")
            if isinstance(pointed, list) and key.isdecimal() and len(key) < 9 and int(key) < len(pointed):
                pointed = pointed[int(key)]
            else:
                pointed = obj(pointed).get(key)
        if not isinstance(pointed, dict):
            warnings.add("Local reference did not resolve to an object.")
            return {}
        node = pointed
    return node


def security(spec, operation):
    source = "operation" if "security" in operation else "global"
    chosen = operation.get("security", spec.get("security"))
    if not isinstance(chosen, list):
        return {"source": "undocumented", "alternatives": []}
    if not chosen:
        return {"source": source, "alternatives": [{}]}
    return {"source": source, "alternatives": [
        {str(name): strings(scopes) for name, scopes in mode.items()}
        for mode in chosen if isinstance(mode, dict)
    ]}


def document_map(spec):
    if not isinstance(spec, dict) or not (
        str(spec.get("openapi", "")).startswith("3.") or spec.get("swagger") == "2.0"
    ):
        raise ValueError("Expected an OpenAPI 3.x or Swagger 2.0 document")
    if not isinstance(spec.get("paths"), dict):
        raise ValueError("The spec has no paths object")
    warnings = set()
    endpoints = []
    for path, path_item in sorted(spec["paths"].items(), key=lambda pair: str(pair[0])):
        if not isinstance(path, str) or not path.startswith("/"):
            continue
        item = resolve(spec, path_item, warnings)
        for method in METHODS:
            operation = item.get(method)
            if not isinstance(operation, dict):
                continue
            params = {}
            body = None
            for raw in array(item.get("parameters")) + array(operation.get("parameters")):
                p = resolve(spec, raw, warnings)
                name, location = words(p.get("name"), 120), words(p.get("in"), 25)
                if not name or not location:
                    continue
                schema = obj(p.get("schema"))
                item_p = {"name": name, "in": location, "required": p.get("required") is True or location == "path"}
                if "$ref" in schema and str(schema["$ref"]).startswith("#/"):
                    item_p["schema_ref"] = words(schema["$ref"], 200)
                schema_resolved = resolve(spec, schema, warnings)
                kind = schema_resolved.get("type", p.get("type"))
                if isinstance(kind, (str, list)):
                    item_p["type"] = kind
                if location == "body":
                    body = {"required": item_p["required"], "formats": strings(operation.get("consumes", spec.get("consumes")))}
                    if "schema_ref" in item_p:
                        body["schema_ref"] = item_p["schema_ref"]
                else:
                    params[(location, name)] = item_p
            if "requestBody" in operation:
                request = resolve(spec, operation["requestBody"], warnings)
                body = {"required": request.get("required") is True, "formats": sorted(obj(request.get("content")))} if request else {"unresolved": True}
            responses = {}
            for code, raw in obj(operation.get("responses")).items():
                reply = resolve(spec, raw, warnings)
                responses[str(code)] = {
                    "description": words(reply.get("description")),
                    "formats": sorted(obj(reply.get("content"))) or strings(operation.get("produces", spec.get("produces"))),
                    "unresolved": not bool(reply),
                }
            endpoints.append({
                "method": method.upper(), "path": path, "operation_id": words(operation.get("operationId"), 180),
                "summary": words(operation.get("summary")) or words(operation.get("description")),
                "tags": strings(operation.get("tags")), "deprecated": operation.get("deprecated") is True,
                "security": security(spec, operation), "parameters": list(params.values()),
                "body": body, "responses": responses,
            })
    if spec.get("webhooks") or any(obj(obj(p).get(m)).get("callbacks") for p in spec["paths"].values() for m in METHODS):
        warnings.add("Webhooks and callbacks are not inventoried as inbound API paths.")
    info = obj(spec.get("info"))
    return {"api": words(info.get("title")) or "Untitled API", "version": words(info.get("version")),
            "count": len(endpoints), "warnings": sorted(warnings), "endpoints": endpoints}


def markdown(result):
    def cell(value):
        return words(str(value), 2048).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("|", "&#124;").replace("[", "&#91;").replace("]", "&#93;")
    lines = ["# " + cell(result["api"]), "", f"Documented endpoints: {result['count']}", "",
             "| Method | Path | Purpose | Auth | Required inputs | Body formats | Responses |",
             "|---|---|---|---|---|---|---|"]
    for e in result["endpoints"]:
        auth = "undocumented" if e["security"]["source"] == "undocumented" else " OR ".join(
            " + ".join(option.keys()) or "anonymous" for option in e["security"]["alternatives"]
        ) or "unclear"
        required = [p["in"] + ":" + p["name"] for p in e["parameters"] if p["required"]]
        body = e["body"] or {}
        if body.get("required"):
            required.append("request body")
        purpose = e["summary"] or "Not documented"
        if e["deprecated"]:
            purpose = "DEPRECATED: " + purpose
        lines.append("| " + " | ".join(cell(v) for v in (e["method"], e["path"], purpose, auth, ", ".join(required), ", ".join(body.get("formats", [])), ", ".join(e["responses"]))) + " |")
    lines.extend(["", *("- " + w for w in result["warnings"])])
    return "\n".join(lines)


def load(path):
    with path.open("rb") as f:
        data = f.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("Spec exceeds the 8 MiB input limit")
    if path.suffix.lower() in {".yaml", ".yml"}:
        try:
            import yaml
        except ImportError as exc:
            raise ValueError("YAML needs PyYAML; provide a JSON export or use an environment with PyYAML installed") from exc
        try:
            return yaml.safe_load(data)
        except yaml.YAMLError as exc:
            raise ValueError("Invalid YAML") from exc
    return json.loads(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path, help="local OpenAPI JSON or YAML file, not a URL")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    args = parser.parse_args()
    try:
        result = document_map(load(args.file))
        print(json.dumps(result, ensure_ascii=True, indent=2) if args.format == "json" else markdown(result))
    except (OSError, ValueError, RecursionError) as exc:
        parser.exit(2, f"Cannot map API specification: {exc}\n")


if __name__ == "__main__":
    main()
