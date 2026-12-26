"""Offline provider probes. They decide eligibility and check synthetic responses.

There is no live transport here. The REST probes accept only httpx.MockTransport and the
MCP probe accepts only an in-process server. `python -m scripts.probes` prints eligibility
and always reports live capability as unverified. A live runner needs separate approval.

Every record is marked "synthetic_offline". SYNTHETIC_OK means our checks accepted a synthetic
response. ELIGIBLE_UNVERIFIED means the settings would allow asking for a connected probe.
Neither says anything about a provider.

Synthetic assumptions awaiting an authorised connected probe:
- Every URL, the model ID, the MCP server identity, tool name and pinned definition.
- The market payload. It is our normalised shape. Real provider payloads need an adapter.
- The session window, its holiday and the three-day age limit in shapes.py. These are not NSE
  facts or a staleness policy.
- The model envelope, modelled on chat completions with only the fields read here.
- Bearer authentication, and that NSE MCP needs a credential at all.
- The variable names in gate.py, apart from QUANTORA_MODE and the two tracing flags
  already set in the backend image.

Limits of the in-process MCP session: message size is checked only after the SDK has built the
objects, so it does not bound memory. A tool that changes without a list_changed notification
between discovery and the call cannot be seen. A real transport must bound raw bytes itself.

Only one MCP probe runs at a time in a process. Another one, from any task, thread or event loop
or from inside the first, gets PROBE_BUSY at once and never contacts its server. The REST and
model probes are not limited. They change no process state and start no SDK session.

While an MCP probe runs, text the SDK logs and Python warnings from the server are dropped. The
server is still local code in this process, so it must be trusted. These can reach stderr or a
log, and only a separate process would stop them:
- Anything it prints, or logs outside the SDK from a thread or on a logger of its own.
- Anything from a thread that outlives the probe, warnings and tracebacks included.
- A warning from an executor thread that already existed when the probe started. It looks like
  an application thread, so it is dropped only if the SDK is capturing warnings at the time.
A real remote server can do none of this. It can only send messages.

What unrelated code loses while an MCP probe runs:
- A warning raised while the SDK server handles a message. The SDK captures all of them.
- A warning from a thread that started during the probe, and the detail of its crash.
- A change to the warning settings or threading.excepthook, which is undone at the end.
Its log records are kept, and everything is heard again once the probe ends.

An unapproved tool, or a change to the server's instructions, website or any other handshake
detail, is recorded as a count or a flag without its text and does not block an unchanged
approved tool. A different server name or version does.
"""
