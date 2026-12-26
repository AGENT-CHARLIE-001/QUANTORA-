"""Hand-written expectations from docs/DATABASE_SCHEMA.md, checked against the live catalogue.

Nothing here is derived from app.db.models. Weakening a model and the migration together must
still fail. Change these lists only with the documented contract.
"""

import re
from pathlib import Path

import pytest
from sqlalchemy import Connection, text

DOC = Path(__file__).resolve().parents[3] / "docs/DATABASE_SCHEMA.md"

# Child, columns, parent, parent columns. Every key is ON DELETE RESTRICT.
OWNERSHIP_KEYS = {
    "plan_snapshots(account_id, trade_id) -> positions(account_id, trade_id)",
    "plan_snapshots(account_id, rule_id) -> rule_versions(account_id, rule_id)",
    "previews(principal_id, account_id) -> accounts(principal_id, account_id)",
    "previews(account_id, trade_id) -> positions(account_id, trade_id)",
    "previews(account_id, rule_id) -> rule_versions(account_id, rule_id)",
    "paper_orders(account_id, trade_id) -> positions(account_id, trade_id)",
    "paper_orders(account_id, preview_id) -> previews(account_id, preview_id)",
    "fills(account_id, order_id) -> paper_orders(account_id, order_id)",
    "ledger(account_id, fill_id) -> fills(account_id, fill_id)",
    "command_receipts(principal_id, account_id) -> accounts(principal_id, account_id)",
    "command_receipts(account_id, order_id) -> paper_orders(account_id, order_id)",
    "investigations(account_id, thread_id) -> threads(account_id, thread_id)",
    "investigation_events(account_id, investigation_id)"
    " -> investigations(account_id, investigation_id)",
    "reports(account_id, investigation_id) -> investigations(account_id, investigation_id)",
    "evidence(account_id, investigation_id) -> investigations(account_id, investigation_id)",
    "tool_runs(account_id, investigation_id) -> investigations(account_id, investigation_id)",
}
OTHER_KEYS = {
    "api_keys(principal_id) -> principals(principal_id)",
    "accounts(principal_id) -> principals(principal_id)",
    "accounts(dataset_id) -> datasets(dataset_id)",
    "sessions(dataset_id) -> datasets(dataset_id)",
    "observations(dataset_id) -> datasets(dataset_id)",
    "observations(instrument_id) -> instruments(instrument_id)",
    "rule_versions(account_id) -> accounts(account_id)",
    "positions(account_id) -> accounts(account_id)",
    "positions(instrument_id) -> instruments(instrument_id)",
    "previews(instrument_id) -> instruments(instrument_id)",
    "previews(quote_id) -> observations(observation_id)",
    "threads(account_id) -> accounts(account_id)",
    "investigations(dataset_id) -> datasets(dataset_id)",
    "evidence(observation_id) -> observations(observation_id)",
}

# Indexes that do not back a primary key or a UNIQUE constraint.
INDEXES = {
    "ix_api_keys_principal": "api_keys (principal_id)",
    "ix_observations_as_of": "observations (dataset_id, instrument_id, provider, mode, kind,"
    " interval_code, basis, observed_at DESC, available_at DESC)",
    "ix_rules_as_of": "rule_versions (account_id, effective_at DESC)",
    "uq_positions_active": "UNIQUE positions (account_id, instrument_id, segment)"
    " WHERE (state = ANY (ARRAY['open'::text, 'unresolved'::text]))",
    "ix_positions_page": "positions (account_id, opened_at DESC, trade_id DESC)",
    "ix_previews_expiry": "previews (account_id, expires_at)",
    "ix_paper_orders_trade": "paper_orders (account_id, trade_id)",
    "ix_fills_order": "fills (order_id, executed_at, fill_id)",
    "ix_ledger_account": "ledger (account_id, posted_at, entry_id)",
    "ix_threads_account": "threads (account_id, updated_at)",
    "ix_investigations_queued": "investigations (status, created_at)"
    " WHERE (status = 'queued'::text)",
    "ix_investigations_lease": "investigations (lease_until) WHERE (status = 'running'::text)",
    "ix_investigations_history": "investigations (account_id, created_at DESC)",
    "ix_investigations_thread": "investigations (account_id, thread_id)",
    "uq_investigation_events_terminal": "UNIQUE investigation_events (investigation_id)"
    " WHERE (kind = 'terminal'::text)",
    "ix_evidence_observation": "evidence (observation_id)",
}

TRIGGERS = {
    "trg_positions_final": "BEFORE UPDATE ON positions FOR EACH ROW"
    " WHEN ((old.state = 'closed'::text)) EXECUTE FUNCTION reject_final_row_update()",
    "trg_previews_final": "BEFORE UPDATE ON previews FOR EACH ROW"
    " WHEN ((old.consumed_at IS NOT NULL)) EXECUTE FUNCTION reject_final_row_update()",
    "trg_command_receipts_final": "BEFORE UPDATE ON command_receipts FOR EACH ROW"
    " WHEN ((old.committed_at IS NOT NULL)) EXECUTE FUNCTION reject_final_row_update()",
    "trg_investigations_final": "BEFORE UPDATE ON investigations FOR EACH ROW"
    " WHEN ((old.status = ANY (ARRAY['completed'::text, 'partial'::text, 'failed'::text,"
    " 'cancelled'::text]))) EXECUTE FUNCTION reject_final_row_update()",
    "trg_command_receipts_complete": "AFTER INSERT ON command_receipts"
    " DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION require_complete_receipt()",
    "trg_ledger_amount": "AFTER INSERT OR UPDATE ON ledger FOR EACH ROW"
    " EXECUTE FUNCTION require_exact_ledger_amount()",
}

TYPES = {
    "id": "text",
    "time": "timestamp with time zone",
    "money6": "numeric(20,6)",
    "qty": "bigint",
    "rev": "bigint",
    "json": "jsonb",
    "bool": "boolean",
    "int": "integer",
}


def documented_columns() -> dict[str, dict[str, tuple[str, bool]]]:
    """Table to column to (type, nullable), read from the section 3 tables."""
    tables = {}
    for name, key, columns in re.findall(
        r"^\| (\w+) · ([^|]+) \| ([^|]+) \| [^|]+\|$", DOC.read_text(encoding="utf-8"), re.M
    ):
        found = {"created_at": ("timestamp with time zone", False)}
        for item in [*key.split(" + "), *columns.split(", ")]:
            column, _, kind = item.strip().partition(" ")
            base = kind.removesuffix("?").lower() or "id"
            found[column] = (TYPES.get(base, base), kind.endswith("?"))
        tables[name] = found
    return tables


def test_columns_types_and_nullability_match_the_document(conn: Connection) -> None:
    live: dict[str, dict[str, tuple[str, bool]]] = {}
    for table, column, kind, required in conn.execute(
        text("""
        SELECT c.relname, a.attname, format_type(a.atttypid, a.atttypmod), a.attnotnull
        FROM pg_class c JOIN pg_attribute a ON a.attrelid = c.oid
        WHERE c.relkind = 'r' AND c.relnamespace = 'public'::regnamespace
            AND a.attnum > 0 AND NOT a.attisdropped
            AND c.relname <> 'alembic_version' AND NOT starts_with(c.relname, 'checkpoint')""")
    ):
        live.setdefault(table, {})[column] = (kind, not required)
    documented = documented_columns()
    assert len(documented) == 21
    assert live == documented


def test_foreign_keys_match_the_hand_written_list(conn: Connection) -> None:
    keys = conn.execute(
        text("""
        SELECT conrelid::regclass::text AS child, pg_get_constraintdef(oid) AS definition
        FROM pg_constraint WHERE contype = 'f' AND connamespace = 'public'::regnamespace""")
    ).all()
    found = set()
    for child, definition in keys:
        match = re.fullmatch(
            r"FOREIGN KEY (\(.+?\)) REFERENCES (\w+\(.+?\)) ON DELETE RESTRICT", definition
        )
        assert match, f"{child}: {definition}"
        found.add(f"{child}{match[1]} -> {match[2]}")
    assert len(found) == len(keys)
    assert found == OWNERSHIP_KEYS | OTHER_KEYS


def test_indexes_match_the_hand_written_list(conn: Connection) -> None:
    found = {}
    for name, definition in conn.execute(
        text("""
        SELECT c.relname, pg_get_indexdef(i.indexrelid)
        FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid
        JOIN pg_class t ON t.oid = i.indrelid
        WHERE c.relnamespace = 'public'::regnamespace AND NOT starts_with(t.relname, 'checkpoint')
            AND NOT EXISTS (SELECT FROM pg_constraint k WHERE k.conindid = i.indexrelid
                AND k.contype IN ('p', 'u'))""")
    ):
        match = re.fullmatch(
            rf"CREATE (UNIQUE )?INDEX {name} ON public\.(\w+) USING btree (.+)", definition
        )
        assert match, definition
        found[name] = f"{match[1] or ''}{match[2]} {match[3]}"
    assert found == INDEXES


def test_triggers_match_the_hand_written_list(conn: Connection) -> None:
    found = {}
    for name, enabled, definition in conn.execute(
        text("""
        SELECT tgname, tgenabled::text, pg_get_triggerdef(t.oid)
        FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid
        WHERE NOT tgisinternal AND c.relnamespace = 'public'::regnamespace""")
    ):
        assert enabled == "O", name
        body = re.sub(rf"^CREATE (CONSTRAINT )?TRIGGER {name} ", "", definition)
        found[name] = body.replace("public.", "")
    assert found == TRIGGERS


@pytest.mark.parametrize(
    "name", ["reject_final_row_update", "require_complete_receipt", "require_exact_ledger_amount"]
)
def test_trigger_functions_run_as_caller_with_fixed_search_path(
    conn: Connection, name: str
) -> None:
    function = conn.execute(
        text("""SELECT prosecdef, proconfig FROM pg_proc
            WHERE pronamespace = 'public'::regnamespace AND proname = :name"""),
        {"name": name},
    ).one()
    assert tuple(function) == (False, ["search_path=pg_catalog, pg_temp"])


def test_no_other_functions_exist(conn: Connection) -> None:
    names = conn.execute(
        text("SELECT proname FROM pg_proc WHERE pronamespace = 'public'::regnamespace")
    ).scalars()
    assert sorted(names) == [
        "reject_final_row_update",
        "require_complete_receipt",
        "require_exact_ledger_amount",
    ]
