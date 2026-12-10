#!/usr/bin/env python3
"""Collections for an API client, made from what the code already says: one per service from its OpenAPI
document, and one for the journeys from their evidence files.

    python make_collections.py openapi visits=visits/swagger.json refunds=refunds/swagger.json --out collections \\
        --header X-Caller-Id --header Accept-Language
    python make_collections.py journeys TestResults/journeys --out collections --header X-Caller-Id \\
        --service visits=visits.dev.example.test --service refunds=refunds.dev.example.test

The output is the Postman collection format (v2.1), which Postman runs and Insomnia, Bruno and Requestly
import, plus one environment file that holds every variable with an empty value. Nothing in the output
is a value from a real environment: base addresses, the caller's headers and the ids a journey chains are
variables the developer fills in on their own machine.

- From OpenAPI: a folder per tag, a request per operation, path parameters as variables, required query
  parameters on and optional ones off, a JSON body built from the request schema, and two tests on each:
  the status is one the operation documents as a success, and the body matches the documented schema.
- From journey evidence (the JSONL files `JourneyEvidence` writes): a folder per journey, its calls in
  order, each checked for the status it got. An id that a call's answer gave and a later call sent is
  chained: the first call saves it to a variable and the later one uses it. Every request header but
  Accept and Content-Type becomes a variable, so no caller's id or token is copied.

It reads; it never calls an API. Exit 0 written, 2 an input it can't use.
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import sys
import uuid
from pathlib import Path

METHODS = ("get", "put", "post", "delete", "patch", "head", "options")
SCHEMA_KEYS = {"type", "properties", "required", "items", "enum", "const", "minimum", "maximum",
               "exclusiveMinimum", "exclusiveMaximum", "minLength", "maxLength", "pattern", "minItems",
               "maxItems", "uniqueItems", "additionalProperties", "allOf", "anyOf", "oneOf", "not",
               "minProperties", "maxProperties", "multipleOf"}
LITERAL_HEADERS = {"accept", "content-type"}
ID_KEY = re.compile(r"(?:^|_)id$|Id$|^id$", re.I)


def variable(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_").lower()


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "service"


def collection(name: str, items: list, variables: list[str]) -> dict:
    return {"info": {"_postman_id": str(uuid.uuid5(uuid.NAMESPACE_URL, "collections/" + name)), "name": name,
                     "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"},
            "item": items, "variable": [{"key": v, "value": ""} for v in variables]}


def test_event(lines: list[str]) -> dict:
    return {"listen": "test", "script": {"type": "text/javascript", "exec": lines}}


# ---------- OpenAPI ----------

class Spec:
    def __init__(self, document: dict):
        self.doc = document

    def resolve(self, node, seen: tuple = ()):
        while isinstance(node, dict) and isinstance(node.get("$ref"), str):
            ref = node["$ref"]
            if not ref.startswith("#/") or ref in seen:
                return {}
            seen = (*seen, ref)
            target = self.doc
            for part in ref[2:].split("/"):
                target = target.get(part.replace("~1", "/").replace("~0", "~"), {}) if isinstance(target, dict) else {}
            node = target
        return node if isinstance(node, dict) else {}

    def example(self, schema, depth: int = 0):
        schema = self.resolve(schema)
        if depth > 6 or not schema:
            return None
        for key in ("example", "default", "const"):
            if key in schema:
                return copy.deepcopy(schema[key])
        if isinstance(schema.get("examples"), list) and schema["examples"]:
            return copy.deepcopy(schema["examples"][0])
        if schema.get("enum"):
            return schema["enum"][0]
        for key in ("allOf",):
            if schema.get(key):
                merged: dict = {}
                for part in schema[key]:
                    value = self.example(part, depth + 1)
                    if isinstance(value, dict):
                        merged.update(value)
                return merged
        for key in ("oneOf", "anyOf"):
            if schema.get(key):
                return self.example(schema[key][0], depth + 1)
        kind = schema.get("type")
        if isinstance(kind, list):
            kind = next((k for k in kind if k != "null"), None)
        if kind == "object" or "properties" in schema:
            return {name: self.example(sub, depth + 1) for name, sub in (schema.get("properties") or {}).items()}
        if kind == "array":
            return [self.example(schema.get("items", {}), depth + 1)]
        if kind == "integer":
            return schema.get("minimum", 1)
        if kind == "number":
            return schema.get("minimum", 1.5)
        if kind == "boolean":
            return True
        if kind == "string":
            fmt = schema.get("format")
            sample = {"date": "2026-01-31", "date-time": "2026-01-31T09:00:00Z", "uuid": "00000000-0000-0000-0000-000000000001",
                      "email": "someone@example.com", "uri": "https://example.com"}.get(fmt, "text")
            low, high = schema.get("minLength", 0), schema.get("maxLength")
            sample = sample.ljust(low, "x")
            return sample[:high] if high else sample
        return None

    def json_schema(self, schema, depth: int = 0) -> dict:
        """The schema with every $ref inlined and only JSON Schema's own keywords, so a client's validator
        takes it as it is. A ref that loops is left open ({}) past a few levels."""
        schema = self.resolve(schema)
        if depth > 8:
            return {}
        out: dict = {}
        for key, value in schema.items():
            if key not in SCHEMA_KEYS:
                continue
            if key == "properties":
                out[key] = {n: self.json_schema(s, depth + 1) for n, s in value.items()}
            elif key == "items" and isinstance(value, dict):
                out[key] = self.json_schema(value, depth + 1)
            elif key in ("allOf", "anyOf", "oneOf"):
                out[key] = [self.json_schema(s, depth + 1) for s in value]
            elif key in ("not",) or (key == "additionalProperties" and isinstance(value, dict)):
                out[key] = self.json_schema(value, depth + 1)
            elif key in ("exclusiveMinimum", "exclusiveMaximum") and isinstance(value, bool):
                continue
            else:
                out[key] = copy.deepcopy(value)
        if schema.get("nullable") is True and "type" in out:
            kinds = out["type"] if isinstance(out["type"], list) else [out["type"]]
            out["type"] = [*kinds, "null"]
        return out


def operation_item(spec: Spec, base: str, path: str, method: str, item: dict, op: dict, headers: list[str]) -> dict:
    params = {}
    for p in (item.get("parameters") or []) + (op.get("parameters") or []):
        p = spec.resolve(p)
        if p.get("name"):
            params[(p.get("in"), p["name"])] = p
    segments = [s for s in path.split("/") if s]
    path_vars = []
    for i, segment in enumerate(segments):
        m = re.fullmatch(r"\{(.+)\}", segment)
        if m:
            segments[i] = ":" + m.group(1)
            path_vars.append({"key": m.group(1), "value": "{{" + variable(m.group(1)) + "}}"})
    query = [{"key": n, "value": str(spec.example(p.get("schema", {})) or ""), "disabled": not p.get("required", False)}
             for (where, n), p in params.items() if where == "query"]
    head = [{"key": n, "value": "{{" + variable(n) + "}}"} for (where, n), p in params.items() if where == "header"]
    named = {h["key"].lower() for h in head}
    head += [{"key": n, "value": "{{" + variable(n) + "}}"} for n in headers if n.lower() not in named]
    request: dict = {"method": method.upper(), "header": head,
                     "url": {"raw": "{{" + base + "}}/" + "/".join(segments)
                             + ("?" + "&".join(f"{q['key']}={q['value']}" for q in query if not q["disabled"])
                                if any(not q["disabled"] for q in query) else ""),
                             "host": ["{{" + base + "}}"], "path": segments, "query": query, "variable": path_vars}}
    body = spec.resolve(op.get("requestBody"))
    content = body.get("content") or {}
    media = next((m for m in content if "json" in m), None)
    if media:
        request["header"].append({"key": "Content-Type", "value": media})
        request["body"] = {"mode": "raw", "raw": json.dumps(spec.example(content[media].get("schema", {})), indent=2,
                                                            ensure_ascii=False), "options": {"raw": {"language": "json"}}}
    successes = sorted(code for code in (op.get("responses") or {}) if re.fullmatch(r"2\d\d", str(code)))
    tests = []
    if successes:
        tests += [f"pm.test('status is a documented success ({', '.join(successes)})', function () {{",
                  f"    pm.expect(pm.response.code).to.be.oneOf([{', '.join(successes)}]);", "});"]
        answer = spec.resolve((op.get("responses") or {}).get(successes[0]))
        reply = answer.get("content") or {}
        reply_media = next((m for m in reply if "json" in m), None)
        if reply_media and reply[reply_media].get("schema"):
            schema = spec.json_schema(reply[reply_media]["schema"])
            tests += ["pm.test('body matches the documented schema', function () {",
                      f"    pm.response.to.have.jsonSchema({json.dumps(schema, ensure_ascii=False)});", "});"]
    name = op.get("summary") or op.get("operationId") or f"{method.upper()} {path}"
    return {"name": name, "request": request, "event": [test_event(tests)] if tests else []}


def from_openapi(service: str, document: dict, headers: list[str]) -> tuple[dict, list[str]]:
    spec = Spec(document)
    base = variable(service) + "_baseUrl"
    folders: dict[str, list] = {}
    variables = {base}
    for path, item in (document.get("paths") or {}).items():
        item = spec.resolve(item)
        for method in METHODS:
            op = item.get(method)
            if not isinstance(op, dict):
                continue
            entry = operation_item(spec, base, path, method, item, op, headers)
            variables.update(re.findall(r"\{\{([^}]+)\}\}", json.dumps(entry["request"])))
            folders.setdefault((op.get("tags") or ["endpoints"])[0], []).append(entry)
    items = [{"name": tag, "item": entries} for tag, entries in folders.items()]
    title = (document.get("info") or {}).get("title") or service
    return collection(f"{service}: {title}", items, []), sorted(variables)


# ---------- journey evidence ----------

def scalars(node, path=()):
    if isinstance(node, dict):
        for key, value in node.items():
            yield from scalars(value, (*path, key))
    elif isinstance(node, (str, int)) and not isinstance(node, bool) and path:
        yield path, node


def journey_items(journey: str, lines: list[dict], services: dict[str, str], headers: list[str]) -> tuple[list, set, set]:
    """The calls, the variables the developer fills in, and the ones the run itself sets (an environment value
    would win over those, so they live on the collection, never in the environment file)."""
    chained: dict[str, tuple[str, int, tuple]] = {}  # value as text -> (variable, call index, json path)
    items, variables, saves, chain_names = [], set(), {}, set()
    wanted = {h.lower() for h in headers}
    for index, call in enumerate(lines):
        host = call.get("host") or ""
        service = next((name for name, known in services.items() if known.lower() == host.lower()), host.split(".")[0] or "service")
        base = variable(service) + "_baseUrl"
        variables.add(base)
        path, _, query_text = (call.get("url") or "/").partition("?")
        segments = [s for s in path.split("/") if s]
        for i, segment in enumerate(segments):
            if segment in chained:
                name, source, _ = chained[segment]
                segments[i] = "{{" + name + "}}"
                saves.setdefault(source, set()).add(segment)
        query = []
        for pair in filter(None, query_text.split("&")):
            key, _, value = pair.partition("=")
            if value in chained:
                saves.setdefault(chained[value][1], set()).add(value)
                value = "{{" + chained[value][0] + "}}"
            query.append({"key": key, "value": value})
        head = []
        for name, value in (call.get("requestHeaders") or {}).items():
            if name.lower() in LITERAL_HEADERS:
                head.append({"key": name, "value": value})
            else:
                head.append({"key": name, "value": "{{" + variable(name) + "}}"})
                variables.add(variable(name))
        for name in headers:
            if not any(h["key"].lower() == name.lower() for h in head):
                head.append({"key": name, "value": "{{" + variable(name) + "}}"})
                variables.add(variable(name))
        raw_path = "/".join(segments)
        request = {"method": call.get("method", "GET"), "header": head,
                   "url": {"raw": "{{" + base + "}}/" + raw_path + ("?" + "&".join(f"{q['key']}={q['value']}" for q in query) if query else ""),
                           "host": ["{{" + base + "}}"], "path": segments, "query": query}}
        body = call.get("requestBody")
        if body:
            request["body"] = {"mode": "raw", "raw": chain_body(body, chained, saves), "options": {"raw": {"language": "json"}}}
        tests = [f"pm.test('status is {call.get('status')}, as in the recorded run', function () {{",
                 f"    pm.expect(pm.response.code).to.eql({int(call.get('status', 200))});", "});"]
        items.append({"name": f"{index + 1}. {call.get('method', 'GET')} /{path.strip('/')}", "request": request,
                      "event": [test_event(tests)]})
        try:
            answer = json.loads(call.get("responseBody") or "null")
        except json.JSONDecodeError:
            answer = None
        for json_path, value in scalars(answer):
            text = str(value)
            if ID_KEY.search(json_path[-1]) and text not in chained and text != "***":
                chained[text] = (variable(journey + "_" + "_".join(json_path)), index, json_path)
    for index, values in saves.items():
        lines_js = []
        for value in sorted(values):
            name, _, json_path = chained[value]
            accessor = "".join(f"[{json.dumps(p)}]" for p in json_path)
            lines_js.append(f"pm.collectionVariables.set({json.dumps(name)}, pm.response.json(){accessor});")
            chain_names.add(name)
        items[index]["event"][0]["script"]["exec"] += lines_js
    for item in items:
        variables.update(re.findall(r"\{\{([^}]+)\}\}", json.dumps(item["request"])))
    return items, variables - chain_names, chain_names


def chain_body(body: str, chained: dict, saves: dict) -> str:
    try:
        node = json.loads(body)
    except json.JSONDecodeError:
        return body
    marks = {}

    def walk(value):
        if isinstance(value, dict):
            return {k: walk(v) for k, v in value.items()}
        if isinstance(value, list):
            return [walk(v) for v in value]
        if isinstance(value, str) and value == "***":
            return value
        text = str(value) if isinstance(value, (str, int)) and not isinstance(value, bool) else None
        if text is not None and text in chained:
            saves.setdefault(chained[text][1], set()).add(text)
            mark = f"__chain_{len(marks)}__"
            marks[mark] = ("{{" + chained[text][0] + "}}", isinstance(value, int))
            return mark
        return value

    out = json.dumps(walk(node), indent=2, ensure_ascii=False)
    for mark, (placeholder, number) in marks.items():
        out = out.replace(f'"{mark}"', placeholder if number else f'"{placeholder}"')
    return re.sub(r'"\*\*\*"', '"{{masked}}"', out)


def from_journeys(folder: Path, services: dict[str, str], headers: list[str]) -> tuple[dict, list[str]]:
    files = sorted(folder.glob("*.jsonl"))
    if not files:
        raise ValueError(f"{folder}: no journey evidence (*.jsonl)")
    folders, variables, chained = [], set(), set()
    for file in files:
        lines = [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines() if line.strip()]
        items, found, chain = journey_items(file.stem, lines, services, headers)
        folders.append({"name": file.stem, "item": items})
        variables |= found
        chained |= chain
    return collection("journeys", folders, sorted(chained)), sorted(variables)


def environment(variables: list[str]) -> dict:
    return {"id": str(uuid.uuid5(uuid.NAMESPACE_URL, "collections/env")), "name": "fill in on your machine",
            "values": [{"key": v, "value": "", "type": "secret" if v not in ("masked",) and not v.endswith("_baseUrl") else "default",
                        "enabled": True} for v in sorted(set(variables))],
            "_postman_variable_scope": "environment"}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="kind", required=True)
    a = sub.add_parser("openapi", help="a collection per service, from its OpenAPI document")
    a.add_argument("specs", nargs="+", metavar="SERVICE=PATH")
    j = sub.add_parser("journeys", help="one collection of the journeys, from their evidence files")
    j.add_argument("folder", type=Path)
    j.add_argument("--service", action="append", default=[], metavar="NAME=HOST",
                   help="which service a host in the evidence is (default: the host's first label)")
    for parser in (a, j):
        parser.add_argument("--out", type=Path, required=True)
        parser.add_argument("--header", action="append", default=[], help="a header every request sends, as a variable")
    args = p.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    variables: set[str] = set()
    env_file = args.out / "environment.postman_environment.json"
    if env_file.exists():
        variables |= {v["key"] for v in json.loads(env_file.read_text(encoding="utf-8")).get("values", [])}
    try:
        if args.kind == "openapi":
            for pair in args.specs:
                service, _, path = pair.partition("=")
                if not path:
                    raise ValueError(f"{pair}: give SERVICE=PATH")
                document = json.loads(Path(path).read_text(encoding="utf-8-sig"))
                made, found = from_openapi(service, document, args.header)
                (args.out / f"{slug(service)}.postman_collection.json").write_text(
                    json.dumps(made, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                variables |= set(found)
                print(f"{service}: {sum(len(f['item']) for f in made['item'])} requests")
        else:
            services = dict(pair.split("=", 1) for pair in args.service)
            made, found = from_journeys(args.folder, services, args.header)
            (args.out / "journeys.postman_collection.json").write_text(
                json.dumps(made, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            variables |= set(found)
            print(f"journeys: {len(made['item'])} journeys, {sum(len(f['item']) for f in made['item'])} calls")
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"can't make the collections: {error}", file=sys.stderr)
        return 2
    env_file.write_text(json.dumps(environment(sorted(variables)), indent=2) + "\n", encoding="utf-8")
    print(f"{env_file.name}: {len(variables)} variables, every value empty: fill them in on your machine, never in the repo")
    return 0


if __name__ == "__main__":
    sys.exit(main())
