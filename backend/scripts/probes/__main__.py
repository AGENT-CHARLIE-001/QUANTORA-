"""Print eligibility as JSON. Takes no options and opens no connection."""

import json
import os
import sys

from pydantic import SecretStr

from .gate import PROVIDERS, Diagnostic, gate, telemetry_off


def main() -> None:
    if len(sys.argv) > 1:
        raise SystemExit("scripts.probes takes no options")
    records = []
    for provider in PROVIDERS:
        grant = gate(provider, os.environ)
        code = "ELIGIBLE_UNVERIFIED" if isinstance(grant, SecretStr) else grant
        records.append(
            Diagnostic(provider=provider, code=code).model_dump(
                include={"evidence", "provider", "code"}
            )
        )
    print(
        json.dumps(
            {
                "evidence": "synthetic_offline",
                "live_capability": "unverified",
                "providers": records,
                "telemetry": "off" if telemetry_off(os.environ) else "TELEMETRY_ENABLED",
            }
        )
    )


if __name__ == "__main__":
    main()
