"""Export contracts/openapi.json from ROUTES and the Pydantic wire models.

Run from backend: uv run --locked python scripts/export_openapi.py [--check]
Nothing is written unless every check in problems() passes.
"""

import argparse
import json
import math
import re
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError
from pydantic.json_schema import models_json_schema

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.contracts import common as c  # noqa: E402
from app.contracts.investigations import CompactReport  # noqa: E402
from app.contracts.routes import PORTFOLIO_WORKFLOWS, PREFIX, ROUTES, Route  # noqa: E402

Json = dict[str, Any]
OUTPUT = ROOT / "contracts/openapi.json"
EXAMPLES = ROOT / "contracts/examples"
REF = "#/components/schemas/"

INFO = {
    "title": "QUANTORA API",
    "version": "1.0.0-draft.6",
    "description": (
        "DRAFT. This contract is not frozen, and handler-to-schema parity is pending because no "
        "handlers exist yet. Generated from the Pydantic wire models. Simulation only.\n\n"
        "Paths include /api/v1. Set the client base URL to the origin only and join it to a path or "
        "to stream_url without adding the prefix again.\n\n"
        "Money is a decimal string in INR, never a JSON number. A required field that is null is "
        "known but unavailable, never zero. An optional field is omitted and never null. JSON "
        "bodies are limited to 64 KiB. Send exactly one credential, either a bearer JWT or "
        "X-API-Key. Supplying both is a 401. For these two schemes the names in each security "
        "requirement are the scopes the principal must hold.\n\n"
        "A payload that matches these schemas can still be rejected with 422. The server also "
        "rejects impossible dates such as 2026-02-30 and integers written with a decimal point, and "
        "enforces rules that relate several fields. JSON Schema cannot express those. Impossible "
        "times such as 2026-12-15T25:00:00Z, 24:00 and leap seconds fail both the pattern and the "
        "server check.\n\n"
        "Instants run from 0001-01-01T00:00:00Z to 9999-12-31T18:29:59.999999Z, so that each one "
        "converts to UTC and to Asia/Kolkata. Text cannot contain U+0000 or a lone surrogate. "
        "Where a payload carries both quantity and price, their product, and the purchases and "
        "proceeds of one trade, cannot exceed 99999999999999.999999.\n\n"
        f"Array limits are safety bounds, not page sizes. They are {c.MAX_RECORDS:,} for cited "
        f"sources, fills and positions, {c.MAX_LINES:,} for findings, sessions and text lists, and "
        "100 for a trade selection or page. A producer that would exceed one reports failed work. "
        "It never truncates."
    ),
}

# "METHOD path": (operationId, description)
OPERATIONS = {
    "GET /health": ("getHealth", "Readiness of mandatory persistence and quota enforcement."),
    "POST /auth/token": ("createToken", "Local login. The same 401 covers unknown users."),
    "GET /portfolio": (
        "getPortfolio",
        "Account snapshot, before fees. Totals are null when marks are missing.",
    ),
    "GET /trades": ("listTrades", "Trades with fills, by opened_at then trade_id, descending."),
    "POST /rules": ("createRuleVersion", "Confirm a complete, immutable rule version."),
    "POST /paper/previews": (
        "createPaperPreview",
        "Check a simulated order. Domain violations are a 200 with null preview_id.",
    ),
    "POST /paper/orders": (
        "createPaperOrder",
        "Confirm a preview. An identical retry returns the original receipt with 201.",
    ),
    "POST /paper/advance": (
        "advancePaperClock",
        "Move the simulation clock forward. A retry with the same key returns the stored outcome.",
    ),
    "POST /investigations": (
        "createInvestigation",
        f"Queue an investigation. {', '.join(sorted(PORTFOLIO_WORKFLOWS))} also require "
        "portfolio:read.",
    ),
    "GET /investigations/{id}": (
        "getInvestigation",
        "Current state or report. Completed and partial reports carry workflow_results with one "
        "outcome per selected workflow. Partial means some required work failed and verified "
        "results survived. Findings name no trade, so a report holds at most one core amount of "
        "each kind: gross_pnl, planned_risk, limit_excess and loss_beyond_plan. Amounts for each "
        "trade are in workflow_results.",
    ),
    "GET /investigations/{id}/events": (
        "streamInvestigationEvents",
        "Progress stream. The request must send Accept: text/event-stream. Use authenticated "
        "fetch. Closing the stream does not cancel the investigation.",
    ),
    "POST /investigations/{id}/clarify": (
        "clarifyInvestigation",
        "Answer the requested field only. At most two clarification cycles.",
    ),
    "POST /investigations/{id}/cancel": (
        "cancelInvestigation",
        "Send no body. Repeating it on a terminal investigation preserves that state.",
    ),
    "GET /market/instruments": (
        "listInstruments",
        "Instruments with stored market data in the account's dataset, by symbol then "
        "instrument_id. Never shortened: more than 100 matches is a 422 on symbol_prefix.",
    ),
    "GET /market/candles": (
        "listCandles",
        "One series of closed bars, ascending by close, from stored observations only. No bar "
        "closed or became available after as_of. A null series means that no bar of this "
        "interval is visible at as_of. A series with no bars means that none closed in the "
        "requested dates. Missing bars are left out and never filled. No value means live.",
    ),
}

ERRORS = {
    401: "Missing, invalid or ambiguous credential.",
    403: "The credential lacks a required scope.",
    404: "Missing or foreign object, or a malformed id. The cases are indistinguishable.",
    409: "State conflict.",
    413: "Body larger than 64 KiB.",
    422: "Invalid input. Only code VALIDATION_ERROR may include the optional fields array.",
    429: "RATE_LIMITED. Retry-After gives the wait in seconds.",
    500: "Unexpected failure. Reconcile uncertain writes before retrying.",
    503: "A required dependency is unavailable. Reconcile uncertain writes before retrying.",
}

# Documented statuses that errors() cannot derive from the shape of the route.
EXTRA_ERRORS: dict[str, dict[int, str]] = {
    "createToken": {401: "Unknown user or bad password, indistinguishable.", 429: ERRORS[429]},
    "listTrades": {409: "CURSOR_STALE. The account changed. Start again from the first page."},
    "createRuleVersion": {409: "expected_version is stale."},
    "createPaperPreview": {404: "Missing or foreign trade_id, or unknown instrument_id."},
    "createPaperOrder": {
        404: ERRORS[404],
        409: "IDEMPOTENCY_CONFLICT, PREVIEW_CONSUMED or PREVIEW_STALE.",
    },
    "advancePaperClock": {
        409: "IDEMPOTENCY_CONFLICT or a stale expected_revision.",
        422: "Invalid input, including an instant at or before the current replay time.",
    },
    "createInvestigation": {404: ERRORS[404], 429: ERRORS[429]},
    "streamInvestigationEvents": {
        409: "EVENT_WINDOW_EXPIRED, sent before streaming starts. Fetch the current report.",
        422: "Malformed Last-Event-ID.",
        429: "RATE_LIMITED. Too many concurrent streams. Retry-After gives the wait in seconds.",
    },
    "clarifyInvestigation": {409: "expected_revision is obsolete."},
    "cancelInvestigation": {422: "The body is not empty."},
    "listCandles": {
        404: "Unknown instrument, or one without market data visible to this account. The cases "
        "are indistinguishable."
    },
}

# Reviewed statuses, stated apart from the derivation above so that losing one fails the export.
EXPECTED_ERRORS = {
    "getHealth": "500 503",
    "createToken": "401 413 422 429 500 503",
    "getPortfolio": "401 403 422 500 503",
    "listTrades": "401 403 409 422 500 503",
    "createRuleVersion": "401 403 409 413 422 500 503",
    "createPaperPreview": "401 403 404 413 422 500 503",
    "createPaperOrder": "401 403 404 409 413 422 500 503",
    "advancePaperClock": "401 403 409 413 422 500 503",
    "createInvestigation": "401 403 404 413 422 429 500 503",
    "getInvestigation": "401 403 404 500 503",
    "streamInvestigationEvents": "401 403 404 409 422 429 500 503",
    "clarifyInvestigation": "401 403 404 409 413 422 500 503",
    "cancelInvestigation": "401 403 404 422 500 503",
    "listInstruments": "401 403 422 500 503",
    "listCandles": "401 403 404 422 500 503",
}

# By parameter name, or by operationId and name where one operation differs.
PARAMETER_NOTES = {
    "as_of": "Defaults to the current replay instant. A future instant is a 422.",
    "from_date": "Inclusive, by entry session in Asia/Kolkata.",
    "to_date": "Inclusive, by entry session in Asia/Kolkata.",
    "cursor": "Opaque next_cursor from the previous page, bound to the same filters.",
    "Idempotency-Key": "One opaque key per user intent. Reuse it after an uncertain response. "
    "A missing or invalid key is a 422.",
    "Last-Event-ID": "Last sequence received, 1 to 16 digits. Only later events are "
    "replayed. A malformed value is a 422.",
    "listInstruments.symbol_prefix": "Start of the symbol, matched literally and "
    "case-sensitively. An empty value is a 422. Omit the parameter for no filter.",
    "listCandles.interval": "At most 2 dates for 1m and 366 for 1d. A longer range is a 422.",
    "listCandles.from_date": "Inclusive, by the Asia/Kolkata date on which a bar closes.",
    "listCandles.to_date": "Inclusive, by the Asia/Kolkata date on which a bar closes. Not "
    "before from_date.",
}

SSE = (
    "UTF-8 Server-Sent Events, not a JSON body. Each frame has an id line (a sequence that "
    "increases per investigation), an event line and a data line holding JSON, and ends with a "
    "blank line. x-sse-event-schema describes one decoded frame: id read as an integer, the "
    "event name, and data parsed from JSON. Comment lines are heartbeats without an id. "
    "Reconnect with Last-Event-ID to replay only later events, and deduplicate by investigation "
    "and id. The stream closes after one terminal event or after needs_clarification."
)

# Example file: (operationId, status), or None for the request body.
EXAMPLE_USES: dict[str, tuple[str, int | None]] = {
    "q-001-request": ("createInvestigation", None),
    "q-001-accepted": ("createInvestigation", 202),
    "q-001-completed": ("getInvestigation", 200),
    "q-001-missing-stop": ("getInvestigation", 200),
    "q-001-denied-404": ("getInvestigation", 404),
    "q-001-partial": ("getInvestigation", 200),
    "q-001-needs-clarification": ("getInvestigation", 200),
    "q-001-failed": ("getInvestigation", 200),
    "q-001-cancelled": ("getInvestigation", 200),
    "f02-partial": ("getInvestigation", 200),
    "f03-completed": ("getInvestigation", 200),
    "f04-completed": ("getInvestigation", 200),
    "f05-violation": ("getInvestigation", 200),
    "validation-422": ("createInvestigation", 422),
    "error-409": ("createPaperOrder", 409),
    "error-429": ("createInvestigation", 429),
    "market-instruments": ("listInstruments", 200),
    "market-candles": ("listCandles", 200),
    "market-candles-empty": ("listCandles", 200),
    "market-candles-unavailable": ("listCandles", 200),
    "market-candles-422": ("listCandles", 422),
}

# Pinned so that an amount cannot quietly become an integer.
INTEGERS = set(
    """revision expected_revision account_revision version expected_version rule_version id
    quantity open_qty open_quantity volume count entries max_entries excluded numerator
    denominator expires_in elapsed_ms QuantityReply.value CountCheck.actual CountCheck.threshold
    RiskCount.actual RiskCount.threshold FrequencyCheck.observed FrequencyCheck.threshold""".split()
)


def operation_key(route: Route) -> str:
    return f"{route.method} {route.path}"


def parameters(model: type[BaseModel] | None, location: str, operation_id: str) -> list[Json]:
    if model is None:
        return []
    schema = model.model_json_schema()
    result = []
    for name, field in schema["properties"].items():
        # OpenAPI ignores Authorization and Accept parameters. Security and content cover them.
        if name in {"Authorization", "X-API-Key", "Accept"}:
            continue
        required = name in schema.get("required", [])
        item = {"name": name, "in": location, "required": required, "schema": field}
        note = PARAMETER_NOTES.get(f"{operation_id}.{name}") or PARAMETER_NOTES.get(name)
        if note:
            item["description"] = note
        result.append(item)
    return result


def headers(model: type[BaseModel]) -> Json:
    fields = model.model_json_schema()["properties"]
    return {name: {"required": True, "schema": field} for name, field in fields.items()}


def errors(route: Route, operation_id: str) -> dict[int, str]:
    statuses = {500, 503}
    if route.scope:
        statuses |= {401, 403}
    if route.params:
        statuses.add(404)
    if route.body:
        statuses |= {413, 422}
    if route.query:
        statuses.add(422)
    found = {status: ERRORS[status] for status in statuses} | EXTRA_ERRORS.get(operation_id, {})
    return dict(sorted(found.items()))


def operation(route: Route, documented: list[str]) -> Json:
    operation_id, description = OPERATIONS[operation_key(route)]
    body: Json = {"schema": {"$ref": REF + route.response.__name__}}
    if route.media_type == "text/event-stream":
        frames = next(b for b in documented if b.startswith("id: 1\n"))
        body = {
            "schema": {"type": "string", "description": SSE},
            "x-sse-event-schema": body["schema"],
            "example": frames,
        }
    success_headers = c.PrivateHeaders if route.path != "/health" else c.ResponseHeaders
    responses: Json = {
        str(route.status): {
            "description": "Success.",
            "headers": headers(success_headers),
            "content": {route.media_type: body},
        }
    }
    for status, meaning in errors(route, operation_id).items():
        responses[str(status)] = {
            "description": meaning,
            "headers": headers(c.ThrottleHeaders if status == 429 else c.ResponseHeaders),
            "content": {"application/json": {"schema": {"$ref": REF + "Error"}}},
        }
    result: Json = {"operationId": operation_id, "description": description}
    result["security"] = (
        [{"bearerAuth": [route.scope]}, {"apiKeyAuth": [route.scope]}] if route.scope else []
    )
    if route.scope:
        result["description"] += f" Requires scope {route.scope}."
    if found := [
        *parameters(route.params, "path", operation_id),
        *parameters(route.query, "query", operation_id),
        *parameters(route.headers, "header", operation_id),
    ]:
        result["parameters"] = found
    if route.body:
        schema = {"$ref": REF + route.body.__name__}
        result["requestBody"] = {
            "required": True,
            "content": {"application/json": {"schema": schema}},
        }
    result["responses"] = responses
    for name, (used_by, use_status) in EXAMPLE_USES.items():
        if used_by == operation_id:
            target = result["requestBody"] if use_status is None else responses[str(use_status)]
            target["content"]["application/json"].setdefault("examples", {})[name] = {
                "value": load(EXAMPLES / f"{name}.json")
            }
    return result


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def build() -> Json:
    text = (ROOT / "docs/API_CONTRACTS.md").read_text(encoding="utf-8")
    documented = re.findall(r"^`{3}(?:json|text)\n(.*?)^`{3}", text, re.S | re.M)
    models: list[tuple[type[BaseModel], Any]] = [
        *((r.body, "validation") for r in ROUTES if r.body),
        *((r.response, "serialization") for r in ROUTES),
        (c.Error, "serialization"),
        (CompactReport, "validation"),
    ]
    _, generated = models_json_schema(models, ref_template=REF + "{model}")
    schemas = generated["$defs"]
    schemas["CompactReport"]["description"] += (
        " No operation returns this shape. It exists only to read the abbreviated API section 5 "
        "example. Producers must emit Report with workflow_results."
    )
    paths: Json = {}
    for route in ROUTES:
        entry = paths.setdefault(PREFIX + route.path, {})
        entry[route.method.lower()] = operation(route, documented)
    compact = next(b for b in documented if '"findings"' in b)
    return {
        "openapi": "3.1.0",
        "info": INFO,
        "x-contract-status": {"frozen": False, "handler_parity": "pending"},
        "paths": paths,
        "components": {
            "schemas": schemas,
            "examples": {
                "CompactReport": {
                    "summary": "Legacy read-only projection. New producers never emit it.",
                    "value": json.loads(compact),
                }
            },
            "securitySchemes": {
                "bearerAuth": {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"},
                "apiKeyAuth": {"type": "apiKey", "in": "header", "name": "X-API-Key"},
            },
        },
    }


def walk(node: Any) -> Iterator[Json]:
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from walk(value)


def contract_problems(operations: dict[tuple[str, str], Json], schemes: Json) -> list[str]:
    """Security and error statuses, compared with explicit expectations."""
    found = []
    if schemes != {
        "bearerAuth": {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"},
        "apiKeyAuth": {"type": "apiKey", "in": "header", "name": "X-API-Key"},
    }:
        found.append("unexpected security schemes")
    for route in ROUTES:
        item = operations.get((route.method, PREFIX + route.path), {})
        name = item.get("operationId", operation_key(route))
        # Two list entries mean either credential. One entry with both keys would require both.
        either = [{"bearerAuth": [route.scope]}, {"apiKeyAuth": [route.scope]}]
        if item.get("security") != (either if route.scope else []):
            found.append(f"unexpected security for {name}")
        responses = item.get("responses", {})
        expected = f"{route.status} {EXPECTED_ERRORS.get(name, '')}"
        if " ".join(responses) != expected:
            found.append(f"unexpected statuses for {name}: {' '.join(responses)}")
        for status, response in responses.items():
            sent = set(response["headers"])
            if "X-Request-ID" not in sent or ("Retry-After" in sent) != (status == "429"):
                found.append(f"unexpected headers for {name} {status}")
            schema = response["content"].get("application/json", {}).get("schema")
            if int(status) >= 400 and schema != {"$ref": REF + "Error"}:
                found.append(f"no error envelope for {name} {status}")
    return found


def problems(document: Json) -> list[str]:
    found: list[str] = []
    schemas = document["components"]["schemas"]
    operations = {
        (method.upper(), path): item
        for path, methods in document["paths"].items()
        for method, item in methods.items()
    }

    if len(ROUTES) != 15 or set(operations) != {(r.method, PREFIX + r.path) for r in ROUTES}:
        found.append("operations do not match the 15 routes")
    if set(OPERATIONS) != {operation_key(r) for r in ROUTES}:
        found.append("OPERATIONS does not match ROUTES")
    ids = [item["operationId"] for item in operations.values()]
    if len(set(ids)) != len(ids):
        found.append("duplicate operationId")
    if not set(EXTRA_ERRORS) <= set(ids):
        found.append("EXTRA_ERRORS names an unknown operation")
    if set(ERRORS) != set(c.ERROR_STATUSES):
        found.append("ERRORS does not match ERROR_STATUSES")

    found += contract_problems(operations, document["components"]["securitySchemes"])

    for node in walk(document):
        targets = [node["$ref"]] if "$ref" in node else []
        if isinstance(node.get("discriminator"), dict):
            targets += node["discriminator"]["mapping"].values()
        for target in targets:
            if not target.startswith(REF) or target.removeprefix(REF) not in schemas:
                found.append(f"unresolved reference {target}")
        if node.get("type") == "number":
            found.append(f"JSON number, expected a decimal string: {node}")

    for name, schema in schemas.items():
        for field, definition in schema.get("properties", {}).items():
            optional = field not in schema.get("required", [])
            if optional and {"type": "null"} in definition.get("anyOf", []):
                found.append(f"optional field offers null {name}.{field}")
            for node in walk(definition):
                if node.get("type") == "integer":
                    if not {field, f"{name}.{field}"} & INTEGERS:
                        found.append(f"unexpected integer {name}.{field}")
                    if node.get("maximum", math.inf) > c.MAX_SAFE_INTEGER:
                        found.append(f"unsafe integer range {name}.{field}")
                if node.get("type") == "array" and "maxItems" not in node:
                    found.append(f"unbounded array {name}.{field}")

    if {path.stem for path in EXAMPLES.glob("*.json")} != set(EXAMPLE_USES):
        found.append("contracts/examples does not match EXAMPLE_USES")
    by_id = {OPERATIONS[operation_key(r)][0]: r for r in ROUTES}
    checks: list[tuple[str, type[BaseModel] | None, Any]] = [
        ("CompactReport", CompactReport, document["components"]["examples"]["CompactReport"])
    ]
    for name, (operation_id, status) in EXAMPLE_USES.items():
        route = by_id[operation_id]
        model = route.body if status is None else route.response
        if status is not None and status >= 400:
            model = c.Error
        checks.append((name, model, {"value": load(EXAMPLES / f"{name}.json")}))
    for name, model, example in checks:
        try:
            if model is None:
                raise ValueError("no model for this use")
            model.model_validate_json(json.dumps(example["value"]))
        except (ValidationError, ValueError) as error:
            found.append(f"example {name} is invalid: {error}")
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if the committed file is stale")
    check = parser.parse_args().check
    document = build()
    if found := problems(document):
        print("Not exported:", *found, sep="\n- ", file=sys.stderr)
        return 1
    rendered = json.dumps(document, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    if check:
        # Text mode ignores CRLF added by git autocrlf on Windows checkouts.
        if not OUTPUT.exists() or OUTPUT.read_text(encoding="utf-8") != rendered:
            print(f"{OUTPUT.name} is stale. Run scripts/export_openapi.py", file=sys.stderr)
            return 1
        print(f"{OUTPUT.name} is current")
        return 0
    OUTPUT.write_text(rendered, encoding="utf-8", newline="\n")
    print(f"Wrote {OUTPUT.name}: {len(ROUTES)} operations")
    return 0


if __name__ == "__main__":
    sys.exit(main())
