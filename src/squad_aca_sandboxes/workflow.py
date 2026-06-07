from __future__ import annotations

import uuid

from .models import Intake, WorkflowState
from .sandbox_client import SandboxWorkspace, build_workspace, command_plan


def default_intake() -> Intake:
    return Intake(
        case_id="northwind-demo-042",
        product="Northwind Field Copilot",
        region="public-demo-region",
        reported_issue="Field devices show intermittent sync failures after a simulated rollout.",
    )


def run_workflow(*, mode: str = "local", workspace_id: str | None = None, workspace: SandboxWorkspace | None = None) -> WorkflowState:
    """Run the small Squad/LangGraph-ish control-plane flow.

    This mirrors the Part 1/2 architecture:

    - graph state owns the intake, workspace id, command results, artifact, and review.
    - graph nodes choose command *ids* from the catalog; they never build shell text.
    - the sandbox workspace is the durable execution boundary for those commands.
    - the artifact becomes normal graph state again before the deterministic Squad review.
    """

    intake = default_intake()
    state = WorkflowState(
        intake=intake,
        workspace_id=workspace_id or f"ws-{uuid.uuid4().hex[:12]}",
        mode=mode,
    )

    # SandboxGates are evaluated before build_workspace so unsafe prompt-proof
    # configuration cannot accidentally resume or create a token-bearing sandbox.
    plan = command_plan()
    sandbox = workspace or build_workspace(mode, state.workspace_id)
    state.sandbox_log_id = sandbox.log_id

    for command_id in plan:
        # The control plane passes only a catalog key. The sandbox adapter resolves
        # that key to a fixed shell command and rejects anything not in COMMANDS.
        result = sandbox.exec_command(command_id)
        state.command_results.append(result)
        if result.exit_code != 0:
            raise RuntimeError(f"Sandbox command {command_id} failed: {result.stderr}")
        if command_id == "read_artifact":
            state.artifact = result.stdout

    state.snapshot_log_id = sandbox.capture_snapshot()
    sandbox.suspend()
    state.squad_review = review_artifact(state.artifact or "")
    return state


def review_artifact(artifact: str) -> str:
    if "Deterministic risk score: 11" not in artifact:
        return "REVIEW: needs human inspection; expected deterministic score was not found."
    if "Recommendation:" not in artifact:
        return "REVIEW: needs human inspection; recommendation missing."
    return "REVIEW: approved for demo. Artifact is fictional, deterministic, and contains no customer data."
