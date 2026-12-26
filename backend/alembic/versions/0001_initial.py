"""Identity, market, paper trading, jobs and evidence.

LangGraph checkpoint tables have their own setup step and are not created here.

This revision was amended before its first merge. A database created from an earlier copy also
reports 0001 as head but lacks trg_ledger_amount, and upgrade will not add it. Recreate its volume.

Revision ID: 0001
Revises:
"""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

IDENTITY_AND_MARKET = """
CREATE TABLE principals (
    principal_id TEXT NOT NULL,
    login TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL,
    active BOOLEAN NOT NULL,
    token_version BIGINT NOT NULL,
    created_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    CONSTRAINT pk_principals PRIMARY KEY (principal_id),
    CONSTRAINT uq_principals_login UNIQUE (login),
    CONSTRAINT ck_principals_login CHECK (login <> '' AND login = lower(btrim(login))),
    CONSTRAINT ck_principals_password_hash CHECK (starts_with(password_hash, '$argon2id$')),
    CONSTRAINT ck_principals_role CHECK (role IN ('learner', 'reviewer')),
    CONSTRAINT ck_principals_token_version CHECK (token_version > 0)
);

CREATE TABLE api_keys (
    key_id TEXT NOT NULL,
    principal_id TEXT NOT NULL,
    digest TEXT NOT NULL,
    scopes TEXT[] NOT NULL,
    expires_at TIMESTAMPTZ,
    revoked_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    CONSTRAINT pk_api_keys PRIMARY KEY (key_id),
    CONSTRAINT fk_api_keys_principal_id FOREIGN KEY (principal_id) REFERENCES principals (principal_id) ON DELETE RESTRICT,
    CONSTRAINT uq_api_keys_digest UNIQUE (digest),
    CONSTRAINT ck_api_keys_scopes CHECK (cardinality(scopes) > 0 AND scopes <@ ARRAY['portfolio:read', 'rules:write', 'paper:preview', 'paper:confirm', 'paper:advance', 'investigations:run', 'investigations:read', 'diagnostics:read']::text[])
);
CREATE INDEX ix_api_keys_principal ON api_keys (principal_id);

CREATE TABLE datasets (
    dataset_id TEXT NOT NULL,
    name TEXT NOT NULL,
    version TEXT NOT NULL,
    provenance TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    created_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    CONSTRAINT pk_datasets PRIMARY KEY (dataset_id),
    CONSTRAINT uq_datasets_name_version UNIQUE (name, version),
    CONSTRAINT ck_datasets_provenance CHECK (provenance IN ('synthetic', 'permitted'))
);

CREATE TABLE accounts (
    account_id TEXT NOT NULL,
    principal_id TEXT NOT NULL,
    dataset_id TEXT NOT NULL,
    opening_cash NUMERIC(20, 6) NOT NULL,
    cash NUMERIC(20, 6) NOT NULL,
    replay_at TIMESTAMPTZ NOT NULL,
    revision BIGINT NOT NULL,
    created_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    CONSTRAINT pk_accounts PRIMARY KEY (account_id),
    CONSTRAINT fk_accounts_principal_id FOREIGN KEY (principal_id) REFERENCES principals (principal_id) ON DELETE RESTRICT,
    CONSTRAINT fk_accounts_dataset_id FOREIGN KEY (dataset_id) REFERENCES datasets (dataset_id) ON DELETE RESTRICT,
    CONSTRAINT uq_accounts_principal_id UNIQUE (principal_id),
    CONSTRAINT uq_accounts_principal_id_account_id UNIQUE (principal_id, account_id),
    CONSTRAINT ck_accounts_opening_cash CHECK (opening_cash >= 0 AND opening_cash < 'Infinity'::numeric),
    CONSTRAINT ck_accounts_cash CHECK (cash >= 0 AND cash < 'Infinity'::numeric),
    CONSTRAINT ck_accounts_revision CHECK (revision > 0)
);

CREATE TABLE sessions (
    dataset_id TEXT NOT NULL,
    session_date DATE NOT NULL,
    opens_at TIMESTAMPTZ NOT NULL,
    closes_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    CONSTRAINT pk_sessions PRIMARY KEY (dataset_id, session_date),
    CONSTRAINT fk_sessions_dataset_id FOREIGN KEY (dataset_id) REFERENCES datasets (dataset_id) ON DELETE RESTRICT,
    CONSTRAINT ck_sessions_hours CHECK (opens_at < closes_at),
    CONSTRAINT ck_sessions_session_date CHECK (session_date = (opens_at AT TIME ZONE 'Asia/Kolkata')::date AND session_date = (closes_at AT TIME ZONE 'Asia/Kolkata')::date)
);

CREATE TABLE instruments (
    instrument_id TEXT NOT NULL,
    exchange TEXT NOT NULL,
    symbol TEXT NOT NULL,
    isin TEXT,
    currency TEXT NOT NULL,
    created_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    CONSTRAINT pk_instruments PRIMARY KEY (instrument_id),
    CONSTRAINT uq_instruments_exchange_symbol UNIQUE (exchange, symbol),
    CONSTRAINT ck_instruments_exchange CHECK (exchange IN ('NSE')),
    CONSTRAINT ck_instruments_currency CHECK (currency IN ('INR'))
);

CREATE TABLE observations (
    observation_id TEXT NOT NULL,
    dataset_id TEXT NOT NULL,
    instrument_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    mode TEXT NOT NULL,
    kind TEXT NOT NULL,
    interval_code TEXT NOT NULL,
    basis TEXT NOT NULL,
    observed_at TIMESTAMPTZ NOT NULL,
    available_at TIMESTAMPTZ NOT NULL,
    source_revision TEXT NOT NULL,
    data JSONB NOT NULL,
    created_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    CONSTRAINT pk_observations PRIMARY KEY (observation_id),
    CONSTRAINT fk_observations_dataset_id FOREIGN KEY (dataset_id) REFERENCES datasets (dataset_id) ON DELETE RESTRICT,
    CONSTRAINT fk_observations_instrument_id FOREIGN KEY (instrument_id) REFERENCES instruments (instrument_id) ON DELETE RESTRICT,
    CONSTRAINT uq_observations_revision UNIQUE (dataset_id, instrument_id, provider, mode, kind, interval_code, basis, observed_at, source_revision),
    CONSTRAINT ck_observations_mode CHECK (mode IN ('offline_replay', 'connected_evaluation')),
    CONSTRAINT ck_observations_kind CHECK (kind IN ('bar', 'quote', 'action')),
    CONSTRAINT ck_observations_interval_code CHECK ((kind = 'bar') = (interval_code <> 'event')),
    CONSTRAINT ck_observations_available_at CHECK (kind = 'action' OR available_at >= observed_at),
    CONSTRAINT ck_observations_data CHECK (jsonb_typeof(data) = 'object' AND coalesce(CASE kind
        WHEN 'bar' THEN (data->>'low')::numeric > 0 AND (data->>'low')::numeric <= least((data->>'open')::numeric, (data->>'close')::numeric)
            AND (data->>'high')::numeric >= greatest((data->>'open')::numeric, (data->>'close')::numeric)
            AND (data->>'high')::numeric < 'Infinity'::numeric AND (data->>'open') IS NOT NULL AND (data->>'close') IS NOT NULL AND (data->>'volume')::bigint >= 0
        WHEN 'quote' THEN (data->>'price')::numeric > 0 AND (data->>'price')::numeric < 'Infinity'::numeric
        ELSE (data->>'type') IS NOT NULL AND (data->>'ex_date') IS NOT NULL
    END, false))
);
CREATE INDEX ix_observations_as_of ON observations (dataset_id, instrument_id, provider, mode, kind, interval_code, basis, observed_at DESC, available_at DESC);
"""

PAPER = """
CREATE TABLE rule_versions (
    rule_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    version BIGINT NOT NULL,
    effective_at TIMESTAMPTZ NOT NULL,
    config JSONB NOT NULL,
    created_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    CONSTRAINT pk_rule_versions PRIMARY KEY (rule_id),
    CONSTRAINT fk_rule_versions_account_id FOREIGN KEY (account_id) REFERENCES accounts (account_id) ON DELETE RESTRICT,
    CONSTRAINT uq_rule_versions_account_id_rule_id UNIQUE (account_id, rule_id),
    CONSTRAINT uq_rule_versions_account_id_version UNIQUE (account_id, version),
    CONSTRAINT uq_rule_versions_account_id_effective_at UNIQUE (account_id, effective_at),
    CONSTRAINT ck_rule_versions_version CHECK (version > 0),
    CONSTRAINT ck_rule_versions_config CHECK (jsonb_typeof(config) = 'object')
);
CREATE INDEX ix_rules_as_of ON rule_versions (account_id, effective_at DESC);

CREATE TABLE positions (
    trade_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    instrument_id TEXT NOT NULL,
    segment TEXT NOT NULL,
    state TEXT NOT NULL,
    original_qty BIGINT NOT NULL,
    open_qty BIGINT NOT NULL,
    opened_at TIMESTAMPTZ NOT NULL,
    closed_at TIMESTAMPTZ,
    origin TEXT NOT NULL,
    created_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    CONSTRAINT pk_positions PRIMARY KEY (trade_id),
    CONSTRAINT fk_positions_account_id FOREIGN KEY (account_id) REFERENCES accounts (account_id) ON DELETE RESTRICT,
    CONSTRAINT fk_positions_instrument_id FOREIGN KEY (instrument_id) REFERENCES instruments (instrument_id) ON DELETE RESTRICT,
    CONSTRAINT uq_positions_account_id_trade_id UNIQUE (account_id, trade_id),
    CONSTRAINT ck_positions_segment CHECK (segment IN ('intraday', 'delivery')),
    CONSTRAINT ck_positions_state CHECK (state IN ('open', 'unresolved', 'closed')),
    CONSTRAINT ck_positions_origin CHECK (origin IN ('historical', 'simulated', 'recorded_replay')),
    CONSTRAINT ck_positions_original_qty CHECK (original_qty > 0),
    CONSTRAINT ck_positions_open_qty CHECK (open_qty >= 0 AND open_qty <= original_qty),
    CONSTRAINT ck_positions_closed CHECK ((state = 'closed') = (open_qty = 0) AND (state = 'closed') = (closed_at IS NOT NULL)),
    CONSTRAINT ck_positions_closed_at CHECK (closed_at >= opened_at)
);
CREATE INDEX ix_positions_page ON positions (account_id, opened_at DESC, trade_id DESC);
CREATE UNIQUE INDEX uq_positions_active ON positions (account_id, instrument_id, segment) WHERE state IN ('open', 'unresolved');

CREATE TABLE plan_snapshots (
    plan_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    trade_id TEXT NOT NULL,
    rule_id TEXT NOT NULL,
    decision_at TIMESTAMPTZ NOT NULL,
    stop NUMERIC(20, 6),
    inputs JSONB NOT NULL,
    created_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    CONSTRAINT pk_plan_snapshots PRIMARY KEY (plan_id),
    CONSTRAINT fk_plan_snapshots_account_id_trade_id FOREIGN KEY (account_id, trade_id) REFERENCES positions (account_id, trade_id) ON DELETE RESTRICT,
    CONSTRAINT fk_plan_snapshots_account_id_rule_id FOREIGN KEY (account_id, rule_id) REFERENCES rule_versions (account_id, rule_id) ON DELETE RESTRICT,
    CONSTRAINT uq_plan_snapshots_trade_id UNIQUE (trade_id),
    CONSTRAINT ck_plan_snapshots_stop CHECK (stop > 0 AND stop < 'Infinity'::numeric),
    CONSTRAINT ck_plan_snapshots_inputs CHECK (jsonb_typeof(inputs) = 'object')
);

CREATE TABLE previews (
    preview_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    principal_id TEXT NOT NULL,
    instrument_id TEXT NOT NULL,
    trade_id TEXT,
    side TEXT NOT NULL,
    segment TEXT NOT NULL,
    quantity BIGINT NOT NULL,
    stop NUMERIC(20, 6),
    rule_id TEXT NOT NULL,
    quote_id TEXT NOT NULL,
    price NUMERIC(20, 6) NOT NULL,
    replay_at TIMESTAMPTZ NOT NULL,
    account_revision BIGINT NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    consumed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    CONSTRAINT pk_previews PRIMARY KEY (preview_id),
    CONSTRAINT fk_previews_principal_id_account_id FOREIGN KEY (principal_id, account_id) REFERENCES accounts (principal_id, account_id) ON DELETE RESTRICT,
    CONSTRAINT fk_previews_instrument_id FOREIGN KEY (instrument_id) REFERENCES instruments (instrument_id) ON DELETE RESTRICT,
    CONSTRAINT fk_previews_account_id_trade_id FOREIGN KEY (account_id, trade_id) REFERENCES positions (account_id, trade_id) ON DELETE RESTRICT,
    CONSTRAINT fk_previews_account_id_rule_id FOREIGN KEY (account_id, rule_id) REFERENCES rule_versions (account_id, rule_id) ON DELETE RESTRICT,
    CONSTRAINT uq_previews_account_id_preview_id UNIQUE (account_id, preview_id),
    CONSTRAINT ck_previews_side CHECK (side IN ('buy', 'sell')),
    CONSTRAINT ck_previews_segment CHECK (segment IN ('intraday', 'delivery')),
    CONSTRAINT ck_previews_quantity CHECK (quantity > 0),
    CONSTRAINT ck_previews_account_revision CHECK (account_revision > 0),
    CONSTRAINT ck_previews_stop CHECK (stop > 0 AND stop < 'Infinity'::numeric),
    CONSTRAINT ck_previews_price CHECK (price > 0 AND price < 'Infinity'::numeric),
    CONSTRAINT ck_previews_side_fields CHECK (CASE side WHEN 'buy' THEN trade_id IS NULL AND stop IS NOT NULL AND stop < price ELSE trade_id IS NOT NULL AND stop IS NULL END),
    CONSTRAINT fk_previews_quote_id FOREIGN KEY (quote_id) REFERENCES observations (observation_id) ON DELETE RESTRICT
);
CREATE INDEX ix_previews_expiry ON previews (account_id, expires_at);

CREATE TABLE paper_orders (
    order_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    trade_id TEXT NOT NULL,
    preview_id TEXT,
    side TEXT NOT NULL,
    quantity BIGINT NOT NULL,
    origin TEXT NOT NULL,
    executed_at TIMESTAMPTZ NOT NULL,
    auto_close_key TEXT,
    created_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    CONSTRAINT pk_paper_orders PRIMARY KEY (order_id),
    CONSTRAINT fk_paper_orders_account_id_trade_id FOREIGN KEY (account_id, trade_id) REFERENCES positions (account_id, trade_id) ON DELETE RESTRICT,
    CONSTRAINT fk_paper_orders_account_id_preview_id FOREIGN KEY (account_id, preview_id) REFERENCES previews (account_id, preview_id) ON DELETE RESTRICT,
    CONSTRAINT uq_paper_orders_account_id_order_id UNIQUE (account_id, order_id),
    CONSTRAINT uq_paper_orders_preview_id UNIQUE (preview_id),
    CONSTRAINT uq_paper_orders_auto_close_key UNIQUE (auto_close_key),
    CONSTRAINT ck_paper_orders_side CHECK (side IN ('buy', 'sell')),
    CONSTRAINT ck_paper_orders_origin CHECK (origin IN ('user', 'seed', 'session_close')),
    CONSTRAINT ck_paper_orders_quantity CHECK (quantity > 0),
    CONSTRAINT ck_paper_orders_preview_id CHECK ((origin = 'user') = (preview_id IS NOT NULL)),
    CONSTRAINT ck_paper_orders_auto_close_key CHECK ((origin = 'session_close') = (auto_close_key IS NOT NULL) AND (origin <> 'session_close' OR side = 'sell'))
);
CREATE INDEX ix_paper_orders_trade ON paper_orders (account_id, trade_id);

CREATE TABLE fills (
    fill_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    order_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    execution_id TEXT NOT NULL,
    quantity BIGINT NOT NULL,
    price NUMERIC(20, 6) NOT NULL,
    executed_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    CONSTRAINT pk_fills PRIMARY KEY (fill_id),
    CONSTRAINT fk_fills_account_id_order_id FOREIGN KEY (account_id, order_id) REFERENCES paper_orders (account_id, order_id) ON DELETE RESTRICT,
    CONSTRAINT uq_fills_account_id_fill_id UNIQUE (account_id, fill_id),
    CONSTRAINT uq_fills_account_id_provider_execution_id UNIQUE (account_id, provider, execution_id),
    CONSTRAINT ck_fills_quantity CHECK (quantity > 0),
    CONSTRAINT ck_fills_price CHECK (price > 0 AND price < 'Infinity'::numeric)
);
CREATE INDEX ix_fills_order ON fills (order_id, executed_at, fill_id);

CREATE TABLE ledger (
    entry_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    fill_id TEXT NOT NULL,
    cash_delta NUMERIC(20, 6) NOT NULL,
    posted_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    CONSTRAINT pk_ledger PRIMARY KEY (entry_id),
    CONSTRAINT fk_ledger_account_id_fill_id FOREIGN KEY (account_id, fill_id) REFERENCES fills (account_id, fill_id) ON DELETE RESTRICT,
    CONSTRAINT uq_ledger_fill_id UNIQUE (fill_id),
    CONSTRAINT ck_ledger_cash_delta CHECK (cash_delta <> 0 AND cash_delta < 'Infinity'::numeric)
);
CREATE INDEX ix_ledger_account ON ledger (account_id, posted_at, entry_id);

CREATE TABLE command_receipts (
    principal_id TEXT NOT NULL,
    operation TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    account_id TEXT NOT NULL,
    request_hash TEXT NOT NULL,
    order_id TEXT,
    status_code SMALLINT,
    response JSONB,
    committed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    CONSTRAINT pk_command_receipts PRIMARY KEY (principal_id, operation, idempotency_key),
    CONSTRAINT fk_command_receipts_principal_id_account_id FOREIGN KEY (principal_id, account_id) REFERENCES accounts (principal_id, account_id) ON DELETE RESTRICT,
    CONSTRAINT fk_command_receipts_account_id_order_id FOREIGN KEY (account_id, order_id) REFERENCES paper_orders (account_id, order_id) ON DELETE RESTRICT,
    CONSTRAINT uq_command_receipts_order_id UNIQUE (order_id),
    CONSTRAINT ck_command_receipts_operation CHECK (operation IN ('paper:confirm', 'paper:advance')),
    CONSTRAINT ck_command_receipts_status_code CHECK (status_code >= 200 AND status_code < 300),
    CONSTRAINT ck_command_receipts_response CHECK (jsonb_typeof(response) = 'object'),
    CONSTRAINT ck_command_receipts_result CHECK (num_nulls(status_code, response, committed_at) IN (0, 3)),
    CONSTRAINT ck_command_receipts_order_id CHECK (CASE operation WHEN 'paper:confirm' THEN (order_id IS NULL) = (committed_at IS NULL) ELSE order_id IS NULL END)
);
"""

JOBS_AND_EVIDENCE = """
CREATE TABLE threads (
    thread_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    CONSTRAINT pk_threads PRIMARY KEY (thread_id),
    CONSTRAINT fk_threads_account_id FOREIGN KEY (account_id) REFERENCES accounts (account_id) ON DELETE RESTRICT,
    CONSTRAINT uq_threads_account_id_thread_id UNIQUE (account_id, thread_id)
);
CREATE INDEX ix_threads_account ON threads (account_id, updated_at);

CREATE TABLE investigations (
    investigation_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    thread_id TEXT NOT NULL,
    trace_id TEXT NOT NULL,
    mode TEXT NOT NULL,
    dataset_id TEXT NOT NULL,
    as_of TIMESTAMPTZ NOT NULL,
    status TEXT NOT NULL,
    revision BIGINT NOT NULL,
    request JSONB NOT NULL,
    workflows TEXT[] NOT NULL,
    versions JSONB NOT NULL,
    remaining_models INTEGER NOT NULL,
    remaining_tools INTEGER NOT NULL,
    clarifications INTEGER NOT NULL,
    pending_field TEXT,
    deadline_at TIMESTAMPTZ,
    lease_owner TEXT,
    lease_epoch BIGINT NOT NULL,
    lease_until TIMESTAMPTZ,
    last_seq BIGINT NOT NULL,
    finished_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    CONSTRAINT pk_investigations PRIMARY KEY (investigation_id),
    CONSTRAINT fk_investigations_account_id_thread_id FOREIGN KEY (account_id, thread_id) REFERENCES threads (account_id, thread_id) ON DELETE RESTRICT,
    CONSTRAINT fk_investigations_dataset_id FOREIGN KEY (dataset_id) REFERENCES datasets (dataset_id) ON DELETE RESTRICT,
    CONSTRAINT uq_investigations_account_id_investigation_id UNIQUE (account_id, investigation_id),
    CONSTRAINT uq_investigations_trace_id UNIQUE (trace_id),
    CONSTRAINT ck_investigations_mode CHECK (mode IN ('offline_replay', 'connected_evaluation')),
    CONSTRAINT ck_investigations_status CHECK (status IN ('queued', 'running', 'needs_clarification', 'completed', 'partial', 'failed', 'cancelled')),
    CONSTRAINT ck_investigations_revision CHECK (revision > 0),
    CONSTRAINT ck_investigations_request CHECK (jsonb_typeof(request) = 'object'),
    CONSTRAINT ck_investigations_versions CHECK (jsonb_typeof(versions) = 'object'),
    CONSTRAINT ck_investigations_workflows CHECK (cardinality(workflows) <= 5 AND workflows <@ ARRAY['F01', 'F02', 'F03', 'F04', 'F05']::text[]),
    CONSTRAINT ck_investigations_remaining_models CHECK (remaining_models BETWEEN 0 AND 3),
    CONSTRAINT ck_investigations_remaining_tools CHECK (remaining_tools BETWEEN 0 AND 8),
    CONSTRAINT ck_investigations_clarifications CHECK (clarifications BETWEEN 0 AND 2),
    CONSTRAINT ck_investigations_pending_field CHECK (pending_field IN ('trade_id', 'instrument_id', 'instrument', 'symbol', 'as_of', 'from_date', 'to_date', 'quantity', 'entry', 'stop', 'segment', 'claim', 'workflow')),
    CONSTRAINT ck_investigations_pause CHECK ((status = 'needs_clarification') = (pending_field IS NOT NULL)),
    CONSTRAINT ck_investigations_lease CHECK ((lease_owner IS NULL) = (lease_until IS NULL) AND (status <> 'running' OR lease_owner IS NOT NULL) AND (status <> 'needs_clarification' OR (lease_owner IS NULL AND deadline_at IS NULL))),
    CONSTRAINT ck_investigations_lease_epoch CHECK (lease_epoch >= 0),
    CONSTRAINT ck_investigations_last_seq CHECK (last_seq >= 0),
    CONSTRAINT ck_investigations_finished_at CHECK ((status IN ('completed', 'partial', 'failed', 'cancelled')) = (finished_at IS NOT NULL))
);
CREATE INDEX ix_investigations_history ON investigations (account_id, created_at DESC);
CREATE INDEX ix_investigations_lease ON investigations (lease_until) WHERE status = 'running';
CREATE INDEX ix_investigations_queued ON investigations (status, created_at) WHERE status = 'queued';
CREATE INDEX ix_investigations_thread ON investigations (account_id, thread_id);

CREATE TABLE investigation_events (
    investigation_id TEXT NOT NULL,
    seq BIGINT NOT NULL,
    account_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    payload JSONB NOT NULL,
    created_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    CONSTRAINT pk_investigation_events PRIMARY KEY (investigation_id, seq),
    CONSTRAINT fk_investigation_events_account_id_investigation_id FOREIGN KEY (account_id, investigation_id) REFERENCES investigations (account_id, investigation_id) ON DELETE RESTRICT,
    CONSTRAINT ck_investigation_events_seq CHECK (seq > 0),
    CONSTRAINT ck_investigation_events_kind CHECK (kind IN ('queued', 'workflow_started', 'tool_completed', 'finding', 'needs_clarification', 'terminal')),
    CONSTRAINT ck_investigation_events_payload CHECK (jsonb_typeof(payload) = 'object')
);
CREATE UNIQUE INDEX uq_investigation_events_terminal ON investigation_events (investigation_id) WHERE kind = 'terminal';

CREATE TABLE reports (
    investigation_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    schema_version TEXT NOT NULL,
    body JSONB NOT NULL,
    mode TEXT NOT NULL,
    created_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    CONSTRAINT pk_reports PRIMARY KEY (investigation_id),
    CONSTRAINT fk_reports_account_id_investigation_id FOREIGN KEY (account_id, investigation_id) REFERENCES investigations (account_id, investigation_id) ON DELETE RESTRICT,
    CONSTRAINT ck_reports_body CHECK (jsonb_typeof(body) = 'object'),
    CONSTRAINT ck_reports_mode CHECK (mode IN ('offline_replay', 'connected_evaluation'))
);

CREATE TABLE evidence (
    investigation_id TEXT NOT NULL,
    evidence_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    observation_id TEXT,
    ref TEXT NOT NULL,
    source_at TIMESTAMPTZ NOT NULL,
    available_at TIMESTAMPTZ NOT NULL,
    purpose TEXT NOT NULL,
    snapshot JSONB,
    created_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    CONSTRAINT pk_evidence PRIMARY KEY (investigation_id, evidence_id),
    CONSTRAINT fk_evidence_account_id_investigation_id FOREIGN KEY (account_id, investigation_id) REFERENCES investigations (account_id, investigation_id) ON DELETE RESTRICT,
    CONSTRAINT fk_evidence_observation_id FOREIGN KEY (observation_id) REFERENCES observations (observation_id) ON DELETE RESTRICT,
    CONSTRAINT ck_evidence_purpose CHECK (purpose IN ('decision', 'outcome')),
    CONSTRAINT ck_evidence_snapshot CHECK (jsonb_typeof(snapshot) = 'object')
);
CREATE INDEX ix_evidence_observation ON evidence (observation_id);

CREATE TABLE tool_runs (
    run_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    investigation_id TEXT NOT NULL,
    logical_call_id TEXT NOT NULL,
    attempt INTEGER NOT NULL,
    alias TEXT NOT NULL,
    outcome TEXT NOT NULL,
    elapsed_ms INTEGER NOT NULL,
    reason_code TEXT,
    created_at TIMESTAMPTZ DEFAULT now() NOT NULL,
    CONSTRAINT pk_tool_runs PRIMARY KEY (run_id),
    CONSTRAINT fk_tool_runs_account_id_investigation_id FOREIGN KEY (account_id, investigation_id) REFERENCES investigations (account_id, investigation_id) ON DELETE RESTRICT,
    CONSTRAINT uq_tool_runs_investigation_id_logical_call_id_attempt UNIQUE (investigation_id, logical_call_id, attempt),
    CONSTRAINT ck_tool_runs_attempt CHECK (attempt > 0),
    CONSTRAINT ck_tool_runs_outcome CHECK (outcome IN ('ok', 'tool_denied', 'invalid_argument', 'scope_mismatch', 'source_unavailable', 'stale_data', 'conflicting_evidence', 'invalid_output', 'budget_exhausted', 'timeout', 'cancelled')),
    CONSTRAINT ck_tool_runs_elapsed_ms CHECK (elapsed_ms >= 0)
);
"""

# Grants cover append-only tables. These triggers cover rows that become final after an update.
GUARDS = """
CREATE FUNCTION reject_final_row_update() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    RAISE EXCEPTION USING ERRCODE = 'integrity_constraint_violation',
        MESSAGE = TG_TABLE_NAME || ' row is final', CONSTRAINT = TG_NAME;
END $$;

CREATE TRIGGER trg_positions_final BEFORE UPDATE ON positions
    FOR EACH ROW WHEN (OLD.state = 'closed')
    EXECUTE FUNCTION reject_final_row_update();
CREATE TRIGGER trg_previews_final BEFORE UPDATE ON previews
    FOR EACH ROW WHEN (OLD.consumed_at IS NOT NULL)
    EXECUTE FUNCTION reject_final_row_update();
CREATE TRIGGER trg_command_receipts_final BEFORE UPDATE ON command_receipts
    FOR EACH ROW WHEN (OLD.committed_at IS NOT NULL)
    EXECUTE FUNCTION reject_final_row_update();
CREATE TRIGGER trg_investigations_final BEFORE UPDATE ON investigations
    FOR EACH ROW WHEN (OLD.status IN ('completed', 'partial', 'failed', 'cancelled'))
    EXECUTE FUNCTION reject_final_row_update();

CREATE FUNCTION require_complete_receipt() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF EXISTS (
        SELECT FROM public.command_receipts r
        WHERE r.principal_id = NEW.principal_id AND r.operation = NEW.operation
            AND r.idempotency_key = NEW.idempotency_key AND r.committed_at IS NULL
    ) THEN
        RAISE EXCEPTION USING ERRCODE = 'integrity_constraint_violation',
            MESSAGE = 'command receipt is incomplete', CONSTRAINT = TG_NAME;
    END IF;
    RETURN NULL;
END $$;

CREATE CONSTRAINT TRIGGER trg_command_receipts_complete AFTER INSERT ON command_receipts
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION require_complete_receipt();

-- V1 has no fees or slippage, so one fill moves exactly quantity x price. AFTER, so that the
-- foreign key reports a missing or foreign fill first.
CREATE FUNCTION require_exact_ledger_amount() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF NEW.cash_delta IS DISTINCT FROM (
        SELECT CASE o.side WHEN 'buy' THEN -f.quantity ELSE f.quantity END * f.price
        FROM public.fills f JOIN public.paper_orders o ON o.order_id = f.order_id
        WHERE f.fill_id = NEW.fill_id AND f.account_id = NEW.account_id
    ) THEN
        RAISE EXCEPTION USING ERRCODE = 'integrity_constraint_violation',
            MESSAGE = 'ledger amount contradicts its fill', CONSTRAINT = TG_NAME;
    END IF;
    RETURN NULL;
END $$;

CREATE TRIGGER trg_ledger_amount AFTER INSERT OR UPDATE ON ledger
    FOR EACH ROW EXECUTE FUNCTION require_exact_ledger_amount();

REVOKE ALL ON FUNCTION reject_final_row_update(), require_complete_receipt(),
    require_exact_ledger_amount() FROM PUBLIC;
"""

# No DELETE, TRUNCATE or DDL, and nothing on alembic_version. UPDATE is limited to the columns
# a service transaction changes. Identity and market rows are written by local setup only.
GRANTS = """
GRANT SELECT ON principals, api_keys, datasets, accounts, sessions, instruments, observations
    TO quantora_app;
GRANT SELECT, INSERT ON rule_versions, positions, plan_snapshots, previews, paper_orders, fills,
    ledger, command_receipts, threads, investigations, investigation_events, reports, evidence,
    tool_runs TO quantora_app;
GRANT UPDATE (cash, replay_at, revision) ON accounts TO quantora_app;
GRANT UPDATE (state, open_qty, closed_at) ON positions TO quantora_app;
GRANT UPDATE (consumed_at) ON previews TO quantora_app;
GRANT UPDATE (order_id, status_code, response, committed_at) ON command_receipts TO quantora_app;
GRANT UPDATE (updated_at) ON threads TO quantora_app;
GRANT UPDATE (as_of, status, revision, request, workflows, versions, remaining_models,
    remaining_tools, clarifications, pending_field, deadline_at, lease_owner, lease_epoch,
    lease_until, last_seq, finished_at) ON investigations TO quantora_app;
"""


def upgrade() -> None:
    for script in (IDENTITY_AND_MARKET, PAPER, JOBS_AND_EVIDENCE, GUARDS, GRANTS):
        op.execute(script)


def downgrade() -> None:
    """Only for an empty schema. Recover populated data from a tested backup instead."""
    # Lock before looking, or a write that commits while DROP waits would be lost. Give up after
    # five seconds rather than queue ahead of the application.
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.execute("LOCK TABLE principals, datasets, instruments IN ACCESS EXCLUSIVE MODE")
    op.execute("""
DO $$ BEGIN
    -- Every other table references one of these three.
    IF EXISTS (SELECT FROM principals) OR EXISTS (SELECT FROM datasets)
        OR EXISTS (SELECT FROM instruments) THEN
        RAISE EXCEPTION 'refusing to drop a populated schema';
    END IF;
END $$""")
    op.execute("""
DROP TABLE tool_runs, evidence, reports, investigation_events, investigations, threads,
    command_receipts, ledger, fills, paper_orders, previews, plan_snapshots, positions,
    rule_versions, observations, instruments, sessions, accounts, datasets, api_keys, principals
""")
    op.execute("""
DROP FUNCTION reject_final_row_update(), require_complete_receipt(), require_exact_ledger_amount()
""")
