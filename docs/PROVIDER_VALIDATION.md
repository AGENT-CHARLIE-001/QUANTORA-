# QUANTORA · Provider validation

**29 December 2026 · Evidence record and activation requirements**

[Provider architecture](PROVIDER_ARCHITECTURE.md) · [Evaluation strategy](EVALUATION_STRATEGY.md) · [Security](SECURITY.md)

## 1. Two kinds of evidence

| Kind | Meaning | State |
|---|---|---|
| Reported standalone feasibility | A test outside this repository by the owner or a separate session | Recorded in §2 and §3 |
| Repository readiness | Adapter code, offline tests and independent review in this repository | **Not started for every external provider** |

Never merge the two. The P1-08 capability probes ran offline on synthetic data. They are not adapters. This file never holds prices, raw responses, signed URLs, credentials, quotas or account details.

## 2. Models · reported standalone feasibility

| Role and model ID | Reported standalone feasibility | Repository readiness |
|---|---|---|
| Primary, OpenRouter `nvidia/nemotron-3.5-super-vl:free` | Eight successful requests: initial routing, native tool calling, report generation, prompt injection, evidence grounding | Not started |
| Secondary, NVIDIA NIM `nvidia/nemotron-3.5-lightning-30b-a3b` | Connectivity and simple planning only | Not started |
| Independent judge, Groq `openai/gpt-oss-120b` | One negative and one positive case. Needs calibration | Not started |
| Development fallback, Groq `qwen/qwen3.8-27b` | Routing and native tool calling. Preview model | Not started |
| Complex reasoning, GPT-OSS 120B | Not independently validated for this role | Not started |
| Mistral, deferred | Authentication only. No free inference entitlement | Not started, stays disabled |

These small samples show that a request can work. They do not measure quality, reliability or safety.

## 3. Market data · reported standalone feasibility

**Upstox WebSocket V3.** Reported standalone feasibility: all seven checks passed in one short session on 29 December 2026. It was not a full trading day. Implementation in this repository is pending.

| Instrument | New observations | Repeats | Total received |
|---|---:|---:|---:|
| RELIANCE | 57 | 40 | 97 |
| TCS | 43 | 41 | 84 |
| INFY | 35 | 29 | 64 |
| **Total** | **135** | **110** | **245** |

Source: Session A live test record, 29 December 2026. These are observations received. They are not uniquely identified exchange executions. The PC clock was 20.6 s fast until 12:27 IST that day (I-1 in the [register](../TASKS.md)), so times compared with it need that correction.

**Other sources.** The G1 ruling states that standalone external provider feasibility has been established. No separate test record for Upstox REST, the NSE MCP servers or Indian API REST was supplied for this document, so no result is claimed here. FYERS is unverified.

**Not yet shown for any market source:** a full session, market open and close, the closing auction, a long outage, a slow consumer or a holiday.

## 4. Activation checklist

Every item needs evidence on an exact commit. Passing this list does not activate a provider. Charlie approves each activation separately.

**Every provider**

- [ ] Adapter and offline tests independently reviewed. Offline mode makes zero external calls.
- [ ] Terms checked for the intended use, storage and sharing.
- [ ] Credential name agreed, kept in the backend and absent from logs, errors and traces.
- [ ] Timeout, rate limit, outage, malformed response and cancellation tested.
- [ ] One permitted connected probe recorded separately from offline results. For market sources this item is **disabled** (D-015).

**Market sources are disabled.** No external market source may be called in `connected_evaluation`, by Charlie's decision [D-015](PROVIDER_ARCHITECTURE.md#4-modes). This covers Upstox REST, both NSE MCP servers and Indian API REST. The existing probe gate allows a probe only in that mode, so no market probe may run now. The market rows below list later requirements. They are not permission.

| Provider | Also required |
|---|---|
| OpenRouter | Exact model ID pinned. Test that automatic routing and paid fallback are impossible. Attempts counted. Full eligible connected evaluation set |
| NVIDIA NIM | Tool calling, report, injection and grounding cases before any move from candidate |
| Groq | [Judge calibration](EVALUATION_STRATEGY.md#7-independent-judge). Shared quota between judge and development fallback tested |
| Upstox REST | Credential name mismatch closed. Read-only endpoint allowlist. Source time, basis and stale-quote checks, against the [staleness limits](PROVIDER_ARCHITECTURE.md#storage-time-and-freshness) of D-018, approved for offline development only |
| Upstox WebSocket V3 | `personal_live` contract change. Every [stream rule](PROVIDER_ARCHITECTURE.md#rules-for-the-future-stream) tested. Clock offset recorded. A full session including the close |
| NSE Bhavcopy MCP and NSE Cash Market MCP | Server identity, tool names and schema fingerprint pinned. Changed schema refused |
| Indian API REST | Labelled supplementary. Never replaces exchange evidence |
| FYERS | A selection decision first |

## 5. Required offline fixtures

All fixtures are synthetic. Never record them from a real feed. None of the stream fixtures exists yet.

| Fixture | Must include |
|---|---|
| Protobuf stream messages | Valid, repeated, out of order, unknown field, truncated, wrong instrument, oversized |
| Stream connection | Bad certificate, wrong hostname, expired or reused authorisation URL, drop, reconnect, lost subscription, slow consumer |
| REST quotes and history | Valid, stale, future, missing field, wrong basis, 401, 429 with Retry-After, timeout |
| MCP | Added tool, changed schema, embedded instruction, oversized response |
| Clock and session | Fast and slow clock, unmeasured offset, missing source time, replay clock, holiday, special session, configured closing arrangement |
| Model | Valid, invalid schema, unknown tool, timeout, 429, empty answer, no model configured |
| Secret markers | One marker each in an input, an output and an exception |

## 6. Judge calibration

The judge is a candidate and is not calibrated. One positive and one negative case are not calibration. [Evaluation strategy §7](EVALUATION_STRATEGY.md#7-independent-judge) defines the method and the proposed thresholds. The thresholds need Charlie's approval. Until the judge is calibrated against approved thresholds, its scores are informational only and pass or fail nothing.
