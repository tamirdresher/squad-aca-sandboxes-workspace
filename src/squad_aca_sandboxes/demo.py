from __future__ import annotations

import json
import os
import sys

from .redaction import redact_for_publication, redact_text
from .workflow import run_workflow


def main() -> None:
    mode = os.getenv("SQUAD_SANDBOX_MODE", "local").strip().lower()
    try:
        state = run_workflow(mode=mode)
    except RuntimeError as exc:
        print("ERROR: " + redact_text(exc), file=sys.stderr)
        raise SystemExit(1) from exc
    output = {
        "mode": state.mode,
        "workspaceId": state.workspace_id,
        "sandbox": state.sandbox_log_id,
        "commands": [
            {"id": item.command_id, "exitCode": item.exit_code}
            for item in state.command_results
        ],
        "snapshot": state.snapshot_log_id,
        "review": state.squad_review,
        "artifact": state.artifact,
    }
    print(json.dumps(redact_for_publication(output), indent=2))


if __name__ == "__main__":
    main()
