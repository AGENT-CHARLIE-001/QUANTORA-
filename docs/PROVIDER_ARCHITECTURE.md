# QUANTORA · Provider architecture

**30 December 2026 · Design, decisions D-012 and D-018 · No provider is active**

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
| `connected_evaluation` | Explicitly authorised synthetic evaluation inputs. No actual private trading data | Only explicitly enabled model providers and telemetry. No market source, see D-015 below | Yes |
| `personal_live` | The owner's private market data | Future, separately activated | **No. Design term only, disabled** |

`personal_live` needs its own reviewed contract change.

**D-015, Charlie, 30 December 2026: no market source in `connected_evaluation`.** The mode is synthetic-data-only and no external market source may be called in it. That covers Upstox REST, both NSE MCP servers and Indian API REST alike, because the mode is limited to synthetic inputs. Use synthetic fixtures for market data.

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
- **Limits.** The [freshness policy](#freshness-policy) below holds every freshness limit. Cache lifetimes, the preview lifetime and the offline probe's own bar limit are not freshness limits.
- **Sessions.** Judge freshness and market state by the exchange session for that date, including holidays and special sessions.
- **Closing auction.** Configure NSE closing arrangements per date from official exchange notices. Never hard-code them. Exact times are to be confirmed before implementation.

### Freshness policy

**D-018, accepted by Charlie on 30 December 2026 for offline development only.** This section decides every freshness limit. Other documents link here. No code applies it yet: P2-02 builds one function with an injected clock, and P2-04 applies the order rules.

| Part | Status |
|---|---|
| [Stored data](#stored-data-in-force) and [what each state permits](#what-each-state-permits) | **In force** for offline development. The same rules cover the synthetic data of `connected_evaluation`, once that mode is separately authorised |
| [Live values](#live-values-design-only) | **Design values only.** No live mode exists or is authorised. Nothing may use them |

**States.** Check a quote in this order. The first match wins.

| Order | State | Meaning | Stored data |
|---|---|---|---|
| 1 | UNAVAILABLE | No value, no source time or a date that the calendar does not cover. Live also: no valid clock measurement | Yes |
| 2 | FUTURE_DATA | An observation or availability time after the clock in use | Yes |
| 3 | MARKET_CLOSED | Outside continuous trading | Yes |
| 4 | DISCONNECTED | The stream is down, or its first snapshot after a reconnect is missing | Never |
| 5 | STALE | Data is held, but nothing shows that it is the latest | Yes |
| 6 | FRESH | Within the limit | Yes |
| 7 | NO_RECENT_TRADE | The source is healthy and a current full quote confirms the same last trade. Without that confirmation the state is STALE. Not a fault | Never |

Return a state together with its reason. The names are internal. No route, response field or event carries them, and no contract revision is needed for Wave 04.

#### Stored data, in force

| Subject | Rule |
|---|---|
| Clock | Only the simulated clock counts. No PC clock, stream or publishing delay applies, and nothing ahead of the clock is tolerated |
| Which instant | An investigation, including F05 with an earlier as_of, judges age and session at its as_of, the decision time, with only the rows available by then. as_of is never later than the replay clock. Paper previews and confirmations always use the current replay clock. An automatic close happens only when that clock crosses a session close, and judges its quote at that close |
| Selection | For bars and quotes. Corporate actions follow the [observation contract](DATABASE_SCHEMA.md#identity-and-market-time), where every visible row is returned. First keep the rows whose observation time and `available_at` are both at or before the clock. Then judge the newest. Among revisions of one row, the latest visible `available_at` wins, then the greatest `source_revision` in code point order. Two revisions are not a conflict |
| Nothing visible | UNAVAILABLE. FUTURE_DATA is only for a row named directly, such as a cached one, that lies ahead of the clock |
| Quote age | FRESH up to and including **60 s** after its observation time. Older is STALE |
| Trading hours | They include the opening instant and exclude the closing instant, both from the stored session. At exactly the closing instant the market is closed |
| Calendar | Only sessions have a row. A date without a row between the first and the last row is closed. A date outside that range is UNAVAILABLE. Never assume Monday to Friday |
| Bar due time | A stored bar is due at its close: the end of the interval for a minute bar, the session close for a daily bar. A bar missing at exactly that instant is late |
| Bar series | FRESH at any hour if its last due bar is present, otherwise STALE. It can also be UNAVAILABLE or FUTURE_DATA, but never MARKET_CLOSED. Report the market phase beside it |
| Gaps | Never fill a gap, and never explain it as a time without trades |

Example, S08: a mark from 09:15 is 165 minutes old at the fixture clock of 12:00, so it is STALE. The simulator dataset has only six quotes. Once the clock is past the limit after one of them, a new order is refused until the next. That is intended.

**Bars from a provider.** Upstox stamps a candle with its start, while our contract uses the close. For a minute candle, close = start + interval. A daily candle closes at the closing time of that session in the calendar. Refuse a daily candle for a date without a session, and drop a candle whose close is after the clock. This binds the read port when it is built. It permits no call.

#### What each state permits

The states here are those of a quote. Responses carry no state today, so a screen shows the source time and the clock instead, as [API contracts §8](API_CONTRACTS.md#get-marketcandles) describes. The chart and information columns apply once a contract carries the state.

| State | Chart | TradeGuard (F05) | Paper preview and confirmation | Information |
|---|---|---|---|---|
| FRESH | Yes | Yes | Yes, checked again at confirmation | Yes |
| MARKET_CLOSED | Yes, with the session | Incomplete | No | Yes |
| STALE | Yes, with a warning and its time | Incomplete | No | Yes |
| FUTURE_DATA | No | Incomplete | No | No |
| UNAVAILABLE | Stored bars only | Incomplete | No | Say unavailable, never zero |
| DISCONNECTED, live only | Stored bars. Live price marked disconnected | Incomplete | No | Last known price, marked |
| NO_RECENT_TRADE, live only | Yes, with the trade time | Incomplete for the proposed share. Usable as the mark of another holding, with a limitation | No | Yes |

- **Historical investigation.** It depends on what was available at the decision time, not on present age. A year-old bar is valid evidence for a year-old trade.
- **An earlier as_of** gives an answer about that time only. It never permits an order now. With a quote from 10:00 and the replay clock at 12:00, an investigation as of 10:00 finds it FRESH, while a preview finds it STALE.
- **Incomplete** means that the rules which need the price are unknown. A violation that is already proven still wins.
- **Entry** without a FRESH price is incomplete, or a violation if another rule is already broken.
- **Exit** outside trading hours is a violation, because the session check fails. An exit during trading with an old or missing price is incomplete, and so is an exit on a date outside the calendar. Entry limits never block an exit.
- **Confirmation** first answers a committed receipt, a changed request under the same key and a consumed preview. Only then does it check freshness again, inside the transaction. Without a FRESH price it returns 409 PREVIEW_STALE and creates no order.
- **Automatic session close** is not a new order, so MARKET_CLOSED does not stop it. It uses the last quote of that session that was visible at the session close, if that quote is at most 60 s old at the close. Otherwise the position stays unresolved. A quote that became available only later never counts, however far one advance moves the clock (FRP-F14, tested in P2-04).
- **Portfolio** shows the latest mark visible at as_of with its `mark_at`, however old. The mark is null only when none is visible. Such a mark never permits an order, and a check that needs a mark within the limit stays unknown.

| State | Internal reason code in [tool permissions §5](TOOL_PERMISSIONS.md#5-budgets-failures-and-audit) |
|---|---|
| STALE | STALE_DATA |
| UNAVAILABLE, DISCONNECTED, FUTURE_DATA | SOURCE_UNAVAILABLE with a safe reason, such as "source time ahead of clock" |
| FRESH, MARKET_CLOSED, NO_RECENT_TRADE | OK, because the read succeeded. Return the state with the data. F05 must still judge the state |

#### Live values, design only

**Nothing here is in force.** These are engineering judgements for a future `personal_live` mode. Age, delay and silence limits include the value itself. Data still missing at exactly its due time is late.

| Item | Design value |
|---|---|
| Last trade, for FRESH | At most 15 s old |
| Full quote | Trade at most 15 s old and snapshot at most 15 s old, checked separately. An old trade in a current snapshot is NO_RECENT_TRADE. An old snapshot is STALE |
| Price answer without a time | Never FRESH |
| Message delay, receipt minus provider time | At most 5 s, otherwise STALE |
| Connection | Own ping every 10 s, answer within 10 s. DISCONNECTED after more than 20 s without any frame |
| Whole stream without market data in continuous trading | After more than 30 s, compare one full quote. The same trade time means that nothing traded. A newer trade or a failed request means STALE. Ping replies do not count as market data |
| Same trade and message time, different price | A conflict. Withhold the price until a newer message, with reason CONFLICTING_EVIDENCE |
| One-minute bar | Due 90 s after its close. If it is then missing, NO_RECENT_TRADE when a current full quote shows no trade after the newest bar, otherwise STALE. `available_at` is the later of its close and our receipt |
| Five-minute bar | Same as one minute, but the contract has no such interval yet |
| Daily bar | Due at 20:00 IST on its session date. Its `available_at` is never earlier than that, even if the provider sends it sooner |
| Time ahead of the clock | At most 2 s, treated as age 0 |
| Clock measurement | At most 30 minutes old, offset at most 2 s, uncertainty at most 1 s. Measure at the start and every 15 minutes, after sleep, and when wall and monotonic time differ by more than 1 s |
| Daily close | Label it "official close", not "last trade". It can differ from the last trade |
| Market-wide halt | MARKET_CLOSED, with the halt as its phase |
| Pre-open | Prices are indicative only and labelled so. No order |
| Closing auction and post-close | Show the price with its phase. No simulated entry or exit, because the simulator models continuous trading only |
| Shares in the periodic call auction | Not eligible for simulated orders. Never relax the trade limit for an illiquid share |
| Live calendar | Has a source and lists closed days. A missing date is UNAVAILABLE. If the Upstox calendar disagrees with it, no fill until the difference is reviewed |

**Before any live use**

1. Charlie authorises the mode, and its contract change is reviewed.
2. Measure these values over a full session including the close, and verify the exchange times again.
3. Detect one share that silently stops updating, by the confirming full quote (FRP-F8), and test a confirming quote older than its limit beside a streamed price (FRP-F15).
4. Preview refuses any quote ahead of its clock and has no field for a limitation. The clock tolerance and the NO_RECENT_TRADE mark need a contract change first (FRP-F12).
5. Decide how a confirmation works when the price changes every few seconds. Today a changed quote refuses it.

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
