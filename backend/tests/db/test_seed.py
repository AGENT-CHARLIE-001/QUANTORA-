"""Seeding twice changes nothing, and learner progress and credentials survive a rerun."""

from datetime import datetime
from decimal import Decimal

import pytest
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from sqlalchemy import Connection, Engine, func, select, text

from app.contracts.portfolio import RuleConfig
from app.db import seed as module
from app.db.seed import seed
from tests.db.world import ORDERED, UNRECONCILED, add, purge, rows

Snapshot = dict[str, list[str]]


def _ist(value: str) -> datetime:
    return datetime.fromisoformat(f"{value}:00+05:30")


def snapshot(conn: Connection) -> Snapshot:
    return {
        name: list(conn.execute(text(f"SELECT t::text FROM {name} t ORDER BY 1")).scalars())
        for name in ORDERED
    }


@pytest.fixture
def seeded(conn: Connection) -> Connection:
    """A first seed. Earlier copies of the seed accounts are removed inside the rollback."""
    for account, principal, dataset in (
        ("acct_a", "learner-a", module.HISTORY),
        ("acct_demo", "demo-learner", module.SIMULATOR),
    ):
        purge(conn, {"account_id": account, "principal_id": principal, "dataset_id": dataset})
    seed(conn)
    return conn


def test_second_seed_is_identical(seeded: Connection) -> None:
    first = snapshot(seeded)
    seed(seeded)
    assert snapshot(seeded) == first


def test_concurrent_seeds_are_serialised(seeded: Connection, engine: Engine) -> None:
    with engine.connect() as other:
        assert not other.scalar(select(func.pg_try_advisory_xact_lock(module.LOCK)))


def test_q001_is_historical_and_separate_from_the_simulator(seeded: Connection) -> None:
    trade = (
        seeded.execute(
            text("""
        SELECT p.account_id, a.principal_id, p.origin, p.state, p.closed_at < a.replay_at AS past,
            (SELECT sum(cash_delta) FROM ledger WHERE account_id = p.account_id) AS gross,
            (SELECT min(price) FROM fills f JOIN paper_orders o USING (order_id)
                WHERE o.trade_id = p.trade_id AND o.side = 'buy') AS entry, s.stop,
            r.version, r.effective_at <= s.decision_at AS rule_in_force, d.provenance
        FROM positions p JOIN accounts a USING (account_id) JOIN datasets d USING (dataset_id)
        JOIN plan_snapshots s USING (trade_id) JOIN rule_versions r USING (rule_id)
        WHERE p.trade_id = 'Q-001'""")
        )
        .mappings()
        .one()
    )
    assert dict(trade) == {
        "account_id": "acct_a",
        "principal_id": "learner-a",
        "origin": "historical",
        "state": "closed",
        "past": True,
        "gross": Decimal("-4500.00"),
        "entry": Decimal("1500.00"),
        "stop": Decimal("1480.00"),
        "version": 1,
        "rule_in_force": True,
        "provenance": "synthetic",
    }
    fills = seeded.execute(
        text("SELECT fill_id, quantity, price, executed_at FROM fills WHERE account_id = 'acct_a'")
    ).all()
    assert sorted(tuple(row) for row in fills) == [
        ("f1", 100, Decimal("1500"), datetime.fromisoformat("2026-12-15T10:15:00+05:30")),
        ("f2", 100, Decimal("1455"), datetime.fromisoformat("2026-12-15T11:42:00+05:30")),
    ]
    demo = seeded.execute(text("SELECT * FROM accounts WHERE account_id = 'acct_demo'")).one()
    assert (demo.principal_id, demo.opening_cash, demo.cash) == ("demo-learner", 100000, 100000)
    assert not seeded.scalar(text("SELECT count(*) FROM positions WHERE account_id = 'acct_demo'"))
    quote = seeded.execute(
        text("""SELECT data->>'price' AS price FROM observations
            WHERE dataset_id = :dataset AND observed_at <= :at AND available_at <= :at
            ORDER BY observed_at DESC LIMIT 1"""),
        {"dataset": demo.dataset_id, "at": demo.replay_at},
    ).one()
    assert quote.price == "200.00"
    assert not {row.id for row in seeded.execute(UNRECONCILED)} & {"acct_a", "acct_demo", "Q-001"}
    RuleConfig.model_validate(module.RULES)


def test_seeded_amounts_rules_and_times_are_exact(seeded: Connection) -> None:
    accounts = seeded.execute(
        text("""SELECT account_id, opening_cash, cash, replay_at, revision FROM accounts
            WHERE account_id IN ('acct_a', 'acct_demo') ORDER BY 1""")
    ).all()
    assert [tuple(row) for row in accounts] == [
        ("acct_a", Decimal(1000000), Decimal(995500), _ist("2026-12-15T12:00"), 1),
        ("acct_demo", Decimal(100000), Decimal(100000), _ist("2026-12-15T10:00"), 1),
    ]
    rules = seeded.execute(
        text("""SELECT account_id, version, effective_at, config FROM rule_versions
            WHERE account_id IN ('acct_a', 'acct_demo') ORDER BY 1""")
    ).all()
    config = {
        "max_risk": "1000.00",
        "max_projected_daily_loss": "3000.00",
        "max_entries": 5,
        "max_exposure_pct": "25.00",
        "earliest_entry_ist": "09:30",
        "require_above_sma20": False,
    }
    start = _ist("2026-11-16T09:15")
    assert [tuple(row) for row in rules] == [
        ("acct_a", 1, start, config),
        ("acct_demo", 1, start, config),
    ]
    plan = seeded.execute(
        text("SELECT decision_at, stop, inputs FROM plan_snapshots WHERE trade_id = 'Q-001'")
    ).one()
    assert tuple(plan) == (
        _ist("2026-12-15T10:10"),
        Decimal(1480),
        {"entry": "1500.00", "quantity": 100, "max_risk": "1000.00"},
    )
    ledger = seeded.execute(
        text("SELECT entry_id, cash_delta FROM ledger WHERE account_id = 'acct_a' ORDER BY 1")
    ).all()
    assert [tuple(row) for row in ledger] == [("l1", Decimal(-150000)), ("l2", Decimal(145500))]


def test_sessions_match_the_fixture_calendar(seeded: Connection) -> None:
    """evals/fixtures/world.json lists 22 weekday sessions from 16 November to 15 December."""
    days = seeded.execute(
        text("SELECT session_date FROM sessions WHERE dataset_id = 'fixture-v1' ORDER BY 1")
    ).scalars()
    listed = [day.isoformat() for day in days]
    assert (len(listed), listed[0], listed[-1]) == (22, "2026-11-16", "2026-12-15")


def test_rerun_preserves_progress(seeded: Connection) -> None:
    conn = seeded
    # A buy, a new rule version and a locally assigned password after the first seed.
    trade = rows("demo")
    account = {"account_id": "acct_demo", "instrument_id": "sim_abc"}
    add(conn, "positions", trade["positions"] | account)
    conn.execute(
        text(
            "UPDATE accounts SET cash = 80000, revision = 2, replay_at = replay_at + '1 h'"
            " WHERE account_id = 'acct_demo'"
        )
    )
    conn.execute(
        text(
            "UPDATE principals SET password_hash = '$argon2id$local', token_version = 2"
            " WHERE principal_id = 'demo-learner'"
        )
    )
    before = snapshot(conn)
    seed(conn)
    assert snapshot(conn) == before


def test_missing_rows_are_restored_and_altered_ones_reported(seeded: Connection) -> None:
    before = snapshot(seeded)
    seeded.execute(text("DELETE FROM ledger WHERE entry_id = 'l2'"))
    seeded.execute(text("DELETE FROM observations WHERE observation_id = 'q9'"))
    seed(seeded)
    assert snapshot(seeded) == before
    seeded.execute(text("UPDATE fills SET price = 1456 WHERE fill_id = 'f2'"))
    with pytest.raises(RuntimeError, match="fills row differs"):
        seed(seeded)


def test_seeded_credentials_are_random_and_unknown(seeded: Connection) -> None:
    query = text("SELECT login, password_hash FROM principals WHERE principal_id = 'demo-learner'")
    login, stored = seeded.execute(query).one()
    for guess in ("", login, "password", "demo", "quantora"):
        with pytest.raises(VerifyMismatchError):
            PasswordHasher().verify(stored, guess)
    others = seeded.execute(text("SELECT password_hash FROM principals")).scalars().all()
    assert len(set(others)) == len(others)
    assert not seeded.scalar(
        text("SELECT count(*) FROM api_keys WHERE principal_id = :login"), {"login": login}
    )
