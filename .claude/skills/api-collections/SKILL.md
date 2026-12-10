---
name: api-collections
description: "Make Postman-format collections (Insomnia, Bruno and Requestly import them) from a service's OpenAPI and from journey evidence: chained ids, tests, no secrets."
version: 1.0.0
---

# Collections for an API client, from what the code already says

A hand-made collection drifts from the API within a sprint, and it fills up with tokens and real ids that
then get shared. These collections are made from two things the build already has, so making them again
is one command, and nothing real goes in them.

```
python ~/.claude/skills/api-collections/scripts/make_collections.py openapi \
    visits=src/Visits.Api/swagger.json refunds=src/Refunds.Api/swagger.json \
    --out collections --header X-Caller-Id
python ~/.claude/skills/api-collections/scripts/make_collections.py journeys TestResults/journeys \
    --out collections --header X-Caller-Id --service visits=visits.dev.example.test
```

## What comes out

- **One collection per service** (`<service>.postman_collection.json`), from its OpenAPI document (the
  file the build exports, or what `/swagger/v1/swagger.json` serves):
  - a folder per tag, a request per operation, named by its summary;
  - path parameters as variables, required query parameters on, optional ones listed but off;
  - a JSON body built from the request schema: the schema's example, default or first enum value, else a
    value of the right type inside its limits;
  - two tests on each request: the status is one the operation documents as a success, and the body
    matches the documented schema (every `$ref` inlined, only JSON Schema's own keywords, so any client's
    validator takes it).
- **One collection of the journeys** (`journeys.postman_collection.json`), from the evidence files the
  journeys write (`testing-integration`, `references/journeys.md`): a folder per journey, its calls in
  order, each checked for the status it got. An id that one call's answer gave and a later call sent (in
  the path, the query or the body) is chained: the first call saves it, the later one uses it. `--service
  NAME=HOST` says which service a host is; without it, the host's first label names it.
- **One environment** (`environment.postman_environment.json`) with every variable the collections use:
  each service's base address, each header, each path parameter. Every value is empty. Each run adds to it,
  so the two commands share one file.

## Nothing real goes in

- Every header in the evidence except Accept and Content-Type becomes a variable: the caller's id, a
  token, a key. `--header` adds a header every request sends (the caller, the language).
- A host is never written: a service's address is the variable `<service>_baseUrl`.
- The environment's values are filled in on the developer's machine, in the client, never in the repo. A
  value a run sets (a chained id) lives on the collection, because an environment value would win over it.
- Request bodies from evidence are what the journey sent, with masked fields left as `{{masked}}`. Journeys
  run on test data only (`testing-integration`), and a test account's id in a header is already a variable.

## Which client

The format is Postman's collection v2.1. Postman runs it as it is, scripts included. Insomnia, Bruno and
Requestly import it: requests, folders, headers, bodies and variables come across in each; the test scripts
(`pm.test`, `pm.collectionVariables`) run in Bruno, which supports the `pm` calls these use, and may need
rewriting in the others. Pick the team's client, then check one imported collection runs before sharing.

## Checking it

`tests/collections` makes both collections for a small API it starts in the test, fills in the
environment, and runs them with newman (Postman's command-line runner): the journey books a visit and reads
it back through the chained id, and every request passes its status and schema tests. A second run with the
API answering outside its schema fails on the schema test, so the test can fail. It reads files and writes
files; it never calls an API itself.

## Rules

- Make the collections again after a change to the API, don't edit them by hand: what's generated is the
  truth, and an edit is lost on the next run.
- Commit the collections and the empty environment if the team wants them in the repo; never commit a
  filled-in environment.
- Evidence files hold what a deployed environment answered: they stay on the developer's machine, and only
  the collection made from them is shared.
