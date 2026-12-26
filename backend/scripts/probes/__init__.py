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
The SDK server also captures every Python warning in the process while it handles a message, and
until the last probe ends if probes overlap. Unrelated warnings raised in that time can be lost.

An unapproved tool, or a change to the server's instructions, website or any other handshake
detail, is recorded as a count or a flag without its text and does not block an unchanged
approved tool. A different server name or version does.
"""
