"""make_collections.py: collections from an OpenAPI document and from journey evidence, run for real with newman
against a small API in this process when newman is there (CI installs it from tools/ci/newman)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / ".claude/skills/api-collections/scripts"))
import make_collections as col  # noqa: E402

CALLER = "1000000001"
SPEC = {
    "openapi": "3.1.0",
    "info": {"title": "Visits", "version": "1"},
    "paths": {
        "/visits": {
            "get": {"tags": ["visits"], "summary": "Visits at a clinic",
                    "parameters": [{"name": "clinicId", "in": "query", "required": True, "schema": {"type": "integer", "example": 7}},
                                   {"name": "page", "in": "query", "schema": {"type": "integer"}}],
                    "responses": {"200": {"description": "Found", "content": {"application/json": {"schema": {
                        "type": "array", "items": {"$ref": "#/components/schemas/Visit"}}}}}}},
            "post": {"tags": ["visits"], "summary": "Book a visit",
                     "requestBody": {"required": True, "content": {"application/json": {"schema": {"$ref": "#/components/schemas/NewVisit"}}}},
                     "responses": {"201": {"description": "Booked", "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Visit"}}}},
                                   "400": {"description": "Invalid"}}},
        },
        "/visits/{visitId}": {
            "parameters": [{"name": "visitId", "in": "path", "required": True, "schema": {"type": "integer"}}],
            "get": {"tags": ["visits"], "summary": "One visit",
                    "responses": {"200": {"description": "The visit", "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Visit"}}}},
                                  "404": {"description": "Not yours, or none"}}},
        },
    },
    "components": {"schemas": {
        "NewVisit": {"type": "object", "required": ["clinicId", "day"],
                     "properties": {"clinicId": {"type": "integer"}, "day": {"type": "string", "format": "date"},
                                    "note": {"type": "string", "maxLength": 3, "nullable": True}}},
        "Visit": {"type": "object", "required": ["id", "status"], "example": None,
                  "properties": {"id": {"type": "integer"}, "status": {"type": "string", "enum": ["booked", "cancelled"]},
                                 "day": {"type": "string", "format": "date"}}},
    }},
}
SPEC["components"]["schemas"]["Visit"].pop("example")


class VisitsApi(BaseHTTPRequestHandler):
    visits: dict = {}
    status_word = "booked"

    def log_message(self, *args):
        pass

    def reply(self, status, body=None):
        data = json.dumps(body).encode() if body is not None else b""
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def caller_ok(self):
        if self.headers.get("X-Caller-Id") != CALLER:
            self.reply(401)
            return False
        return True

    def do_GET(self):
        if not self.caller_ok():
            return
        path, _, query = self.path.partition("?")
        if path == "/visits":
            if "clinicId=" not in query:
                return self.reply(400)
            return self.reply(200, list(self.visits.values()))
        visit = self.visits.get(path.rsplit("/", 1)[-1])
        return self.reply(200, visit) if visit else self.reply(404, {"title": "Not found"})

    def do_POST(self):
        if not self.caller_ok():
            return
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        if not isinstance(body.get("clinicId"), int) or "day" not in body:
            return self.reply(400)
        visit = {"id": 41, "status": self.status_word, "day": body["day"]}
        self.visits["41"] = visit
        return self.reply(201, visit)


EVIDENCE = [
    {"at": "2026-12-10T09:00:00.000Z", "method": "POST", "host": "visits.dev.example.test", "url": "/visits",
     "requestHeaders": {"X-Caller-Id": CALLER, "Accept": "application/json"},
     "requestBody": json.dumps({"clinicId": 7, "day": "2026-12-20"}), "status": 201, "responseHeaders": {},
     "responseBody": json.dumps({"id": 41, "status": "booked", "day": "2026-12-20"}), "ms": 12.0},
    {"at": "2026-12-10T09:00:01.000Z", "method": "GET", "host": "visits.dev.example.test", "url": "/visits/41",
     "requestHeaders": {"X-Caller-Id": CALLER}, "requestBody": None, "status": 200, "responseHeaders": {},
     "responseBody": json.dumps({"id": 41, "status": "booked"}), "ms": 5.0},
]


class FromOpenApi(unittest.TestCase):
    def setUp(self):
        self.made, self.variables = col.from_openapi("visits", SPEC, ["X-Caller-Id"])
        self.requests = {i["name"]: i for f in self.made["item"] for i in f["item"]}

    def test_from_openapi_EachOperationARequestInItsTagFolder(self):
        self.assertEqual(["visits"], [f["name"] for f in self.made["item"]])
        self.assertEqual({"Visits at a clinic", "Book a visit", "One visit"}, set(self.requests))

    def test_from_openapi_PathParameterIsAVariable_RequiredQueryOn_OptionalOff(self):
        one = self.requests["One visit"]["request"]["url"]
        self.assertEqual(["visits", ":visitId"], one["path"])
        self.assertEqual([{"key": "visitId", "value": "{{visitid}}"}], one["variable"])
        listing = self.requests["Visits at a clinic"]["request"]["url"]
        self.assertEqual({"clinicId": False, "page": True}, {q["key"]: q["disabled"] for q in listing["query"]})
        self.assertTrue(listing["raw"].endswith("/visits?clinicId=7"))

    def test_from_openapi_BodyBuiltFromTheSchema_WithinItsLimits(self):
        body = json.loads(self.requests["Book a visit"]["request"]["body"]["raw"])
        self.assertEqual({"clinicId": 1, "day": "2026-01-31", "note": "tex"}, body)

    def test_from_openapi_TestsTheDocumentedSuccessAndTheSchema_RefsInlined(self):
        script = "\n".join(self.requests["Book a visit"]["event"][0]["script"]["exec"])
        self.assertIn("oneOf([201])", script)
        self.assertIn('"enum": ["booked", "cancelled"]', script)
        self.assertNotIn("$ref", script)
        self.assertNotIn("format", script, "only JSON Schema's own keywords, so any client's validator takes it")

    def test_from_openapi_TheCallerIsAVariableNeverAValue(self):
        self.assertIn("x_caller_id", self.variables)
        self.assertIn("visits_baseUrl", self.variables)
        self.assertNotIn(CALLER, json.dumps(self.made))


class FromJourneys(unittest.TestCase):
    def setUp(self):
        self.items, self.variables, self.chained = col.journey_items("book-and-read", EVIDENCE, {"visits": "visits.dev.example.test"}, [])

    def test_journey_items_InOrder_EachCheckedForItsRecordedStatus(self):
        self.assertEqual(["1. POST /visits", "2. GET /visits/41"], [i["name"] for i in self.items])
        self.assertIn("to.eql(201)", "".join(self.items[0]["event"][0]["script"]["exec"]))

    def test_journey_items_AnIdTheFirstAnswerGave_IsChainedIntoTheLaterCall(self):
        self.assertEqual("{{visits_baseUrl}}/visits/{{book_and_read_id}}", self.items[1]["request"]["url"]["raw"])
        self.assertIn('pm.collectionVariables.set("book_and_read_id", pm.response.json()["id"]);',
                      self.items[0]["event"][0]["script"]["exec"])
        self.assertEqual({"book_and_read_id"}, self.chained)
        self.assertNotIn("book_and_read_id", self.variables, "an environment value would win over what the run sets")

    def test_journey_items_NoHeaderValueCopied_ServiceNamedNotItsHost(self):
        text = json.dumps(self.items)
        self.assertNotIn(CALLER, text)
        self.assertNotIn("dev.example.test", text)
        self.assertIn("x_caller_id", self.variables)


@unittest.skipUnless(os.environ.get("NEWMAN") or shutil.which("newman"), "newman not installed (CI installs it)")
class RunWithNewman(unittest.TestCase):
    """The collections are run for real: their requests reach a live API and their tests pass."""

    def run_both(self, status_word: str) -> dict:
        VisitsApi.visits, VisitsApi.status_word = {}, status_word
        server = ThreadingHTTPServer(("127.0.0.1", 0), VisitsApi)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        newman = os.environ.get("NEWMAN") or shutil.which("newman")
        with tempfile.TemporaryDirectory() as tmp:
            out, evidence = Path(tmp) / "out", Path(tmp) / "evidence"
            evidence.mkdir()
            (evidence / "book-and-read.jsonl").write_text("\n".join(json.dumps(e) for e in EVIDENCE) + "\n")
            spec = Path(tmp) / "visits.json"
            spec.write_text(json.dumps(SPEC))
            self.assertEqual(0, col.main(["journeys", str(evidence), "--out", str(out), "--service", "visits=visits.dev.example.test"]))
            self.assertEqual(0, col.main(["openapi", f"visits={spec}", "--out", str(out), "--header", "X-Caller-Id"]))
            env = json.loads((out / "environment.postman_environment.json").read_text())
            self.assertTrue(all(v["value"] == "" for v in env["values"]), "the environment file holds no values")
            # When the developer fills in the environment on their machine and runs them
            filled = {"visits_baseUrl": f"http://127.0.0.1:{server.server_address[1]}", "x_caller_id": CALLER,
                      "visitid": "41"}
            for v in env["values"]:
                v["value"] = filled.get(v["key"], "")
            (out / "filled.json").write_text(json.dumps(env))
            # Then the journey runs first (it books visit 41), and the service's own collection after it
            runs = {}
            for name in ("journeys", "visits"):
                runs[name] = subprocess.run([newman, "run", str(out / f"{name}.postman_collection.json"), "-e", str(out / "filled.json"),
                                             "--reporters", "cli", "--disable-unicode"], capture_output=True, text=True,
                                            shell=os.name == "nt")
            return runs

    def test_both_collections_RunGreenAgainstALiveApi(self):
        # Given a small visits API on a local port, and the collections made from its spec and a journey's evidence
        runs = self.run_both("booked")
        for name, done in runs.items():
            self.assertEqual(0, done.returncode, f"{name}: {done.stdout[-3000:]}{done.stderr[-1000:]}")
        self.assertEqual(3, runs["visits"].stdout.count("Pass  body matches the documented schema"), runs["visits"].stdout[-3000:])

    def test_visits_collection_AnAnswerOffItsSchema_FailsTheRun(self):
        # Given the API starts answering a status its contract doesn't list
        runs = self.run_both("moved")
        # Then the service's collection goes red on the schema test, not only on a status
        self.assertNotEqual(0, runs["visits"].returncode)
        self.assertIn("body matches the documented schema", runs["visits"].stdout.split("failure")[-1])


if __name__ == "__main__":
    unittest.main()
