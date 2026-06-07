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


def _build_inspect_toolchain_shell() -> str:
    return "set -u\n" + _python_heredoc(
        """
        import shutil
        import subprocess

        CHECKS = (
            ("copilot_version", ("copilot", "--version")),
            ("copilot_help", ("copilot", "--help")),
            ("gh_version", ("gh", "--version")),
            ("node_version", ("node", "--version")),
            ("npm_version", ("npm", "--version")),
            ("squad_help", ("squad", "--help")),
        )

        for label, argv in CHECKS:
            executable = argv[0]
            if shutil.which(executable) is None:
                print(label + ": unavailable")
                continue
            result = subprocess.run(
                argv,
                check=False,
                capture_output=True,
                text=True,
                timeout=20,
            )
            output = (result.stdout or result.stderr).strip().splitlines()
            first_line = output[0] if output else "<no output>"
            print(label + ": exit=" + str(result.returncode) + " " + first_line[:200])
        """
    )


def _build_copilot_squad_proof_shell() -> str:
    return "set -eu\n" + _python_heredoc(
        """
        import os
        import secrets
        import shutil
        import subprocess
        import sys
        import tempfile

        def enabled(name: str) -> bool:
            return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}

        if not enabled("SQUAD_REAL_AGENT_PROOF"):
            sys.exit("SQUAD_REAL_AGENT_PROOF must be true for copilot_squad_proof")
        if os.getenv("SQUAD_REAL_AGENT_PROOF_LEVEL", "versions").strip().lower() != "prompt":
            sys.exit("SQUAD_REAL_AGENT_PROOF_LEVEL must be prompt for copilot_squad_proof")
        if not enabled("SQUAD_COPILOT_EGRESS_ACK"):
            sys.exit("SQUAD_COPILOT_EGRESS_ACK must be true for copilot_squad_proof")
        if not enabled("SQUAD_COPILOT_CREDENTIALS_ACK"):
            sys.exit("SQUAD_COPILOT_CREDENTIALS_ACK must be true for copilot_squad_proof")

        sys.exit(
            "Prompt-level proof is not enabled yet: delete-after-run lifecycle controls "
            "and egress allowlist enforcement/verification are required first"
        )

        token = os.getenv("COPILOT_GITHUB_TOKEN", "")
        if not token:
            sys.exit("COPILOT_GITHUB_TOKEN is required for copilot_squad_proof")
        for executable in ("copilot", "squad"):
            if shutil.which(executable) is None:
                sys.exit(executable + " is required for copilot_squad_proof")

        disposable_root = tempfile.mkdtemp(prefix="squad-aca-proof-")
        try:
            child_env = {
                "PATH": os.getenv("PATH", ""),
                "LANG": os.getenv("LANG", "C.UTF-8"),
                "LC_ALL": os.getenv("LC_ALL", os.getenv("LANG", "C.UTF-8")),
                "COPILOT_GITHUB_TOKEN": token,
                "HOME": os.path.join(disposable_root, "home"),
                "XDG_CACHE_HOME": os.path.join(disposable_root, "xdg-cache"),
                "XDG_CONFIG_HOME": os.path.join(disposable_root, "xdg-config"),
                "XDG_DATA_HOME": os.path.join(disposable_root, "xdg-data"),
                "HISTFILE": "/dev/null",
                "SHELL_HISTORY": "/dev/null",
            }
            for path_name in ("HOME", "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME"):
                os.makedirs(child_env[path_name], exist_ok=True)

            nonce = secrets.token_hex(12)
            prompt = (
                "Return exactly this line and nothing else: "
                f"SQUAD_ACA_PROOF_NONCE={nonce}"
            )

            squad_status = subprocess.run(
                ("squad", "status"),
                check=False,
                capture_output=True,
                text=True,
                timeout=30,
                env=child_env,
            )
            print("squad_status_exit=" + str(squad_status.returncode))

            copilot_result = subprocess.run(
                (
                    "copilot",
                    "-p",
                    prompt,
                    "--silent",
                    "--no-color",
                    "--no-custom-instructions",
                    "--disable-builtin-mcps",
                    "--disallow-temp-dir",
                ),
                check=False,
                capture_output=True,
                text=True,
                timeout=180,
                env=child_env,
            )
            print("copilot_exit=" + str(copilot_result.returncode))
            print(copilot_result.stdout.strip())
            if copilot_result.stderr.strip():
                print(copilot_result.stderr.strip(), file=sys.stderr)
            if copilot_result.returncode != 0:
                sys.exit(copilot_result.returncode)
            if nonce not in copilot_result.stdout:
                sys.exit("Copilot proof response did not include the expected fresh nonce")
        finally:
            shutil.rmtree(disposable_root, ignore_errors=True)
        """
    )


# The command catalog is the boundary between the app control plane and ACA
# Sandboxes. LangGraph/Squad logic may select one of these command ids, but it
# must not synthesize shell. That keeps tool execution deterministic, auditable,
# and easy to map back into WorkflowState.command_results.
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
    "inspect_toolchain": SandboxCommand(
        command_id="inspect_toolchain",
        description="Inspect copilot, gh, node, npm, and squad versions/help without authentication.",
        shell=_build_inspect_toolchain_shell(),
    ),
    "copilot_squad_proof": SandboxCommand(
        command_id="copilot_squad_proof",
        description="Run the gated fixed Copilot/Squad prompt proof with a fresh nonce.",
        shell=_build_copilot_squad_proof_shell(),
    ),
}


def get_command(command_id: str) -> SandboxCommand:
    try:
        return COMMANDS[command_id]
    except KeyError as exc:
        allowed = ", ".join(sorted(COMMANDS))
        raise ValueError(f"Unsupported sandbox command '{command_id}'. Allowed: {allowed}") from exc
