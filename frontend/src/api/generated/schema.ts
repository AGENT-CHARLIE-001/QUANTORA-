// Generated from contracts/openapi.json. Do not edit.
// Regenerate from the repository root: npm --prefix tools/client-types run generate

export interface paths {
    "/api/v1/health": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description Readiness of mandatory persistence and quota enforcement. */
        get: operations["getHealth"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/token": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description Local login. The same 401 covers unknown users. */
        post: operations["createToken"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/portfolio": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description Account snapshot, before fees. Totals are null when marks are missing. Requires scope portfolio:read. */
        get: operations["getPortfolio"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/trades": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description Trades with fills, by opened_at then trade_id, descending. Requires scope portfolio:read. */
        get: operations["listTrades"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/rules": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description Confirm a complete, immutable rule version. Requires scope rules:write. */
        post: operations["createRuleVersion"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/paper/previews": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description Check a simulated order. Domain violations are a 200 with null preview_id. Requires scope paper:preview. */
        post: operations["createPaperPreview"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/paper/orders": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description Confirm a preview. An identical retry returns the original receipt with 201. Requires scope paper:confirm. */
        post: operations["createPaperOrder"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/paper/advance": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description Move the simulation clock forward. A retry with the same key returns the stored outcome. Requires scope paper:advance. */
        post: operations["advancePaperClock"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/investigations": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description Queue an investigation. F01, F02, F03, F05 also require portfolio:read. Requires scope investigations:run. */
        post: operations["createInvestigation"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/investigations/{id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description Current state or report. Completed and partial reports carry workflow_results with one outcome per selected workflow. Partial means some required work failed and verified results survived. Findings name no trade, so a report holds at most one core amount of each kind: gross_pnl, planned_risk, limit_excess and loss_beyond_plan. Amounts for each trade are in workflow_results. Requires scope investigations:read. */
        get: operations["getInvestigation"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/investigations/{id}/events": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description Progress stream. The request must send Accept: text/event-stream. Use authenticated fetch. Closing the stream does not cancel the investigation. Requires scope investigations:read. */
        get: operations["streamInvestigationEvents"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/investigations/{id}/clarify": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description Answer the requested field only. At most two clarification cycles. Requires scope investigations:run. */
        post: operations["clarifyInvestigation"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/investigations/{id}/cancel": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description Send no body. Repeating it on a terminal investigation preserves that state. Requires scope investigations:run. */
        post: operations["cancelInvestigation"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/market/instruments": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description Instruments with stored market data in the account's dataset, by symbol then instrument_id. Never shortened: more than 100 matches is a 422 on symbol_prefix. Requires scope portfolio:read. */
        get: operations["listInstruments"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/market/candles": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description One series of closed bars, ascending by close, from stored observations only. No bar closed or became available after as_of. A null series means that no bar of this interval is visible at as_of. A series with no bars means that none closed in the requested dates. Missing bars are left out and never filled. No value means live. Requires scope portfolio:read. */
        get: operations["listCandles"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
}
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
        /** Accepted */
        Accepted: {
            /** Investigation Id */
            investigation_id: string;
            /** Revision */
            revision: number;
            /** Thread Id */
            thread_id: string;
            /** Trace Id */
            trace_id: string;
            /**
             * Status
             * @constant
             */
            status: "queued";
            /** Stream Url */
            stream_url: string;
        };
        /** Active */
        Active: {
            /** Investigation Id */
            investigation_id: string;
            /** Revision */
            revision: number;
            /** Thread Id */
            thread_id: string;
            /** Trace Id */
            trace_id: string;
            /**
             * Mode
             * @enum {string}
             */
            mode: "offline_replay" | "connected_evaluation";
            /**
             * As Of
             * Format: date-time
             */
            as_of: string;
            /** Workflows */
            workflows: ("F01" | "F02" | "F03" | "F04" | "F05")[];
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            status: "queued" | "running";
            /** Current Stage */
            current_stage?: string;
        };
        /** Advance */
        Advance: {
            /** Expected Revision */
            expected_revision: number;
            /**
             * To
             * Format: date-time
             */
            to: string;
        };
        /** Advanced */
        Advanced: {
            /**
             * Replay At
             * Format: date-time
             */
            replay_at: string;
            /** Account Revision */
            account_revision: number;
            /** Auto Closed Trade Ids */
            auto_closed_trade_ids: string[];
            /** Unresolved Trade Ids */
            unresolved_trade_ids: string[];
        };
        /** AmountCheck */
        AmountCheck: {
            /**
             * State
             * @enum {string}
             */
            state: "pass" | "violation" | "unknown";
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            rule: "cash_required" | "exposure_pct" | "fill_price" | "planned_risk" | "projected_daily_loss" | "stop_below_entry";
            /** Actual */
            actual: string | null;
            /** Threshold */
            threshold: string | null;
        };
        /** Autopsy */
        Autopsy: {
            /**
             * Failed Work
             * @default []
             */
            failed_work?: string[];
            /** Trade Id */
            trade_id: string;
            /** Timeline */
            timeline: string[];
            /** Gross Pnl */
            gross_pnl: string;
            /** Planned Risk */
            planned_risk: string | components["schemas"]["Unavailable"];
            /** Loss Beyond Plan */
            loss_beyond_plan: string | components["schemas"]["Unavailable"];
            /** Hypothetical Sale */
            hypothetical_sale: components["schemas"]["Hypothetical"] | components["schemas"]["Unavailable"] | components["schemas"]["NotRequested"];
            /** Benchmark */
            benchmark?: components["schemas"]["Benchmark"] | components["schemas"]["Unavailable"];
        };
        /** AutopsyInput */
        AutopsyInput: {
            /** Benchmark */
            benchmark?: string;
            /** Hypothetical */
            hypothetical?: boolean;
        };
        /**
         * Bar
         * @description Synthetic NSE candle. Source.at is bar close, not publication time.
         */
        Bar: {
            /**
             * Exchange
             * @constant
             */
            exchange: "NSE";
            /** Instrument Id */
            instrument_id: string;
            /** Interval */
            interval: string;
            /** Adjustment Basis */
            adjustment_basis: string;
            /** Open */
            open: string;
            /** High */
            high: string;
            /** Low */
            low: string;
            /** Close */
            close: string;
            /** Volume */
            volume: number;
        };
        /** Behaviour */
        Behaviour: {
            /**
             * Failed Work
             * @default []
             */
            failed_work?: string[];
            /**
             * From Date
             * Format: date
             */
            from_date: string;
            /**
             * To Date
             * Format: date
             */
            to_date: string;
            /** Excluded */
            excluded: number;
            /** Comparisons */
            comparisons: components["schemas"]["Comparison"][];
            /** Frequency */
            frequency: components["schemas"]["Frequency"][];
            /** Sample Limitations */
            sample_limitations: string[];
        };
        /** BehaviourInput */
        BehaviourInput: {
            /**
             * From Date
             * Format: date
             */
            from_date?: string;
            /**
             * To Date
             * Format: date
             */
            to_date?: string;
            /**
             * Segment
             * @enum {string}
             */
            segment?: "intraday" | "delivery";
        };
        /** Benchmark */
        Benchmark: {
            /** Instrument Id */
            instrument_id: string;
            /** Stock Return Pct */
            stock_return_pct: string;
            /** Benchmark Return Pct */
            benchmark_return_pct: string;
            /** Evidence */
            evidence: string[];
        };
        /** CancelResult */
        CancelResult: {
            /** Investigation Id */
            investigation_id: string;
            /** Revision */
            revision: number;
            /**
             * Status
             * @enum {string}
             */
            status: "completed" | "partial" | "failed" | "cancelled";
        };
        /** Cancelled */
        Cancelled: {
            /** Investigation Id */
            investigation_id: string;
            /** Revision */
            revision: number;
            /** Thread Id */
            thread_id: string;
            /** Trace Id */
            trace_id: string;
            /**
             * Mode
             * @enum {string}
             */
            mode: "offline_replay" | "connected_evaluation";
            /**
             * As Of
             * Format: date-time
             */
            as_of: string;
            /** Workflows */
            workflows: ("F01" | "F02" | "F03" | "F04" | "F05")[];
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            status: "cancelled";
        };
        /**
         * Candle
         * @description A closed bar. at is its close, and id is the stored observation.
         */
        Candle: {
            /** Id */
            id: string;
            /**
             * At
             * Format: date-time
             */
            at: string;
            /**
             * Available At
             * Format: date-time
             */
            available_at: string;
            /** Open */
            open: string;
            /** High */
            high: string;
            /** Low */
            low: string;
            /** Close */
            close: string;
            /** Volume */
            volume: number;
        };
        /**
         * Candles
         * @description One series, ascending by close. A null series means that no bar is visible at as_of.
         */
        Candles: {
            /**
             * Interval
             * @enum {string}
             */
            interval: "1m" | "1d";
            /**
             * From Date
             * Format: date
             */
            from_date: string;
            /**
             * To Date
             * Format: date
             */
            to_date: string;
            instrument: components["schemas"]["Instrument"];
            /** Dataset Id */
            dataset_id: string;
            /**
             * As Of
             * Format: date-time
             */
            as_of: string;
            /**
             * Replay At
             * Format: date-time
             */
            replay_at: string;
            series: components["schemas"]["Series"] | null;
            /** Bars */
            bars: components["schemas"]["Candle"][];
        };
        /** Claim */
        Claim: {
            /** Original */
            original: string;
            /** Interpretation */
            interpretation: string;
            /** Observed */
            observed: string | null;
            /** Source At */
            source_at: string | null;
            /**
             * Verdict
             * @enum {string}
             */
            verdict: "supported" | "contradicted" | "insufficient evidence" | "conflicting evidence" | "unverifiable";
            /** Evidence */
            evidence: string[];
            /** Absence Reason */
            absence_reason?: string;
        };
        /** ClaimInput */
        ClaimInput: {
            /** Claim */
            claim?: string;
            /** Symbol */
            symbol?: string;
            /** Claims */
            claims?: string[];
        };
        /** ClaimReply */
        ClaimReply: {
            /** Expected Revision */
            expected_revision: number;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            field: "claim";
            /** Value */
            value: string;
        };
        /** Claims */
        Claims: {
            /**
             * Failed Work
             * @default []
             */
            failed_work?: string[];
            /** Claims */
            claims: components["schemas"]["Claim"][];
        };
        /** Clarification */
        Clarification: {
            /**
             * Field
             * @enum {string}
             */
            field: "trade_id" | "instrument_id" | "instrument" | "symbol" | "as_of" | "from_date" | "to_date" | "quantity" | "entry" | "stop" | "segment" | "claim" | "workflow";
            /** Question */
            question: string;
        };
        /** ClarifyCommand */
        ClarifyCommand: components["schemas"]["ReferenceReply"] | components["schemas"]["DayReply"] | components["schemas"]["InstantReply"] | components["schemas"]["QuantityReply"] | components["schemas"]["PriceReply"] | components["schemas"]["SegmentReply"] | components["schemas"]["ClaimReply"] | components["schemas"]["WorkflowReply"];
        /**
         * CompactReport
         * @description Read-only compatibility for the API section 5 illustration. Never used by ROUTES. No operation returns this shape. It exists only to read the abbreviated API section 5 example. Producers must emit Report with workflow_results.
         */
        CompactReport: {
            /** Investigation Id */
            investigation_id: string;
            /** Revision */
            revision: number;
            /** Thread Id */
            thread_id: string;
            /** Trace Id */
            trace_id: string;
            /**
             * Mode
             * @enum {string}
             */
            mode: "offline_replay" | "connected_evaluation";
            /**
             * As Of
             * Format: date-time
             */
            as_of: string;
            /** Workflows */
            workflows: ("F01" | "F02" | "F03" | "F04" | "F05")[];
            /**
             * Status
             * @constant
             */
            status: "completed";
            /** Findings */
            findings: (components["schemas"]["MonetaryFinding"] | components["schemas"]["Observation"])[];
            /** Sources */
            sources: components["schemas"]["Source"][];
            /** Limitations */
            limitations: string[];
        };
        /** Comparison */
        Comparison: {
            /**
             * Metric
             * @enum {string}
             */
            metric: "holding_seconds" | "next_entry_inr";
            after_win: components["schemas"]["Group"];
            after_loss: components["schemas"]["Group"];
            /**
             * Sample
             * @enum {string}
             */
            sample: "sufficient" | "insufficient";
            /** Difference Pct */
            difference_pct: string | components["schemas"]["Unavailable"];
            /** Evidence */
            evidence: string[];
        };
        /** Confirm */
        Confirm: {
            /** Preview Id */
            preview_id: string;
            /**
             * Confirmed
             * @constant
             */
            confirmed: true;
        };
        /** CountCheck */
        CountCheck: {
            /**
             * State
             * @enum {string}
             */
            state: "pass" | "violation" | "unknown";
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            rule: "daily_entries" | "quantity";
            /** Actual */
            actual: number | null;
            /** Threshold */
            threshold: number | null;
        };
        /** DayReply */
        DayReply: {
            /** Expected Revision */
            expected_revision: number;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            field: "from_date" | "to_date";
            /**
             * Value
             * Format: date
             */
            value: string;
        };
        /** Entry */
        Entry: {
            /** Instrument Id */
            instrument_id: string;
            /**
             * Segment
             * @enum {string}
             */
            segment: "intraday" | "delivery";
            /** Quantity */
            quantity: number;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            side: "buy";
            /** Stop */
            stop: string;
        };
        /** Error */
        Error: {
            /** Code */
            code: string;
            /** Message */
            message: string;
            /** Retryable */
            retryable: boolean;
            /** Trace Id */
            trace_id: string;
            /** Fields */
            fields?: components["schemas"]["FieldIssue"][];
        };
        /** Event */
        Event: components["schemas"]["Queued"] | components["schemas"]["Started"] | components["schemas"]["Tool"] | components["schemas"]["Finding"] | components["schemas"]["Pause"] | components["schemas"]["Terminal"];
        /** Exit */
        Exit: {
            /** Instrument Id */
            instrument_id: string;
            /**
             * Segment
             * @enum {string}
             */
            segment: "intraday" | "delivery";
            /** Quantity */
            quantity: number;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            side: "sell";
            /** Trade Id */
            trade_id: string;
        };
        /** ExitCheck */
        ExitCheck: {
            /**
             * State
             * @enum {string}
             */
            state: "pass" | "violation" | "unknown";
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            rule: "ownership" | "session";
            /** Actual */
            actual: boolean | null;
            /** Threshold */
            threshold: boolean | null;
        };
        /** Failed */
        Failed: {
            /** Investigation Id */
            investigation_id: string;
            /** Revision */
            revision: number;
            /** Thread Id */
            thread_id: string;
            /** Trace Id */
            trace_id: string;
            /**
             * Mode
             * @enum {string}
             */
            mode: "offline_replay" | "connected_evaluation";
            /**
             * As Of
             * Format: date-time
             */
            as_of: string;
            /** Workflows */
            workflows: ("F01" | "F02" | "F03" | "F04" | "F05")[];
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            status: "failed";
            error: components["schemas"]["Error"];
        };
        /** FailedSection */
        FailedSection: {
            /**
             * Status
             * @constant
             */
            status: "failed";
            /** Reason */
            reason: string;
        };
        /**
         * FieldIssue
         * @description Only a schema path and a machine code. The access layer selects safe values.
         */
        FieldIssue: {
            /**
             * Path
             * @enum {string}
             */
            path: "Idempotency-Key" | "Last-Event-ID" | "as_of" | "body" | "config" | "config.earliest_entry_ist" | "config.max_entries" | "config.max_exposure_pct" | "config.max_projected_daily_loss" | "config.max_risk" | "config.require_above_sma20" | "confirmed" | "cursor" | "effective_at" | "expected_revision" | "expected_version" | "field" | "from_date" | "inputs" | "inputs.F01" | "inputs.F01.benchmark" | "inputs.F01.hypothetical" | "inputs.F02" | "inputs.F02.from_date" | "inputs.F02.rule_id" | "inputs.F02.to_date" | "inputs.F03" | "inputs.F03.from_date" | "inputs.F03.segment" | "inputs.F03.to_date" | "inputs.F04" | "inputs.F04.claim" | "inputs.F04.claims" | "inputs.F04.symbol" | "inputs.F05" | "inputs.F05.entry" | "inputs.F05.instrument_id" | "inputs.F05.quantity" | "inputs.F05.segment" | "inputs.F05.stop" | "instrument_id" | "interval" | "limit" | "login" | "password" | "preview_id" | "quantity" | "query" | "question" | "segment" | "side" | "stop" | "symbol" | "symbol_prefix" | "thread_id" | "to" | "to_date" | "trade_id" | "trade_ids" | "value" | "workflows";
            /**
             * Code
             * @enum {string}
             */
            code: "required" | "invalid" | "invalid_type" | "out_of_range" | "invalid_format" | "too_long" | "duplicate" | "conflict" | "positive_integer" | "unexpected_field";
        };
        /** Fill */
        Fill: {
            /** Fill Id */
            fill_id: string;
            /** Order Id */
            order_id: string;
            /**
             * Side
             * @enum {string}
             */
            side: "buy" | "sell";
            /** Quantity */
            quantity: number;
            /** Price */
            price: string;
            /**
             * Executed At
             * Format: date-time
             */
            executed_at: string;
        };
        /** Finding */
        Finding: {
            /** Id */
            id: number;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            event: "finding";
            data: components["schemas"]["FindingData"];
        };
        /**
         * FindingData
         * @description A safe projection. Do not stream values or provider content.
         */
        FindingData: {
            /** Kind */
            kind: string;
            /** Evidence */
            evidence: string[];
            /**
             * Verdict
             * @enum {string}
             */
            verdict?: "supported" | "contradicted" | "insufficient evidence" | "conflicting evidence" | "unverifiable" | "pass" | "violation" | "unknown" | "compliant" | "incomplete";
            /**
             * Workflow
             * @enum {string}
             */
            workflow?: "F01" | "F02" | "F03" | "F04" | "F05";
        };
        /** Fraction */
        Fraction: {
            /** Numerator */
            numerator: number;
            /** Denominator */
            denominator: number;
        };
        /**
         * Frequency
         * @description Entry orders in one session. Several fills of one order count once.
         */
        Frequency: {
            /**
             * Session
             * Format: date
             */
            session: string;
            /** Entries */
            entries: number;
            /** Evidence */
            evidence: string[];
            /**
             * Check
             * @description Omitted only when no entry limit applied to the session. A limit that could not be read is a check with state unknown. On the day a rule takes effect, a report without the check cannot be shown to be wrong, because it carries no opening time.
             */
            check?: components["schemas"]["FrequencyCheck"];
        };
        /**
         * FrequencyCheck
         * @description The daily entry limit in force for one session. The limit is inclusive.
         *
         *     The version effective when the session opened judges the whole session, even if another
         *     version takes effect during it.
         */
        FrequencyCheck: {
            /**
             * State
             * @enum {string}
             */
            state: "pass" | "violation" | "unknown";
            /** Observed */
            observed: number | null;
            /** Threshold */
            threshold: number | null;
            /** Rule Version */
            rule_version: number | null;
            /** Rule Effective At */
            rule_effective_at: string | null;
            /** Session Opens At */
            session_opens_at: string | null;
            /** Evidence */
            evidence: string[];
            /** Reason */
            reason?: string;
        };
        /** Group */
        Group: {
            /** Count */
            count: number;
            /** Median */
            median: string | null;
        };
        /** Guard */
        Guard: {
            /**
             * Failed Work
             * @default []
             */
            failed_work?: string[];
            /**
             * Status
             * @enum {string}
             */
            status: "compliant" | "violation" | "incomplete";
            /** Rule Version */
            rule_version: number | null;
            /** Checks */
            checks: (components["schemas"]["RiskAmount"] | components["schemas"]["RiskCount"] | components["schemas"]["RiskPosition"])[];
            /** Limit Excess */
            limit_excess?: string | components["schemas"]["Unavailable"];
        };
        /** GuardInput */
        GuardInput: {
            /** Instrument Id */
            instrument_id?: string;
            /** Entry */
            entry: string;
            /** Quantity */
            quantity: number;
            /**
             * Segment
             * @enum {string}
             */
            segment: "intraday" | "delivery";
            /** Stop */
            stop: string;
        };
        /** Health */
        Health: {
            /**
             * Status
             * @constant
             */
            status: "ready";
        };
        /** Hypothetical */
        Hypothetical: {
            /** Assumed Exit */
            assumed_exit: string;
            /** Gross Pnl */
            gross_pnl: string;
            /** Execution Uncertainty */
            execution_uncertainty: string;
            /** Evidence */
            evidence: string[];
        };
        /**
         * Inputs
         * @description The workflow key discriminates the input type, including for multi-intent jobs.
         */
        Inputs: {
            /** F01 */
            F01?: components["schemas"]["AutopsyInput"];
            /** F02 */
            F02?: components["schemas"]["StrategyInput"];
            /** F03 */
            F03?: components["schemas"]["BehaviourInput"];
            /** F04 */
            F04?: components["schemas"]["ClaimInput"];
            /** F05 */
            F05?: components["schemas"]["GuardInput"];
        };
        /** InstantReply */
        InstantReply: {
            /** Expected Revision */
            expected_revision: number;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            field: "as_of";
            /**
             * Value
             * Format: date-time
             */
            value: string;
        };
        /** Instrument */
        Instrument: {
            /** Instrument Id */
            instrument_id: string;
            /**
             * Exchange
             * @constant
             */
            exchange: "NSE";
            /** Symbol */
            symbol: string;
            /**
             * Currency
             * @constant
             */
            currency: "INR";
        };
        /** InstrumentList */
        InstrumentList: {
            /** Dataset Id */
            dataset_id: string;
            /**
             * Replay At
             * Format: date-time
             */
            replay_at: string;
            /** Items */
            items: components["schemas"]["Instrument"][];
        };
        /** Investigation */
        Investigation: components["schemas"]["Active"] | components["schemas"]["Paused"] | components["schemas"]["Failed"] | components["schemas"]["Cancelled"] | components["schemas"]["Report"];
        /** InvestigationCommand */
        InvestigationCommand: {
            /** Question */
            question?: string;
            /** Workflows */
            workflows?: ("F01" | "F02" | "F03" | "F04" | "F05")[];
            /** Trade Ids */
            trade_ids?: string[];
            /** Instrument Id */
            instrument_id?: string;
            /**
             * As Of
             * Format: date-time
             */
            as_of?: string;
            /** Thread Id */
            thread_id?: string;
            inputs?: components["schemas"]["Inputs"];
        };
        /** Login */
        Login: {
            /** Login */
            login: string;
            /**
             * Password
             * Format: password
             */
            password: string;
        };
        /** MonetaryFinding */
        MonetaryFinding: {
            /** Kind */
            kind: string;
            /** Inr */
            inr: string;
            /** Evidence */
            evidence: string[];
        };
        /** MovingAverageRule */
        MovingAverageRule: {
            /**
             * State
             * @enum {string}
             */
            state: "pass" | "violation" | "unknown";
            /** Rule Version */
            rule_version: number;
            /** Evidence */
            evidence: string[];
            /** Reason */
            reason?: string;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            rule: "above_sma20";
            /** Observed */
            observed: string | null;
            /** Threshold */
            threshold: string | null;
        };
        /** NotRequested */
        NotRequested: {
            /**
             * State
             * @constant
             */
            state: "not_requested";
        };
        /** Observation */
        Observation: {
            /** Kind */
            kind: string;
            /** Evidence */
            evidence: string[];
            /**
             * Verdict
             * @enum {string}
             */
            verdict?: "supported" | "contradicted" | "insufficient evidence" | "conflicting evidence" | "unverifiable" | "pass" | "violation" | "unknown" | "compliant" | "incomplete";
            /** Observed */
            observed: string | null;
        };
        /** OpenTrade */
        OpenTrade: {
            /**
             * Failed Work
             * @default []
             */
            failed_work?: string[];
            /** Trade Id */
            trade_id: string;
            /** Open Quantity */
            open_quantity: number;
            /** Reason */
            reason: string;
            /** Evidence */
            evidence: string[];
        };
        /** Pause */
        Pause: {
            /** Id */
            id: number;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            event: "needs_clarification";
            data: components["schemas"]["PauseData"];
        };
        /** PauseData */
        PauseData: {
            /**
             * Field
             * @enum {string}
             */
            field: "trade_id" | "instrument_id" | "instrument" | "symbol" | "as_of" | "from_date" | "to_date" | "quantity" | "entry" | "stop" | "segment" | "claim" | "workflow";
            /** Question */
            question: string;
            /** Revision */
            revision: number;
        };
        /** Paused */
        Paused: {
            /** Investigation Id */
            investigation_id: string;
            /** Revision */
            revision: number;
            /** Thread Id */
            thread_id: string;
            /** Trace Id */
            trace_id: string;
            /**
             * Mode
             * @enum {string}
             */
            mode: "offline_replay" | "connected_evaluation";
            /**
             * As Of
             * Format: date-time
             */
            as_of: string;
            /** Workflows */
            workflows: ("F01" | "F02" | "F03" | "F04" | "F05")[];
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            status: "needs_clarification";
            clarification: components["schemas"]["Clarification"];
        };
        /**
         * Plan
         * @description The plan recorded for one trade at entry.
         *
         *     Send trade_id whenever the report covers other trades. The plan of the F01 trade is the one
         *     its planned risk finding cites, or else the plan named for that trade. Only when no plan is
         *     named for it is an unnamed plan that no other F02 trade cites treated as its plan.
         */
        Plan: {
            /** Trade Id */
            trade_id?: string;
            /** Stop */
            stop: string | null;
            /** Max Risk */
            max_risk: string;
            /** Rule Version */
            rule_version: number;
        };
        /** Portfolio */
        Portfolio: {
            /** Account Id */
            account_id: string;
            /** Account Revision */
            account_revision: number;
            /** Dataset Id */
            dataset_id: string;
            /**
             * As Of
             * Format: date-time
             */
            as_of: string;
            /**
             * Replay At
             * Format: date-time
             */
            replay_at: string;
            /**
             * Simulated
             * @constant
             */
            simulated: true;
            /** Cash */
            cash: string;
            /** Realised Gross Pnl */
            realised_gross_pnl: string;
            /** Unrealised Gross Pnl */
            unrealised_gross_pnl: string | null;
            /** Equity */
            equity: string | null;
            /** Positions */
            positions: components["schemas"]["Position"][];
            /** Missing Marks */
            missing_marks: string[];
        };
        /** Position */
        Position: {
            /** Trade Id */
            trade_id: string;
            /** Instrument Id */
            instrument_id: string;
            /** Symbol */
            symbol: string;
            /**
             * Segment
             * @enum {string}
             */
            segment: "intraday" | "delivery";
            /**
             * State
             * @enum {string}
             */
            state: "open" | "unresolved";
            /** Open Qty */
            open_qty: number;
            /** Average Entry */
            average_entry: string;
            /** Mark */
            mark: string | null;
            /** Mark At */
            mark_at: string | null;
            /** Source */
            source: string | null;
            /** Unrealised Gross Pnl */
            unrealised_gross_pnl: string | null;
        };
        /**
         * PositionBlock
         * @description An existing or unresolved long blocks a new dependent entry only.
         */
        PositionBlock: {
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            rule: "existing_position" | "unresolved_position";
            /**
             * State
             * @constant
             */
            state: "violation";
            /**
             * Actual
             * @constant
             */
            actual: true;
            /**
             * Threshold
             * @constant
             */
            threshold: false;
        };
        /** Preview */
        Preview: {
            /**
             * Status
             * @enum {string}
             */
            status: "compliant" | "violation" | "incomplete";
            /** Preview Id */
            preview_id: string | null;
            /** Expires At */
            expires_at: string | null;
            /**
             * Replay At
             * Format: date-time
             */
            replay_at: string;
            quote: components["schemas"]["Quote"] | null;
            /** Rule Version */
            rule_version: number | null;
            /** Checks */
            checks: (components["schemas"]["AmountCheck"] | components["schemas"]["CountCheck"] | components["schemas"]["ExitCheck"] | components["schemas"]["PositionBlock"])[];
            /** Evidence */
            evidence: string[];
        };
        /** PreviewCommand */
        PreviewCommand: components["schemas"]["Entry"] | components["schemas"]["Exit"];
        /** PriceReply */
        PriceReply: {
            /** Expected Revision */
            expected_revision: number;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            field: "entry" | "stop";
            /** Value */
            value: string;
        };
        /** QuantityReply */
        QuantityReply: {
            /** Expected Revision */
            expected_revision: number;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            field: "quantity";
            /** Value */
            value: number;
        };
        /** Queued */
        Queued: {
            /** Id */
            id: number;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            event: "queued";
            data: components["schemas"]["QueuedData"];
        };
        /** QueuedData */
        QueuedData: {
            /** Investigation Id */
            investigation_id: string;
        };
        /** Quote */
        Quote: {
            /** Id */
            id: string;
            /** Price */
            price: string;
            /** Source */
            source: string;
            /**
             * At
             * Format: date-time
             */
            at: string;
        };
        /** Receipt */
        Receipt: {
            /** Order Id */
            order_id: string;
            /** Trade Id */
            trade_id: string;
            /** Fill Id */
            fill_id: string;
            /**
             * Status
             * @constant
             */
            status: "filled";
            /**
             * Simulated
             * @constant
             */
            simulated: true;
            /** Quantity */
            quantity: number;
            /** Price */
            price: string;
            /** Cash After */
            cash_after: string;
            /** Account Revision */
            account_revision: number;
        };
        /** ReferenceReply */
        ReferenceReply: {
            /** Expected Revision */
            expected_revision: number;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            field: "instrument" | "instrument_id" | "symbol" | "trade_id";
            /** Value */
            value: string;
        };
        /**
         * Report
         * @description New producers always account for each selected workflow.
         */
        Report: {
            /** Investigation Id */
            investigation_id: string;
            /** Revision */
            revision: number;
            /** Thread Id */
            thread_id: string;
            /** Trace Id */
            trace_id: string;
            /**
             * Mode
             * @enum {string}
             */
            mode: "offline_replay" | "connected_evaluation";
            /**
             * As Of
             * Format: date-time
             */
            as_of: string;
            /** Workflows */
            workflows: ("F01" | "F02" | "F03" | "F04" | "F05")[];
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            status: "completed" | "partial";
            /** Findings */
            findings: (components["schemas"]["MonetaryFinding"] | components["schemas"]["Observation"])[];
            /** Sources */
            sources: components["schemas"]["Source"][];
            /** Limitations */
            limitations: string[];
            workflow_results: components["schemas"]["WorkflowResults"];
        };
        /** RiskAmount */
        RiskAmount: {
            /**
             * State
             * @enum {string}
             */
            state: "pass" | "violation" | "unknown";
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            rule: "cash_required" | "exposure_pct" | "fill_price" | "planned_risk" | "projected_daily_loss" | "stop_below_entry";
            /** Actual */
            actual: string | null;
            /** Threshold */
            threshold: string | null;
            /** Evidence */
            evidence: string[];
        };
        /** RiskCount */
        RiskCount: {
            /**
             * State
             * @enum {string}
             */
            state: "pass" | "violation" | "unknown";
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            rule: "daily_entries" | "quantity";
            /** Actual */
            actual: number | null;
            /** Threshold */
            threshold: number | null;
            /** Evidence */
            evidence: string[];
        };
        /** RiskPosition */
        RiskPosition: {
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            rule: "existing_position" | "unresolved_position";
            /**
             * State
             * @constant
             */
            state: "violation";
            /**
             * Actual
             * @constant
             */
            actual: true;
            /**
             * Threshold
             * @constant
             */
            threshold: false;
            /** Evidence */
            evidence: string[];
        };
        /** RiskRule */
        RiskRule: {
            /**
             * State
             * @enum {string}
             */
            state: "pass" | "violation" | "unknown";
            /** Rule Version */
            rule_version: number;
            /** Evidence */
            evidence: string[];
            /** Reason */
            reason?: string;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            rule: "planned_risk";
            /** Observed */
            observed: string | null;
            /** Threshold */
            threshold: string;
            /** Limit Excess */
            limit_excess: string | components["schemas"]["Unavailable"];
        };
        /** RuleCommand */
        RuleCommand: {
            /** Expected Version */
            expected_version: number;
            /**
             * Effective At
             * Format: date-time
             */
            effective_at: string;
            config: components["schemas"]["RuleConfig"];
        };
        /** RuleConfig */
        RuleConfig: {
            /** Max Risk */
            max_risk: string;
            /** Max Projected Daily Loss */
            max_projected_daily_loss: string;
            /** Max Entries */
            max_entries: number;
            /** Max Exposure Pct */
            max_exposure_pct: string;
            /** Earliest Entry Ist */
            earliest_entry_ist: string;
            /** Require Above Sma20 */
            require_above_sma20: boolean;
        };
        /** RuleVersion */
        RuleVersion: {
            /** Rule Id */
            rule_id: string;
            /** Version */
            version: number;
            /**
             * Effective At
             * Format: date-time
             */
            effective_at: string;
            config: components["schemas"]["RuleConfig"];
        };
        /** SegmentReply */
        SegmentReply: {
            /** Expected Revision */
            expected_revision: number;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            field: "segment";
            /**
             * Value
             * @enum {string}
             */
            value: "intraday" | "delivery";
        };
        /**
         * Series
         * @description The one source of every bar in a response. No value means live.
         */
        Series: {
            /** Provider */
            provider: string;
            /**
             * Mode
             * @constant
             */
            mode: "offline_replay";
            /**
             * Provenance
             * @enum {string}
             */
            provenance: "synthetic" | "permitted";
            /** Adjustment Basis */
            adjustment_basis: string;
        };
        /** Source */
        Source: {
            /** Id */
            id: string;
            /** Ref */
            ref: string;
            /**
             * At
             * Format: date-time
             */
            at: string;
            /**
             * Available At
             * Format: date-time
             */
            available_at?: string;
            /**
             * Purpose
             * @enum {string}
             */
            purpose?: "decision" | "outcome";
            /** Details */
            details?: components["schemas"]["Fill"] | components["schemas"]["Plan"] | components["schemas"]["Bar"];
        };
        /** Started */
        Started: {
            /** Id */
            id: number;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            event: "workflow_started";
            data: components["schemas"]["StartedData"];
        };
        /** StartedData */
        StartedData: {
            /**
             * Workflow
             * @enum {string}
             */
            workflow: "F01" | "F02" | "F03" | "F04" | "F05";
        };
        /**
         * Strategy
         * @description One outcome for every eligible trade, in assessments or in unassessed, never both.
         *
         *     Coverage is assessed / eligible, where assessed means pass or violation and eligible means
         *     every trade in both lists. Compliance is passes / assessed. A zero denominator is unavailable.
         *     from_date and to_date give the applied entry-session range, when F02 had one. Trades outside
         *     it are not eligible and are not listed.
         */
        Strategy: {
            /**
             * From Date
             * Format: date
             */
            from_date?: string;
            /**
             * To Date
             * Format: date
             */
            to_date?: string;
            /**
             * Failed Work
             * @default []
             */
            failed_work?: string[];
            /** Assessments */
            assessments: components["schemas"]["TradeAssessment"][];
            /**
             * Unassessed
             * @default []
             */
            unassessed?: components["schemas"]["Unassessed"][];
            /** Compliance */
            compliance: components["schemas"]["Fraction"] | components["schemas"]["Unavailable"];
            /** Coverage */
            coverage: components["schemas"]["Fraction"] | components["schemas"]["Unavailable"];
        };
        /** StrategyInput */
        StrategyInput: {
            /**
             * From Date
             * Format: date
             */
            from_date?: string;
            /**
             * To Date
             * Format: date
             */
            to_date?: string;
            /** Rule Id */
            rule_id?: string;
        };
        /** Terminal */
        Terminal: {
            /** Id */
            id: number;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            event: "terminal";
            data: components["schemas"]["TerminalData"];
        };
        /** TerminalData */
        TerminalData: {
            /** Investigation Id */
            investigation_id: string;
            /**
             * Status
             * @enum {string}
             */
            status: "completed" | "partial" | "failed" | "cancelled";
        };
        /** TimeRule */
        TimeRule: {
            /**
             * State
             * @enum {string}
             */
            state: "pass" | "violation" | "unknown";
            /** Rule Version */
            rule_version: number;
            /** Evidence */
            evidence: string[];
            /** Reason */
            reason?: string;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            rule: "earliest_entry_ist";
            /** Observed */
            observed: string | null;
            /** Threshold */
            threshold: string;
        };
        /** Token */
        Token: {
            /** Access Token */
            access_token: string;
            /**
             * Token Type
             * @constant
             */
            token_type: "Bearer";
            /** Expires In */
            expires_in: number;
        };
        /** Tool */
        Tool: {
            /** Id */
            id: number;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            event: "tool_completed";
            data: components["schemas"]["ToolData"];
        };
        /** ToolData */
        ToolData: {
            /**
             * Tool
             * @enum {string}
             */
            tool: "read_trades" | "read_plans" | "read_risk_snapshot" | "resolve_instrument" | "read_bars" | "read_actions" | "reconstruct" | "evaluate_strategy" | "compare_groups" | "verify_claims" | "evaluate_risk";
            /**
             * Outcome
             * @enum {string}
             */
            outcome: "ok" | "tool_denied" | "invalid_argument" | "scope_mismatch" | "source_unavailable" | "stale_data" | "conflicting_evidence" | "invalid_output" | "budget_exhausted" | "timeout" | "cancelled";
            /** Elapsed Ms */
            elapsed_ms: number;
        };
        /** Trade */
        Trade: {
            /** Trade Id */
            trade_id: string;
            /** Instrument Id */
            instrument_id: string;
            /** Symbol */
            symbol: string;
            /**
             * Segment
             * @enum {string}
             */
            segment: "intraday" | "delivery";
            /**
             * State
             * @enum {string}
             */
            state: "open" | "unresolved" | "closed";
            /**
             * Opened At
             * Format: date-time
             */
            opened_at: string;
            /** Closed At */
            closed_at: string | null;
            /** Gross Pnl */
            gross_pnl: string | null;
            /** Fills */
            fills: components["schemas"]["Fill"][];
        };
        /** TradeAssessment */
        TradeAssessment: {
            /** Trade Id */
            trade_id: string;
            /**
             * Decision At
             * Format: date-time
             */
            decision_at: string;
            /**
             * State
             * @enum {string}
             */
            state: "pass" | "violation" | "unknown";
            /** Rules */
            rules: (components["schemas"]["RiskRule"] | components["schemas"]["TimeRule"] | components["schemas"]["MovingAverageRule"])[];
        };
        /** TradePage */
        TradePage: {
            /** Items */
            items: components["schemas"]["Trade"][];
            /** Next Cursor */
            next_cursor: string | null;
        };
        /**
         * Unassessed
         * @description An eligible trade without an assessment.
         *
         *     no_applicable_rule: the lookup succeeded and no rule was active at entry.
         *     lookup_failed: the trade, its rules or its plan could not be read, so the section is incomplete.
         */
        Unassessed: {
            /** Trade Id */
            trade_id: string;
            /**
             * Outcome
             * @enum {string}
             */
            outcome: "no_applicable_rule" | "lookup_failed";
            /** Reason */
            reason: string;
        };
        /** Unavailable */
        Unavailable: {
            /**
             * State
             * @constant
             */
            state: "unavailable";
            /** Reason */
            reason: string;
        };
        /** WorkflowReply */
        WorkflowReply: {
            /** Expected Revision */
            expected_revision: number;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            field: "workflow";
            /**
             * Value
             * @enum {string}
             */
            value: "F01" | "F02" | "F03" | "F04" | "F05";
        };
        /** WorkflowResults */
        WorkflowResults: {
            /** F01 */
            F01?: components["schemas"]["Autopsy"] | components["schemas"]["OpenTrade"] | components["schemas"]["FailedSection"];
            /** F02 */
            F02?: components["schemas"]["Strategy"] | components["schemas"]["FailedSection"];
            /** F03 */
            F03?: components["schemas"]["Behaviour"] | components["schemas"]["FailedSection"];
            /** F04 */
            F04?: components["schemas"]["Claims"] | components["schemas"]["FailedSection"];
            /** F05 */
            F05?: components["schemas"]["Guard"] | components["schemas"]["FailedSection"];
        };
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type $defs = Record<string, never>;
export interface operations {
    getHealth: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Success. */
            200: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Health"];
                };
            };
            /** @description Unexpected failure. Reconcile uncertain writes before retrying. */
            500: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description A required dependency is unavailable. Reconcile uncertain writes before retrying. */
            503: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
        };
    };
    createToken: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Login"];
            };
        };
        responses: {
            /** @description Success. */
            200: {
                headers: {
                    "X-Request-ID": string;
                    "Cache-Control": "no-store";
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Token"];
                };
            };
            /** @description Unknown user or bad password, indistinguishable. */
            401: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Body larger than 64 KiB. */
            413: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Invalid input. Only code VALIDATION_ERROR may include the optional fields array. */
            422: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description RATE_LIMITED. Retry-After gives the wait in seconds. */
            429: {
                headers: {
                    "X-Request-ID": string;
                    "Retry-After": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Unexpected failure. Reconcile uncertain writes before retrying. */
            500: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description A required dependency is unavailable. Reconcile uncertain writes before retrying. */
            503: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
        };
    };
    getPortfolio: {
        parameters: {
            query?: {
                /** @description Defaults to the current replay instant. A future instant is a 422. */
                as_of?: string;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Success. */
            200: {
                headers: {
                    "X-Request-ID": string;
                    "Cache-Control": "no-store";
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Portfolio"];
                };
            };
            /** @description Missing, invalid or ambiguous credential. */
            401: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description The credential lacks a required scope. */
            403: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Invalid input. Only code VALIDATION_ERROR may include the optional fields array. */
            422: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Unexpected failure. Reconcile uncertain writes before retrying. */
            500: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description A required dependency is unavailable. Reconcile uncertain writes before retrying. */
            503: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
        };
    };
    listTrades: {
        parameters: {
            query?: {
                /** @description Inclusive, by entry session in Asia/Kolkata. */
                from_date?: string;
                /** @description Inclusive, by entry session in Asia/Kolkata. */
                to_date?: string;
                symbol?: string;
                segment?: "intraday" | "delivery";
                /** @description Opaque next_cursor from the previous page, bound to the same filters. */
                cursor?: string;
                limit?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Success. */
            200: {
                headers: {
                    "X-Request-ID": string;
                    "Cache-Control": "no-store";
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TradePage"];
                };
            };
            /** @description Missing, invalid or ambiguous credential. */
            401: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description The credential lacks a required scope. */
            403: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description CURSOR_STALE. The account changed. Start again from the first page. */
            409: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Invalid input. Only code VALIDATION_ERROR may include the optional fields array. */
            422: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Unexpected failure. Reconcile uncertain writes before retrying. */
            500: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description A required dependency is unavailable. Reconcile uncertain writes before retrying. */
            503: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
        };
    };
    createRuleVersion: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["RuleCommand"];
            };
        };
        responses: {
            /** @description Success. */
            201: {
                headers: {
                    "X-Request-ID": string;
                    "Cache-Control": "no-store";
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RuleVersion"];
                };
            };
            /** @description Missing, invalid or ambiguous credential. */
            401: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description The credential lacks a required scope. */
            403: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description expected_version is stale. */
            409: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Body larger than 64 KiB. */
            413: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Invalid input. Only code VALIDATION_ERROR may include the optional fields array. */
            422: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Unexpected failure. Reconcile uncertain writes before retrying. */
            500: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description A required dependency is unavailable. Reconcile uncertain writes before retrying. */
            503: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
        };
    };
    createPaperPreview: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["PreviewCommand"];
            };
        };
        responses: {
            /** @description Success. */
            200: {
                headers: {
                    "X-Request-ID": string;
                    "Cache-Control": "no-store";
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Preview"];
                };
            };
            /** @description Missing, invalid or ambiguous credential. */
            401: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description The credential lacks a required scope. */
            403: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Missing or foreign trade_id, or unknown instrument_id. */
            404: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Body larger than 64 KiB. */
            413: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Invalid input. Only code VALIDATION_ERROR may include the optional fields array. */
            422: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Unexpected failure. Reconcile uncertain writes before retrying. */
            500: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description A required dependency is unavailable. Reconcile uncertain writes before retrying. */
            503: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
        };
    };
    createPaperOrder: {
        parameters: {
            query?: never;
            header: {
                /** @description One opaque key per user intent. Reuse it after an uncertain response. A missing or invalid key is a 422. */
                "Idempotency-Key": string;
            };
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Confirm"];
            };
        };
        responses: {
            /** @description Success. */
            201: {
                headers: {
                    "X-Request-ID": string;
                    "Cache-Control": "no-store";
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Receipt"];
                };
            };
            /** @description Missing, invalid or ambiguous credential. */
            401: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description The credential lacks a required scope. */
            403: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Missing or foreign object, or a malformed id. The cases are indistinguishable. */
            404: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description IDEMPOTENCY_CONFLICT, PREVIEW_CONSUMED or PREVIEW_STALE. */
            409: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Body larger than 64 KiB. */
            413: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Invalid input. Only code VALIDATION_ERROR may include the optional fields array. */
            422: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Unexpected failure. Reconcile uncertain writes before retrying. */
            500: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description A required dependency is unavailable. Reconcile uncertain writes before retrying. */
            503: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
        };
    };
    advancePaperClock: {
        parameters: {
            query?: never;
            header: {
                /** @description One opaque key per user intent. Reuse it after an uncertain response. A missing or invalid key is a 422. */
                "Idempotency-Key": string;
            };
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Advance"];
            };
        };
        responses: {
            /** @description Success. */
            200: {
                headers: {
                    "X-Request-ID": string;
                    "Cache-Control": "no-store";
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Advanced"];
                };
            };
            /** @description Missing, invalid or ambiguous credential. */
            401: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description The credential lacks a required scope. */
            403: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description IDEMPOTENCY_CONFLICT or a stale expected_revision. */
            409: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Body larger than 64 KiB. */
            413: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Invalid input, including an instant at or before the current replay time. */
            422: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Unexpected failure. Reconcile uncertain writes before retrying. */
            500: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description A required dependency is unavailable. Reconcile uncertain writes before retrying. */
            503: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
        };
    };
    createInvestigation: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["InvestigationCommand"];
            };
        };
        responses: {
            /** @description Success. */
            202: {
                headers: {
                    "X-Request-ID": string;
                    "Cache-Control": "no-store";
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Accepted"];
                };
            };
            /** @description Missing, invalid or ambiguous credential. */
            401: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description The credential lacks a required scope. */
            403: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Missing or foreign object, or a malformed id. The cases are indistinguishable. */
            404: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Body larger than 64 KiB. */
            413: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Invalid input. Only code VALIDATION_ERROR may include the optional fields array. */
            422: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description RATE_LIMITED. Retry-After gives the wait in seconds. */
            429: {
                headers: {
                    "X-Request-ID": string;
                    "Retry-After": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Unexpected failure. Reconcile uncertain writes before retrying. */
            500: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description A required dependency is unavailable. Reconcile uncertain writes before retrying. */
            503: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
        };
    };
    getInvestigation: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Success. */
            200: {
                headers: {
                    "X-Request-ID": string;
                    "Cache-Control": "no-store";
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Investigation"];
                };
            };
            /** @description Missing, invalid or ambiguous credential. */
            401: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description The credential lacks a required scope. */
            403: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Missing or foreign object, or a malformed id. The cases are indistinguishable. */
            404: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Unexpected failure. Reconcile uncertain writes before retrying. */
            500: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description A required dependency is unavailable. Reconcile uncertain writes before retrying. */
            503: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
        };
    };
    streamInvestigationEvents: {
        parameters: {
            query?: never;
            header?: {
                /** @description Last sequence received, 1 to 16 digits. Only later events are replayed. A malformed value is a 422. */
                "Last-Event-ID"?: string;
            };
            path: {
                id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Success. */
            200: {
                headers: {
                    "X-Request-ID": string;
                    "Cache-Control": "no-store";
                    [name: string]: unknown;
                };
                content: {
                    /**
                     * @example id: 1
                     *     event: queued
                     *     data: {"investigation_id":"inv_001"}
                     *
                     *     id: 2
                     *     event: workflow_started
                     *     data: {"workflow":"F01"}
                     *
                     *     id: 3
                     *     event: tool_completed
                     *     data: {"tool":"reconstruct","outcome":"ok","elapsed_ms":24}
                     *
                     *     id: 4
                     *     event: finding
                     *     data: {"kind":"gross_pnl","evidence":["E1","E2"]}
                     *
                     *     id: 5
                     *     event: workflow_started
                     *     data: {"workflow":"F02"}
                     *
                     *     id: 6
                     *     event: terminal
                     *     data: {"status":"completed","investigation_id":"inv_001"}
                     */
                    "text/event-stream": string;
                };
            };
            /** @description Missing, invalid or ambiguous credential. */
            401: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description The credential lacks a required scope. */
            403: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Missing or foreign object, or a malformed id. The cases are indistinguishable. */
            404: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description EVENT_WINDOW_EXPIRED, sent before streaming starts. Fetch the current report. */
            409: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Malformed Last-Event-ID. */
            422: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description RATE_LIMITED. Too many concurrent streams. Retry-After gives the wait in seconds. */
            429: {
                headers: {
                    "X-Request-ID": string;
                    "Retry-After": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Unexpected failure. Reconcile uncertain writes before retrying. */
            500: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description A required dependency is unavailable. Reconcile uncertain writes before retrying. */
            503: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
        };
    };
    clarifyInvestigation: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ClarifyCommand"];
            };
        };
        responses: {
            /** @description Success. */
            202: {
                headers: {
                    "X-Request-ID": string;
                    "Cache-Control": "no-store";
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Accepted"];
                };
            };
            /** @description Missing, invalid or ambiguous credential. */
            401: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description The credential lacks a required scope. */
            403: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Missing or foreign object, or a malformed id. The cases are indistinguishable. */
            404: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description expected_revision is obsolete. */
            409: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Body larger than 64 KiB. */
            413: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Invalid input. Only code VALIDATION_ERROR may include the optional fields array. */
            422: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Unexpected failure. Reconcile uncertain writes before retrying. */
            500: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description A required dependency is unavailable. Reconcile uncertain writes before retrying. */
            503: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
        };
    };
    cancelInvestigation: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Success. */
            200: {
                headers: {
                    "X-Request-ID": string;
                    "Cache-Control": "no-store";
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CancelResult"];
                };
            };
            /** @description Missing, invalid or ambiguous credential. */
            401: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description The credential lacks a required scope. */
            403: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Missing or foreign object, or a malformed id. The cases are indistinguishable. */
            404: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description The body is not empty. */
            422: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Unexpected failure. Reconcile uncertain writes before retrying. */
            500: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description A required dependency is unavailable. Reconcile uncertain writes before retrying. */
            503: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
        };
    };
    listInstruments: {
        parameters: {
            query?: {
                /** @description Start of the symbol, matched literally and case-sensitively. An empty value is a 422. Omit the parameter for no filter. */
                symbol_prefix?: string;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Success. */
            200: {
                headers: {
                    "X-Request-ID": string;
                    "Cache-Control": "no-store";
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["InstrumentList"];
                };
            };
            /** @description Missing, invalid or ambiguous credential. */
            401: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description The credential lacks a required scope. */
            403: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Invalid input. Only code VALIDATION_ERROR may include the optional fields array. */
            422: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Unexpected failure. Reconcile uncertain writes before retrying. */
            500: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description A required dependency is unavailable. Reconcile uncertain writes before retrying. */
            503: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
        };
    };
    listCandles: {
        parameters: {
            query: {
                /** @description At most 2 dates for 1m and 366 for 1d. A longer range is a 422. */
                interval: "1m" | "1d";
                /** @description Inclusive, by the Asia/Kolkata date on which a bar closes. */
                from_date: string;
                /** @description Inclusive, by the Asia/Kolkata date on which a bar closes. Not before from_date. */
                to_date: string;
                instrument_id: string;
                /** @description Defaults to the current replay instant. A future instant is a 422. */
                as_of?: string;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Success. */
            200: {
                headers: {
                    "X-Request-ID": string;
                    "Cache-Control": "no-store";
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Candles"];
                };
            };
            /** @description Missing, invalid or ambiguous credential. */
            401: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description The credential lacks a required scope. */
            403: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Unknown instrument, or one without market data visible to this account. The cases are indistinguishable. */
            404: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Invalid input. Only code VALIDATION_ERROR may include the optional fields array. */
            422: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description Unexpected failure. Reconcile uncertain writes before retrying. */
            500: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            /** @description A required dependency is unavailable. Reconcile uncertain writes before retrying. */
            503: {
                headers: {
                    "X-Request-ID": string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
        };
    };
}
