from __future__ import annotations

import os
import unittest
from unittest.mock import Mock, patch

from squad_aca_sandboxes.command_catalog import COMMANDS, get_command
from squad_aca_sandboxes.sandbox_client import AzureSandboxConfig, AzureSandboxWorkspace, LocalSandboxWorkspace
from squad_aca_sandboxes.workflow import run_workflow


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
        self.assertEqual(["prepare_workspace", "analyze_workspace", "read_artifact"], list(COMMANDS))
        for command_id in COMMANDS:
            command = get_command(command_id)
            self.assertNotIn("{user", command.shell)
            self.assertNotIn("$(", command.shell)


class AzureClientTests(unittest.TestCase):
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

    def test_azure_existing_sandbox_exec_uses_sdk_and_allowlisted_shell(self) -> None:
        sdk_result = Mock(stdout="ok", stderr="", exit_code=0)
        sandbox = Mock(id="/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg/providers/Microsoft.App/sandboxGroups/sbg/sandboxes/sbx")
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
        )

        workspace = AzureSandboxWorkspace(config, group_client=group_client)
        result = workspace.exec_command("prepare_workspace")

        group_client.get_sandbox_client.assert_called_once_with("sbx")
        sandbox.resume.assert_called_once()
        called_shell = sandbox.exec.call_args.args[0]
        self.assertIn("mkdir -p /workspace/squad-part3-northwind/artifacts", called_shell)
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
        )

        AzureSandboxWorkspace(config, group_client=group_client)

        kwargs = group_client.begin_create_sandbox.call_args.kwargs
        self.assertEqual({"snapshot_id": "snapshot-abc"}, kwargs)


if __name__ == "__main__":
    unittest.main()


