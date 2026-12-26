"""Offline provider probes. They decide eligibility and check synthetic responses.

There is no live transport here. The REST probes accept only httpx.MockTransport and the
MCP probe accepts only an in-process server. `python -m scripts.probes` prints eligibility
and always reports live capability as unverified. A live runner needs separate approval.

Synthetic assumptions awaiting an authorised connected probe:
- Every URL, the model ID, the remote MCP tool name and its schema.
- The market payload. It is our normalised shape. Real provider payloads need an adapter.
- The model envelope, modelled on chat completions with only the fields read here.
- Bearer authentication, and that NSE MCP needs a credential at all.
- The variable names in gate.py, apart from QUANTORA_MODE and the two tracing flags
  already set in the backend image.
"""
