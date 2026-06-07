from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from squad_aca_sandboxes.command_catalog import (
    COMMANDS,
    _build_analyze_workspace_shell,
    _build_prepare_workspace_shell,
    get_command,
)
from squad_aca_sandboxes.redaction import opaque_id, redact_for_publication, redact_text
from squad_aca_sandboxes.sandbox_client import (
    CREATED_SANDBOX_ID_UNAVAILABLE,
    CREATED_SNAPSHOT_ID_UNAVAILABLE,
    AzureSandboxConfig,
    AzureSandboxWorkspace,
    LocalSandboxWorkspace,
    command_plan,
)
from squad_aca_sandboxes.workflow import run_workflow


def _python_payloads(shell: str) -> list[str]:
    return re.findall(r"python3 - <<'PY'\n(.*?)\nPY", shell, flags=re.DOTALL)


def _fake_subscription_guid() -> str:
    """Build a GUID-shaped fake value without storing one contiguously in source."""
    return "-".join(["00000000", "0000", "0000", "0000", "000000000000"])


def _fake_resource_id(*tail_segments: str) -> str:
    """Build an Azure-resource-ID-shaped fake value without storing it contiguously."""
    segments = ["subscriptions", _fake_subscription_guid(), "resourceGroups", "rg", *tail_segments]
    return "/" + "/".join(segments)


def _redacted_resource_id() -> str:
    return "/" + "/".join(["subscriptions", "<redacted>"])


def _forbidden_token_gate_names() -> tuple[str, ...]:
    return (
        "GH" + "_TOKEN",
        "GITHUB" + "_TOKEN",
        "SQUAD_ACA" + "_GITHUB" + "_TOKEN",
    )


def _assert_no_forbidden_token_gate_references(test_case: unittest.TestCase, shell: str) -> None:
    for forbidden in _forbidden_token_gate_names():
        test_case.assertIsNone(
            re.search(rf"(?<![A-Z0-9_]){re.escape(forbidden)}(?![A-Z0-9_])", shell),
            msg=f"proof shell must not reference {forbidden}",
        )


class WorkflowTests(unittest.TestCase):
    def test_local_workflow_produces_artifact_and_review(self) -> None:
        state = run_workflow(mode="local", workspace_id="unit-test-workspace")

        self.assertEqual(state.mode, "local")
        self.assertIn("Deterministic risk score: 11", state.artifact or "")
        self.assertEqual("REVIEW: approved for demo. Artifact is fictional, deterministic, and contains no customer data.", state.squad_review)
        self.assertEqual(["prepare_workspace", "analyze_workspace", "read_artifact"], [r.command_id for r in state.command_results])

    def test_unknown_command_is_rejected(self) -> None:
        workspace = LocalSandboxWorkspace("unit-test-workspace")
        with self.assertRaises(ValueError):
            workspace.exec_command("rm_everything")

    def test_catalog_contains_only_allowlisted_deterministic_commands(self) -> None:
        self.assertEqual(
            [
                "prepare_workspace",
                "analyze_workspace",
                "read_artifact",
                "inspect_toolchain",
                "copilot_squad_proof",
            ],
            list(COMMANDS),
        )
        for command_id in COMMANDS:
            command = get_command(command_id)
            self.assertNotIn("{user", command.shell)
            self.assertNotIn("$(", command.shell)
            self.assertNotIn("rm -rf", command.shell)
            self.assertNotIn("curl ", command.shell)
            self.assertNotIn("wget ", command.shell)

    def test_embedded_python_payloads_compile(self) -> None:
        compiled_payloads = 0
        for command_id, command in COMMANDS.items():
            for payload in _python_payloads(command.shell):
                compile(payload, f"<sandbox-command:{command_id}>", "exec")
                compiled_payloads += 1

        self.assertEqual(4, compiled_payloads)

    def test_toolchain_inspection_command_has_no_auth_dependency(self) -> None:
        shell = get_command("inspect_toolchain").shell

        self.assertIn("copilot", shell)
        self.assertIn("squad", shell)
        _assert_no_forbidden_token_gate_references(self, shell)

    def test_copilot_squad_proof_command_uses_fixed_gates_and_prompt(self) -> None:
        shell = get_command("copilot_squad_proof").shell

        self.assertIn("SQUAD_REAL_AGENT_PROOF", shell)
        self.assertIn("SQUAD_COPILOT_EGRESS_ACK", shell)
        self.assertIn("SQUAD_COPILOT_CREDENTIALS_ACK", shell)
        self.assertIn("COPILOT_GITHUB_TOKEN", shell)
        self.assertIn("SQUAD_ACA_PROOF_NONCE=", shell)
        self.assertIn("Prompt-level proof is not enabled yet", shell)
        self.assertIn('"copilot"', shell)
        self.assertIn('"-p"', shell)
        self.assertIn("HOME", shell)
        self.assertIn("XDG_CACHE_HOME", shell)
        self.assertIn("XDG_CONFIG_HOME", shell)
        self.assertIn("XDG_DATA_HOME", shell)
        self.assertIn("HISTFILE", shell)
        self.assertIn("/dev/null", shell)
        self.assertIn("shutil.rmtree", shell)
        self.assertNotIn("os.environ.copy", shell)
        self.assertNotIn("input(", shell)
        _assert_no_forbidden_token_gate_references(self, shell)

    def test_embedded_python_payloads_run_in_local_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as workspace_dir:
            workspace = Path(workspace_dir)
            shells = [
                _build_prepare_workspace_shell(str(workspace)),
                _build_analyze_workspace_shell(str(workspace)),
            ]

            for shell in shells:
                payloads = _python_payloads(shell)
                self.assertEqual(1, len(payloads))
                result = subprocess.run(
                    [sys.executable, "-c", payloads[0]],
                    check=False,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual("", result.stderr)
                self.assertEqual(0, result.returncode)

            artifact = (workspace / "artifacts" / "review.md").read_text(encoding="utf-8")
            self.assertIn("Deterministic risk score: 11", artifact)
            self.assertIn("Medium signals: failedSyncs, operatorEscalations", artifact)


class AzureClientTests(unittest.TestCase):
    def test_command_plan_defaults_to_deterministic_workspace_commands(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(["prepare_workspace", "analyze_workspace", "read_artifact"], command_plan())

    def test_command_plan_versions_gate_adds_toolchain_inspection_only(self) -> None:
        env = {
            "SQUAD_REAL_AGENT_PROOF": "true",
            "SQUAD_REAL_AGENT_PROOF_LEVEL": "versions",
        }
        with patch.dict(os.environ, env, clear=True):
            self.assertEqual(
                ["prepare_workspace", "analyze_workspace", "read_artifact", "inspect_toolchain"],
                command_plan(),
            )

    def test_command_plan_required_gate_fails_when_proof_is_disabled(self) -> None:
        with patch.dict(os.environ, {"SQUAD_REAL_AGENT_PROOF_REQUIRED": "true"}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "SQUAD_REAL_AGENT_PROOF=true"):
                command_plan()

    def test_command_plan_prompt_gate_requires_all_acks_and_token(self) -> None:
        env = {
            "SQUAD_REAL_AGENT_PROOF": "true",
            "SQUAD_REAL_AGENT_PROOF_LEVEL": "prompt",
            "SQUAD_COPILOT_EGRESS_ACK": "true",
            "SQUAD_COPILOT_CREDENTIALS_ACK": "true",
        }
        with patch.dict(os.environ, env, clear=True):
            with self.assertRaisesRegex(RuntimeError, "COPILOT_GITHUB_TOKEN"):
                command_plan()

    def test_command_plan_prompt_gate_fails_closed_until_lifecycle_and_egress_are_enforced(self) -> None:
        env = {
            "SQUAD_REAL_AGENT_PROOF": "true",
            "SQUAD_REAL_AGENT_PROOF_LEVEL": "prompt",
            "SQUAD_COPILOT_EGRESS_ACK": "true",
            "SQUAD_COPILOT_CREDENTIALS_ACK": "true",
            "COPILOT_GITHUB_TOKEN": "github_pat_" + ("A" * 82),
            "ACA_SANDBOX_CREATE_IF_MISSING": "true",
            "ACA_SANDBOX_SUSPEND_AT_END": "false",
        }
        with patch.dict(os.environ, env, clear=True):
            with self.assertRaisesRegex(RuntimeError, "not enabled yet"):
                command_plan()

    def test_command_plan_prompt_gate_rejects_resume_restore_snapshot_and_suspend_paths(self) -> None:
        base_env = {
            "SQUAD_REAL_AGENT_PROOF": "true",
            "SQUAD_REAL_AGENT_PROOF_LEVEL": "prompt",
            "SQUAD_COPILOT_EGRESS_ACK": "true",
            "SQUAD_COPILOT_CREDENTIALS_ACK": "true",
            "COPILOT_GITHUB_TOKEN": "github_pat_" + ("A" * 82),
        }
        cases = (
            ({"ACA_SANDBOX_ID": "existing"}, "ACA_SANDBOX_ID"),
            ({"ACA_SANDBOX_SNAPSHOT_ID": "snapshot"}, "ACA_SANDBOX_SNAPSHOT_ID"),
            ({"ACA_SANDBOX_CREATE_SNAPSHOT": "true"}, "ACA_SANDBOX_CREATE_SNAPSHOT"),
            (
                {"ACA_SANDBOX_CREATE_IF_MISSING": "true", "ACA_SANDBOX_SUSPEND_AT_END": "true"},
                "suspend/stop",
            ),
        )

        for overrides, expected in cases:
            with self.subTest(expected=expected):
                env = {**base_env, **overrides}
                with patch.dict(os.environ, env, clear=True):
                    with self.assertRaisesRegex(RuntimeError, expected):
                        command_plan()

    def test_command_plan_prompt_gate_requires_fresh_sandbox_creation_and_rejects_legacy_tokens(self) -> None:
        base_env = {
            "SQUAD_REAL_AGENT_PROOF": "true",
            "SQUAD_REAL_AGENT_PROOF_LEVEL": "prompt",
            "SQUAD_COPILOT_EGRESS_ACK": "true",
            "SQUAD_COPILOT_CREDENTIALS_ACK": "true",
            "COPILOT_GITHUB_TOKEN": "github_pat_" + ("A" * 82),
            "ACA_SANDBOX_SUSPEND_AT_END": "false",
        }

        with patch.dict(os.environ, base_env, clear=True):
            with self.assertRaisesRegex(RuntimeError, "ACA_SANDBOX_CREATE_IF_MISSING=true"):
                command_plan()

        with patch.dict(os.environ, {**base_env, "GH" + "_TOKEN": "legacy"}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "COPILOT_GITHUB_TOKEN only"):
                command_plan()

    def test_run_workflow_checks_prompt_gate_before_building_sandbox(self) -> None:
        env = {
            "SQUAD_REAL_AGENT_PROOF": "true",
            "SQUAD_REAL_AGENT_PROOF_LEVEL": "prompt",
            "SQUAD_COPILOT_EGRESS_ACK": "true",
            "SQUAD_COPILOT_CREDENTIALS_ACK": "true",
            "COPILOT_GITHUB_TOKEN": "github_pat_" + ("A" * 82),
            "ACA_SANDBOX_ID": "must-not-resume",
        }
        with patch.dict(os.environ, env, clear=True):
            with patch("squad_aca_sandboxes.workflow.build_workspace") as build_workspace_mock:
                with self.assertRaisesRegex(RuntimeError, "ACA_SANDBOX_ID"):
                    run_workflow(mode="azure", workspace_id="blocked-prompt-proof")
        build_workspace_mock.assert_not_called()

    def test_config_from_env_requires_expected_values(self) -> None:
        env = {
            "AZURE_SUBSCRIPTION_ID": "sub",
            "AZURE_RESOURCE_GROUP": "rg",
            "AZURE_SANDBOX_GROUP": "sbg",
            "AZURE_REGION": "eastus2",
            "ACA_SANDBOX_ID": "sandbox-123",
            "ACA_SANDBOX_CREATE_IF_MISSING": "false",
        }
        with patch.dict(os.environ, env, clear=True):
            config = AzureSandboxConfig.from_env()
        self.assertEqual("sub", config.subscription_id)
        self.assertEqual("sandbox-123", config.sandbox_id)
        self.assertFalse(config.create_if_missing)
        self.assertTrue(config.suspend_at_end)

    def test_azure_existing_sandbox_exec_uses_sdk_and_allowlisted_shell(self) -> None:
        sdk_result = Mock(stdout="ok", stderr="", exit_code=0)
        sandbox = Mock(id=_fake_resource_id("providers", "Microsoft.App", "sandboxGroups", "sbg", "sandboxes", "sbx"))
        sandbox.exec.return_value = sdk_result
        group_client = Mock()
        group_client.get_sandbox_client.return_value = sandbox
        config = AzureSandboxConfig(
            subscription_id="sub",
            resource_group="rg",
            sandbox_group="sbg",
            region="eastus2",
            sandbox_id="sbx",
            create_if_missing=False,
            egress_preconfigured_ack=True,
        )

        workspace = AzureSandboxWorkspace(config, group_client=group_client)
        result = workspace.exec_command("prepare_workspace")

        group_client.get_sandbox_client.assert_called_once_with("sbx")
        sandbox.resume.assert_called_once()
        called_shell = sandbox.exec.call_args.args[0]
        self.assertIn("python3 - <<'PY'", called_shell)
        self.assertIn("workspace = Path('/workspace/squad-part3-northwind')", called_shell)
        self.assertEqual("prepare_workspace", result.command_id)
        self.assertEqual(0, result.exit_code)

    def test_azure_create_sandbox_uses_snapshot_or_ubuntu_disk(self) -> None:
        sandbox = Mock(id="sbx-created")
        poller = Mock()
        poller.result.return_value = sandbox
        group_client = Mock()
        group_client.begin_create_sandbox.return_value = poller
        config = AzureSandboxConfig(
            subscription_id="sub",
            resource_group="rg",
            sandbox_group="sbg",
            region="eastus2",
            snapshot_id="snapshot-abc",
            create_if_missing=True,
            egress_preconfigured_ack=True,
        )

        AzureSandboxWorkspace(config, group_client=group_client)

        kwargs = group_client.begin_create_sandbox.call_args.kwargs
        self.assertEqual({"snapshot_id": "snapshot-abc"}, kwargs)

    def test_azure_create_sandbox_wires_default_deny_egress(self) -> None:
        class FakeEgressPolicy:
            default_action = "Deny"

        sandbox = Mock(id="sbx-created")
        poller = Mock()
        poller.result.return_value = sandbox
        group_client = Mock()
        group_client.begin_create_sandbox.return_value = poller
        config = AzureSandboxConfig(
            subscription_id="sub",
            resource_group="rg",
            sandbox_group="sbg",
            region="eastus2",
            create_if_missing=True,
        )

        with patch("squad_aca_sandboxes.sandbox_client._default_deny_egress_policy", return_value=FakeEgressPolicy()):
            AzureSandboxWorkspace(config, group_client=group_client)

        kwargs = group_client.begin_create_sandbox.call_args.kwargs
        self.assertEqual("Deny", kwargs["egress_policy"].default_action)
        self.assertEqual(600, kwargs["auto_suspend_seconds"])

    def test_azure_create_sandbox_without_sdk_id_uses_sanitized_placeholder(self) -> None:
        class FakeEgressPolicy:
            default_action = "Deny"

        sandbox = Mock(id=None)
        poller = Mock()
        poller.result.return_value = sandbox
        group_client = Mock()
        group_client.begin_create_sandbox.return_value = poller
        config = AzureSandboxConfig(
            subscription_id="sub",
            resource_group="rg",
            sandbox_group="sbg",
            region="eastus2",
            create_if_missing=True,
        )

        with patch(
            "squad_aca_sandboxes.sandbox_client._default_deny_egress_policy",
            return_value=FakeEgressPolicy(),
        ):
            workspace = AzureSandboxWorkspace(config, group_client=group_client)

        self.assertEqual(f"aca-sandbox:<{CREATED_SANDBOX_ID_UNAVAILABLE}>", workspace.log_id)
        self.assertNotIn("None", workspace.log_id)

    def test_snapshot_without_sdk_id_uses_sanitized_placeholder(self) -> None:
        sandbox = Mock(id="sbx-created")
        snapshot = Mock(id=None)
        poller = Mock()
        poller.result.return_value = snapshot
        sandbox.begin_create_snapshot.return_value = poller
        config = AzureSandboxConfig(
            subscription_id="sub",
            resource_group="rg",
            sandbox_group="sbg",
            region="eastus2",
            sandbox_id="sbx",
            create_snapshot=True,
            egress_preconfigured_ack=True,
        )
        group_client = Mock()
        group_client.get_sandbox_client.return_value = sandbox
        workspace = AzureSandboxWorkspace(config, group_client=group_client)

        snapshot_log_id = workspace.capture_snapshot()

        self.assertEqual(f"snapshot:<{CREATED_SNAPSHOT_ID_UNAVAILABLE}>", snapshot_log_id)
        self.assertNotIn("None", snapshot_log_id or "")

    def test_existing_sandbox_requires_preconfigured_egress_ack(self) -> None:
        config = AzureSandboxConfig(
            subscription_id="sub",
            resource_group="rg",
            sandbox_group="sbg",
            region="eastus2",
            sandbox_id="sbx",
            create_if_missing=False,
        )

        with self.assertRaisesRegex(RuntimeError, "Default-deny egress must be preconfigured"):
            AzureSandboxWorkspace(config, group_client=Mock())

    def test_redaction_covers_published_json_and_artifacts(self) -> None:
        subscription_id = _fake_subscription_guid()
        resource_id = _fake_resource_id("providers", "Microsoft.App", "sandboxGroups", "sbg")
        output = {
            "artifact": f"published artifact mentions {resource_id}",
            "logs": [f"subscription_id={subscription_id} {resource_id}"],
            "screenshotCaption": f"validation screenshot for {subscription_id}",
        }

        redacted = redact_for_publication(output)

        self.assertNotIn(subscription_id, str(redacted))
        self.assertIn(_redacted_resource_id(), str(redacted))
        self.assertIn("subscription_id=<redacted>", str(redacted))
        self.assertEqual(_redacted_resource_id(), redact_text(resource_id))

    def test_redaction_covers_github_tokens_auth_headers_jwts_and_env_assignments(self) -> None:
        jwt = ".".join(["a" * 12, "b" * 12, "c" * 12])
        text = "\n".join(
            [
                "token=ghp_" + ("A" * 36),
                "fgpat=github_pat_" + ("B" * 82),
                "Authorization: Bearer " + ("C" * 32),
                "Authorization: token " + ("D" * 32),
                "Authorization: Basic " + ("E" * 32),
                "COPILOT_GITHUB_TOKEN=github_pat_" + ("F" * 82),
                "legacy_token_name=gho_" + ("G" * 36),
                "jwt=" + jwt,
            ]
        )

        redacted = redact_text(text)

        self.assertNotIn("ghp_", redacted)
        self.assertNotIn("github_pat_", redacted)
        self.assertNotIn("gho_", redacted)
        self.assertNotIn(jwt, redacted)
        self.assertIn("<REDACTED_GITHUB_TOKEN>", redacted)
        self.assertIn("<REDACTED_AUTH_HEADER>", redacted)
        self.assertIn("<REDACTED_JWT>", redacted)

    def test_opaque_id_never_emits_raw_ids_or_none(self) -> None:
        sandbox_log_id = opaque_id("sandbox-123", prefix="aca-sandbox")
        missing_log_id = opaque_id(None, prefix="aca-sandbox", unavailable=CREATED_SANDBOX_ID_UNAVAILABLE)

        self.assertTrue(sandbox_log_id.startswith("aca-sandbox:<"))
        self.assertNotIn("sandbox-123", sandbox_log_id)
        self.assertNotIn("None", sandbox_log_id)
        self.assertEqual(f"aca-sandbox:<{CREATED_SANDBOX_ID_UNAVAILABLE}>", missing_log_id)
        self.assertNotIn("None", missing_log_id)


if __name__ == "__main__":
    unittest.main()
