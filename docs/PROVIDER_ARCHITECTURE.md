# QUANTORA · Provider architecture

**29 December 2026 · Design, decision D-012 · No provider is active**

[Provider validation](PROVIDER_VALIDATION.md) · [Tool permissions](TOOL_PERMISSIONS.md) · [Security](SECURITY.md) · [Agent workflows](AGENT_WORKFLOWS.md) · [Register](../TASKS.md#w04-preparation--authorised-by-charlie--29-december-2026)

This document decides which providers QUANTORA uses and how they connect. Other documents link here. The repository has no provider adapter yet. P1-08 delivered offline capability probes only. All activation flags stay false.

## 1. Status words

| Word | Meaning |
|---|---|
| selected | Chosen for the role. No adapter exists in the repository |
| candidate | Considered for the role. Needs more evidence before selection |
| fallback (development only) | May stand in during development. No production assurance |
| optional | Unverified and not required |
| deferred | Out of the MVP. Must stay disabled |

No status means that a provider works in this repository. See [provider validation](PROVIDER_VALIDATION.md) for the evidence.

## 2. Model roles

| Role | Provider and exact model ID | Status |
|---|---|---|
| Primary | OpenRouter `nvidia/nemotron-3.5-super-vl:free` | selected |
| Secondary | NVIDIA NIM `nvidia/nemotron-3.5-lightning-30b-a3b` | candidate |
| Independent judge | Groq `openai/gpt-oss-120b` | candidate |
| Development fallback | Groq `qwen/qwen3.8-27b` | fallback (development only) |
| Complex reasoning | GPT-OSS 120B | candidate |
| None | Mistral | deferred |

- The backend selects the model. A user, prompt or model cannot. Reasoning is off for routine work.
- Never use `openrouter/free` automatic routing or a paid fallback.
- A model never judges its own output. If GPT-OSS 120B writes an answer, it cannot judge that answer.
- The judge runs in evaluation only, never inside an investigation.
- When inference is unavailable, return the deterministic result of F01, F02, F03 and F05 and state the limitation. F04 always needs one model attempt to extract claims, so without a model it fails with a reason.
- Set rate limits per provider. Two roles on one provider share its quota and its outage. Today that applies to the judge and the development fallback on Groq.

**Deferred:** embeddings, reranking, vector databases, pgvector and Mistral.

## 3. Market data roles

| Source | Role | Status |
|---|---|---|
| Upstox REST | Primary historical and quote source | selected |
| Upstox WebSocket V3 | Future primary live source | selected, for the future `personal_live` mode |
| NSE Bhavcopy MCP | Exchange evidence | selected |
| NSE Cash Market MCP | Exchange evidence | selected |
| Indian API REST | Supplementary research | selected, supplementary |
| FYERS | Backup | optional, unverified |
| Groww, Upstox MCP, Indian API MCP | None | deferred |

Never merge incompatible sources or switch source without a label. Upstox read access uses `UPSTOX_ANALYTICS_TOKEN`. The [probe gate](../backend/scripts/probes/gate.py) still expects `UPSTOX_ACCESS_TOKEN`. This mismatch is open.

## 4. Modes

| Mode | Inputs | External calls | Contract value today |
|---|---|---|---|
| `offline_replay` | Synthetic or approved replay datasets | None | Yes |
| `connected_evaluation` | Explicitly authorised synthetic evaluation inputs. No actual private trading data | Only explicitly enabled model providers and telemetry. No market source for now, see below | Yes |
| `personal_live` | The owner's private market data | Future, separately activated | **No. Design term only, disabled** |

`personal_live` needs its own reviewed contract change.

**Open question for Charlie: market sources in `connected_evaluation`.** Until Charlie decides, no external market source may be called in this mode. That covers Upstox REST, both NSE MCP servers and Indian API REST alike, because the mode is limited to synthetic inputs. Use synthetic fixtures for market data. This is a holding rule, not a permanent decision.

"Degraded" is a condition of a run, not a mode. Wave 04 covers offline replay and interface preparation only.

## 5. Model gateway

The gateway is the only path to a model. It owns selection, reservation, timeout and redaction.

1. **Explicit model.** Inject the configured model. If none is given, do not build the ARGUS parent and send no model request. Never accept a library default. The application still starts, and explicit F01, F02, F03 and F05 still work. F04 fails with a reason. Offline replay uses its scripted model client.
2. **Reserve first.** Before every attempt, take one of the 3 model attempts atomically in the PostgreSQL job row. Wait no longer than the remaining deadline. If the reservation fails, send nothing. If its result is unknown, count it as used and send nothing.
3. **Count everything.** A first try, retry, repair, fallback or summary each takes one attempt. A failed attempt is not given back.
4. **No hidden retries.** Set client and middleware retries to zero.
5. **Timeout.** Use the smaller of 25 seconds and the remaining deadline. Calls are async, so cancellation closes them.
6. **Clean errors.** Remove prompts, headers, credentials and provider text before raising an exception.
7. **No credentials in agent context.** The gateway holds them.

Restart and resume keep the used counts. The clarification rule in [API contracts §5](API_CONTRACTS.md#5-investigations-and-follow-ups) is unchanged. [Tool permissions §5](TOOL_PERMISSIONS.md#5-budgets-failures-and-audit) holds the shared limits.

**Market feed data never goes to a model.** Only permitted synthetic projections do, as set in [context engineering](CONTEXT_ENGINEERING.md).

## 6. Market adapters

Build REST first, for history and quotes. Adapters are read-only and return typed observations with source, times, basis and revision. The browser never contacts a provider.

### Rules for the future stream

| Area | Rule |
|---|---|
| Client | Use our own client. Never use the vendor SDK feed, because it switches off certificate checks |
| Transport | TLS with certificate and hostname verification is mandatory. There is no setting to disable it |
| Authorisation URL | Single use. Request a new one for each connection. Check its host against a fixed list before connecting. Never log, store or trace it |
| Reconnect | Bounded attempts with backoff and jitter. Then restore the approved subscriptions and wait for fresh data |
| REST fallback | Label it as REST with its own observation time. Never present it as streaming |
| Ordering | An older message never replaces a newer observation for the same instrument |
| Repeats | Expect the same observation more than once. A repeat is not a new trade and does not make a price newer |
| Buffers | Bounded. A slow consumer gets the latest price and a recorded drop count, or is disconnected. Never grow without limit |

### Storage, time and freshness

- **Redis** holds permitted cache entries and rate-limit counters, as in [HLD §6](HLD.md#6-data-lifecycle-and-reliability). For live prices it holds only the latest one per instrument. Expiry never proves freshness. Always check the source time.
- **PostgreSQL** owns all financial records and the evidence they need.
- **Clocks.** Measure the clock offset before comparing exchange and local timestamps. Use a monotonic clock for elapsed time, timeouts and backoff.
- **Feed health is not trade age.** Report them separately. A healthy feed can carry an old last trade, and a recent trade does not prove the feed is still connected.
- **Stale quotes.** A stale quote cannot fill a simulated order.
- **Unknown time.** If a live quote has no source time, or the clock offset is not measured, it cannot fill an order either. Report the reason as unknown time, never as stale, using the existing code in [tool permissions §5](TOOL_PERMISSIONS.md#5-budgets-failures-and-audit).
- **Replay exception.** `offline_replay` uses the replay clock, so it is exempt from the clock offset rule. An unmeasured PC clock offset never refuses a replay fill. A seeded quote without a source time is still unknown.
- **No numeric limits yet (GAP-M8).** No staleness limit is approved for any data. CB-02 proposes values, Charlie approves them (Q-5 in the [register](../TASKS.md)) and CA-02 applies them, all before P2-02 starts. They must cover a quote for a simulated fill, a displayed quote and feed silence, state whether each boundary is inclusive, and say how each applies under the replay clock. Judge historical bars by the expected last completed session, not by age. Cache lifetimes, the preview lifetime and the offline probe's own bar limit are not staleness limits.
- **Sessions.** Judge freshness and market state by the exchange session for that date, including holidays and special sessions.
- **Closing auction.** Configure NSE closing arrangements per date from official exchange notices. Never hard-code them. Exact times are to be confirmed before implementation.

## 7. Private-use boundary

Personal broker data is for the owner only. It must not reach other learner or reviewer accounts, reports to others, model prompts or telemetry. Removing names does not change this. [Security §6](SECURITY.md#6-data-handling-and-operations) lists how each kind of data is handled.

## 8. Ownership

| Piece | Task |
|---|---|
| Fixture source, Upstox REST and NSE MCP read ports, stale-input rejection | P2-02 |
| Stale-preview rejection in simulated orders | P2-04 |
| Model gateway, tool dispatcher, startup inventory check | P3-01 |
| Attempt and tool accounting across restart and resume | P3-01, P3-02 |
| Langfuse export and secret-leak tests | P5-01 |
| Judge client and calibration | P5-03, needs an added path at dispatch |
| Cache key namespace design | P2-00-ENV |
| Streaming client, Protobuf and WebSocket packages, stream clock check | Future streaming task, needs a reservation |
| `personal_live` contract change | CA-02, needs a reservation |
| Indian API REST, FYERS, probe gate credential name | Needs a reservation |

An owner here is a plan. Work starts only on a dispatch in the [register](../TASKS.md).
