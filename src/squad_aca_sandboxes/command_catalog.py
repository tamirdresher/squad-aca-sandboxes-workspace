from __future__ import annotations

import json
import shlex
import textwrap
from dataclasses import dataclass


WORKSPACE = "/workspace/squad-part3-northwind"
ARTIFACT_PATH = f"{WORKSPACE}/artifacts/review.md"


@dataclass(frozen=True)
class SandboxCommand:
    command_id: str
    description: str
    shell: str


def _python_heredoc(script: str) -> str:
    """Return a shell-safe Python heredoc with no model-controlled content."""

    return "python3 - <<'PY'\n" + textwrap.dedent(script).strip() + "\nPY\n"


def _build_prepare_workspace_shell(workspace: str = WORKSPACE) -> str:
    payload = {
        "caseId": "northwind-demo-042",
        "product": "Northwind Field Copilot",
        "region": "public-demo-region",
        "signals": [
            {"name": "failedSyncs", "value": 3, "severity": "medium"},
            {"name": "staleDeviceCount", "value": 7, "severity": "low"},
            {"name": "operatorEscalations", "value": 1, "severity": "medium"},
        ],
    }
    payload_json = json.dumps(payload, indent=2)
    return "set -eu\n" + _python_heredoc(
        f"""
        import json
        from pathlib import Path

        workspace = Path({workspace!r})
        workspace.mkdir(parents=True, exist_ok=True)
        (workspace / "artifacts").mkdir(parents=True, exist_ok=True)
        payload = json.loads({payload_json!r})
        (workspace / "signals.json").write_text(
            json.dumps(payload, indent=2) + chr(10),
            encoding="utf-8",
        )
        print("prepared " + str(workspace))
        """
    )


def _build_analyze_workspace_shell(workspace: str = WORKSPACE) -> str:
    return "set -eu\n" + _python_heredoc(
        f"""
        import json
        from pathlib import Path

        workspace = Path({workspace!r})
        data = json.loads((workspace / "signals.json").read_text(encoding="utf-8"))
        score = sum(item["value"] for item in data["signals"])
        medium = [item["name"] for item in data["signals"] if item["severity"] == "medium"]
        artifact = workspace / "artifacts" / "review.md"
        artifact_lines = [
            "# Squad Sandbox Review Artifact",
            "",
            "Case: " + data["caseId"],
            "Product: " + data["product"],
            "Region: " + data["region"],
            "Deterministic risk score: " + str(score),
            "Medium signals: " + ", ".join(medium),
            "",
            "Recommendation: schedule a controlled sync retry and inspect stale device inventory.",
        ]
        newline = chr(10)
        artifact.write_text(newline.join(artifact_lines) + newline, encoding="utf-8")
        print("wrote " + str(artifact))
        """
    )


def _build_read_artifact_shell(artifact_path: str = ARTIFACT_PATH) -> str:
    return f"set -eu\ncat {shlex.quote(artifact_path)}\n"


COMMANDS: dict[str, SandboxCommand] = {
    "prepare_workspace": SandboxCommand(
        command_id="prepare_workspace",
        description="Create the deterministic fictional workspace input files.",
        shell=_build_prepare_workspace_shell(),
    ),
    "analyze_workspace": SandboxCommand(
        command_id="analyze_workspace",
        description="Run a deterministic analysis script and write the review artifact.",
        shell=_build_analyze_workspace_shell(),
    ),
    "read_artifact": SandboxCommand(
        command_id="read_artifact",
        description="Read the generated review artifact.",
        shell=_build_read_artifact_shell(),
    ),
}


def get_command(command_id: str) -> SandboxCommand:
    try:
        return COMMANDS[command_id]
    except KeyError as exc:
        allowed = ", ".join(sorted(COMMANDS))
        raise ValueError(f"Unsupported sandbox command '{command_id}'. Allowed: {allowed}") from exc
