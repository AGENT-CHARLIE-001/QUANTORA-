"""POST /rules. The version decides first, then the time (API_CONTRACTS section 3)."""

from datetime import timedelta
from typing import Any

import pytest

from tests.db.world import Row
from tests.integration.paper.conftest import RULES, Desk, at, ok, refused

LATER = at("09:15:00", "2026-12-16")
TIME = [("effective_at", "out_of_range")]


def send(desk: Desk, version: int = 1, effective: Any = LATER, **config: Any) -> Any:
    body = {
        "expected_version": version,
        "effective_at": effective if isinstance(effective, str) else effective.isoformat(),
        "config": RULES | config,
    }
    return desk.call("POST", "/rules", json=body)


def test_a_new_version_is_stored_and_moves_the_revision(desk: Desk) -> None:
    before = desk.state()
    answer = ok(send(desk, max_risk="750.50", require_above_sma20=True), 201)
    config = RULES | {"max_risk": "750.50", "require_above_sma20": True}
    assert answer == {
        "rule_id": answer["rule_id"],
        "version": 2,
        "effective_at": "2026-12-16T09:15:00+05:30",
        "config": config,
    }
    after = desk.state()
    old, new = after.pop("rule_versions")
    assert [old] == before.pop("rule_versions")
    assert (new["rule_id"], new["version"], new["effective_at"], new["config"]) == (
        answer["rule_id"],
        2,
        LATER,
        config,
    )
    (account,) = after.pop("accounts")
    (earlier,) = before.pop("accounts")
    assert account == earlier | {"revision": 2}
    assert after == before


def test_the_newest_version_counts_before_it_takes_effect(desk: Desk) -> None:
    ok(send(desk), 201)
    refused(send(desk, 1, LATER + timedelta(days=1)), 409, "CONFLICT")
    assert ok(send(desk, 2, LATER + timedelta(days=1)), 201)["version"] == 3
    refused(send(desk, 4, LATER + timedelta(days=2)), 409, "CONFLICT")
    assert [row["version"] for row in desk.stored("rule_versions")] == [1, 2, 3]


def test_the_same_command_twice_stores_one_version(desk: Desk) -> None:
    ok(send(desk), 201)
    before = desk.state()
    refused(send(desk), 409, "CONFLICT")
    # Also once the clock has passed the time of that version.
    desk.move(at("10:30:00", "2026-12-16"))
    refused(send(desk), 409, "CONFLICT")
    assert desk.stored("rule_versions") == before["rule_versions"]


def test_a_time_must_be_after_the_clock_and_the_newest_version(desk: Desk) -> None:
    tick = timedelta(microseconds=1)
    for early in (desk.clock - timedelta(days=1), desk.clock):
        refused(send(desk, 1, early), 422, "VALIDATION_ERROR", TIME)
    assert len(desk.stored("rule_versions")) == 1
    assert desk.stored("accounts")[0]["revision"] == 1
    ok(send(desk, 1, desk.clock + tick), 201)
    ok(send(desk, 2, LATER), 201)
    for early in (LATER - tick, LATER):
        refused(send(desk, 3, early), 422, "VALIDATION_ERROR", TIME)
    ok(send(desk, 3, LATER + tick), 201)


def test_extreme_instants_reach_postgresql_as_times(desk: Desk) -> None:
    """PostgreSQL refuses the text of an offset past 15:59."""
    answer = ok(send(desk, 1, "2026-12-16T09:15:00+23:59"), 201)
    assert answer["effective_at"] == "2026-12-15T14:46:00+05:30"
    refused(send(desk, 2, "0001-01-01T00:00:00Z"), 422, "VALIDATION_ERROR", TIME)
    last = ok(send(desk, 2, "9999-12-31T18:29:59.999999Z"), 201)
    assert last["effective_at"] == "9999-12-31T23:59:59.999999+05:30"


@pytest.mark.parametrize(
    ("change", "path", "code"),
    [
        ({"max_risk": "0.00"}, "config.max_risk", "invalid"),
        ({"max_exposure_pct": "100.01"}, "config.max_exposure_pct", "invalid"),
        ({"earliest_entry_ist": "24:00"}, "config.earliest_entry_ist", "invalid_format"),
        ({"max_entries": 0}, "config.max_entries", "positive_integer"),
        ({"code": "x"}, "config", "unexpected_field"),
    ],
)
def test_invalid_rules_store_nothing(desk: Desk, change: Row, path: str, code: str) -> None:
    reply = send(desk, **change)
    assert reply.status_code == 422
    assert (path, code) in [(f["path"], f["code"]) for f in reply.json()["fields"]]
    assert len(desk.stored("rule_versions")) == 1


def test_another_account_keeps_its_rules(make_desk: Any) -> None:
    mine, other = make_desk("a"), make_desk("b")
    ok(send(mine), 201)
    before = other.state()
    refused(send(other, 2), 409, "CONFLICT")
    assert other.state() == before
    assert ok(send(other), 201)["version"] == 2


def test_an_account_without_a_version_cannot_store_one(make_desk: Any) -> None:
    """W05-RULES-R2, known: expected_version starts at 1."""
    desk = make_desk("a", ruled=False)
    refused(send(desk), 409, "CONFLICT")
    assert desk.stored("rule_versions") == []
