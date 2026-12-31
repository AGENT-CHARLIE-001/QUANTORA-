"""Seeding twice changes nothing, and learner progress and credentials survive a rerun."""

import hashlib
from datetime import datetime
from decimal import Decimal

import pytest
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from sqlalchemy import Connection, Engine, func, select, text

from app.contracts.portfolio import RuleConfig
from app.db import seed as module
from app.db.models import Dataset, Observation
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


def purge_seed(conn: Connection) -> None:
    """Remove earlier copies of the seed accounts inside the rollback."""
    for account, principal, dataset in (
        ("acct_a", "learner-a", module.HISTORY),
        ("acct_demo", "demo-learner", module.SIMULATOR),
    ):
        purge(conn, {"account_id": account, "principal_id": principal, "dataset_id": dataset})


@pytest.fixture
def seeded(conn: Connection) -> Connection:
    """A first seed."""
    purge_seed(conn)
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
            WHERE dataset_id = :dataset AND kind = 'quote'
                AND observed_at <= :at AND available_at <= :at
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


# LLD "Synthetic candles for the dashboard".
CANDLES_SHA256 = "e6b560315694fc6dc90eab3b0c3cbdbe8a1cf5bcad10e76dc7277c0a7dc890f6"
CHECK_ROWS = """
b-fixture-v1-1m-20261215T0916 1490.00 1490.50 1489.46 1489.96 1053
b-fixture-v1-1m-20261215T1015 1499.83 1500.50 1499.33 1500.00 1380
b-fixture-v1-1m-20261215T1142 1454.71 1455.50 1454.21 1455.00 1191
b-fixture-v1-1d-20261214T1530 1478.00 1504.00 1472.00 1498.00 421000
b-fixture-v1-1d-20261215T1530 1490.00 1500.60 1453.71 1462.00 449900
b-simulator-v1-1m-20261215T1000 199.92 200.05 199.87 200.00 1385
b-simulator-v1-1m-20261216T0916 203.00 203.05 202.93 202.98 1053
b-simulator-v1-1d-20261217T1530 206.00 207.13 205.87 207.00 449900
"""


@pytest.mark.parametrize(
    ("table", "column", "key", "path", "value"),
    [
        ("rule_versions", "config", "rule_id = 'rule_acct_a_v1'", "{max_entries}", "5.0"),
        ("rule_versions", "config", "rule_id = 'rule_acct_a_v1'", "{require_above_sma20}", "0"),
        ("plan_snapshots", "inputs", "plan_id = 'plan_q001'", "{quantity}", "100.0"),
    ],
)
def test_equal_number_of_another_json_type_is_reported(
    seeded: Connection, table: str, column: str, key: str, path: str, value: str
) -> None:
    """Python compares 5 with 5.0 and False with 0 as equal. The contract does not."""
    changed = seeded.execute(
        text(f"""UPDATE {table} SET {column} = jsonb_set({column}, '{path}', '{value}')
            WHERE {key}""")
    )
    assert changed.rowcount == 1
    with pytest.raises(RuntimeError, match=f"{table} row differs"):
        seed(seeded)


def test_candles_match_the_documented_digest(seeded: Connection) -> None:
    stored = seeded.execute(
        text("""SELECT observation_id, dataset_id, interval_code, observed_at, data
            FROM observations WHERE kind = 'bar' AND dataset_id IN ('fixture-v1', 'simulator-v1')
            ORDER BY 1""")
    ).all()
    fields = ("open", "high", "low", "close", "volume")
    by_id = {bar.observation_id: [str(bar.data[name]) for name in fields] for bar in stored}
    for line in CHECK_ROWS.split("\n")[1:-1]:
        key, *expected = line.split()
        assert by_id[key] == expected, key
    lines = sorted(
        "|".join(
            [
                bar.observation_id,
                bar.dataset_id,
                bar.interval_code,
                bar.observed_at.astimezone(module.IST).isoformat(),
                *by_id[bar.observation_id],
            ]
        )
        for bar in stored
    )
    digest = hashlib.sha256("".join(f"{line}\n" for line in lines).encode()).hexdigest()
    assert (len(stored), digest) == (1546, CANDLES_SHA256)
    for bar in stored:
        opened, high, low, close = (Decimal(bar.data[name]) for name in fields[:4])
        assert 0 < low <= min(opened, close) <= max(opened, close) <= high, bar.observation_id
        assert type(bar.data["volume"]) is int


def test_candles_are_counted_and_later_ones_stay_hidden(seeded: Connection) -> None:
    counts = seeded.execute(
        text("""SELECT a.account_id, o.interval_code, count(*),
                count(*) FILTER (WHERE observed_at <= replay_at AND available_at <= replay_at),
                bool_and(available_at = observed_at AND provider = 'fixture-a'
                    AND mode = 'offline_replay' AND basis = 'comparable'
                    AND source_revision = 'v1' AND instrument_id = 'sim_abc')
            FROM observations o JOIN accounts a USING (dataset_id)
            WHERE kind = 'bar' AND account_id IN ('acct_a', 'acct_demo')
            GROUP BY 1, 2 ORDER BY 1, 2""")
    ).all()
    assert [tuple(row) for row in counts] == [
        ("acct_a", "1d", 22, 21, True),
        ("acct_a", "1m", 375, 165, True),
        ("acct_demo", "1d", 24, 21, True),
        ("acct_demo", "1m", 1125, 45, True),
    ]


def test_missing_candles_are_restored_and_altered_ones_reported(seeded: Connection) -> None:
    before = snapshot(seeded)
    seeded.execute(text("DELETE FROM observations WHERE observation_id LIKE 'b-%T1015'"))
    assert snapshot(seeded) != before
    seed(seeded)
    assert snapshot(seeded) == before
    seeded.execute(
        text("""UPDATE observations SET data = jsonb_set(data, '{volume}', '1')
            WHERE observation_id = 'b-fixture-v1-1m-20261215T1142'""")
    )
    with pytest.raises(RuntimeError, match="observations row differs"):
        seed(seeded)


def test_database_from_the_earlier_seed_is_refused_unchanged(
    conn: Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The seed at 11a630d had no bars. Its two content hashes are pinned here."""
    earlier = {
        module.HISTORY: "47d92ead9799a9bbb020b2c33306a314624b5b300070cdcc3bd599f9375d31cd",
        module.SIMULATOR: "8f5acac2020667f9d77c40e562684ef456989d7a6f91107e287eb67ddb21c1f9",
    }
    quotes = [row for row in module.OBSERVATIONS if row["kind"] == "quote"]
    with monkeypatch.context() as patch:
        patch.setattr(module, "OBSERVATIONS", quotes)
        datasets = [module._dataset(name) for name in earlier]
        # Equal hashes also prove that sessions and quotes did not change.
        assert {row["dataset_id"]: row["content_hash"] for row in datasets} == earlier
        replaced = {Dataset: datasets, Observation: quotes}
        old = [(model, replaced.get(model, rows_)) for model, rows_ in module.ROWS]
        patch.setattr(module, "ROWS", old)
        purge_seed(conn)
        seed(conn)
    before = snapshot(conn)
    with pytest.raises(RuntimeError, match="datasets row differs from this seed revision"):
        seed(conn)
    assert snapshot(conn) == before


def test_seed_passwords_are_new_every_time(
    conn: Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Salted hashes of one fixed password differ too, so look at the passwords themselves."""
    passwords: list[str] = []

    class Recorder(PasswordHasher):
        def hash(self, password: str | bytes, *, salt: bytes | None = None) -> str:
            passwords.append(str(password))
            return super().hash(password, salt=salt)

    monkeypatch.setattr(module, "PasswordHasher", Recorder)
    for _ in range(2):
        purge_seed(conn)
        seed(conn)
        stored = conn.execute(
            text("""SELECT password_hash FROM principals
                WHERE login IN ('learner-a', 'demo-learner') ORDER BY login DESC""")
        ).scalars()
        for password, digest in zip(passwords[-2:], stored, strict=True):
            assert PasswordHasher().verify(digest, password)
    assert len(set(passwords)) == len(passwords) == 4
    assert min(map(len, passwords)) >= 43  # 32 random bytes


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
