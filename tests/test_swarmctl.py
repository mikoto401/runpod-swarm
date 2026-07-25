#!/usr/bin/env python3
"""Lifecycle regression tests with a fake Restic repository."""

from __future__ import annotations

import os
import pathlib
import signal
import subprocess
import tempfile
import unittest


SWARMCTL = pathlib.Path(__file__).resolve().parent.parent / "scripts" / "swarmctl"


class SwarmctlCloseTests(unittest.TestCase):
    def test_failed_historical_prune_is_retried_before_plaintext_deletion(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            workspace = root / "workspace"
            private = root / "private"
            state = workspace / "state"
            repository = workspace / "vault"
            fake_bin = root / "bin"
            fake_bin.mkdir()
            state.mkdir(parents=True)
            repository.mkdir(parents=True)
            private.joinpath("output").mkdir(parents=True)
            repository.joinpath("config").write_text("fake\n", encoding="utf-8")
            private.joinpath(".vault-version").write_text("test\n", encoding="utf-8")
            private.joinpath("settings.json").write_text("{}\n", encoding="utf-8")

            mountpoint = fake_bin / "mountpoint"
            mountpoint.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            mountpoint.chmod(0o755)

            restic = fake_bin / "restic"
            restic.write_text(
                """#!/usr/bin/env python3
import os, pathlib, sys
args = sys.argv[1:]
command = args[2] if len(args) > 2 and args[0] == '-r' else args[0]
with open(os.environ['FAKE_RESTIC_LOG'], 'a', encoding='utf-8') as handle:
    handle.write(' '.join(args) + '\\n')
if command == 'forget':
    marker = pathlib.Path(os.environ['FAKE_RESTIC_FAILED_ONCE'])
    if not marker.exists():
        marker.write_text('failed\\n', encoding='utf-8')
        raise SystemExit(1)
raise SystemExit(0)
""",
                encoding="utf-8",
            )
            restic.chmod(0o755)

            log = root / "restic.log"
            environment = os.environ.copy()
            environment.update({
                "PATH": f"{fake_bin}:{environment['PATH']}",
                "SWARM_WORKSPACE": str(workspace),
                "SWARM_PRIVATE": str(private),
                "SWARM_STATE": str(state),
                "SWARM_RUNTIME": str(root / "runtime"),
                "SWARM_REPOSITORY": str(repository),
                "SWARM_PASSWORD_STDIN": "1",
                "FAKE_RESTIC_LOG": str(log),
                "FAKE_RESTIC_FAILED_ONCE": str(root / "failed-once"),
            })

            first = subprocess.run(
                ["bash", str(SWARMCTL), "close-finalize"],
                input="vault-password\n",
                text=True,
                capture_output=True,
                env=environment,
            )
            self.assertNotEqual(first.returncode, 0)
            self.assertTrue(private.exists())
            self.assertEqual(state.joinpath("output-migration.status").read_text().strip(), "failed")

            second = subprocess.run(
                ["bash", str(SWARMCTL), "close-finalize"],
                input="vault-password\n",
                text=True,
                capture_output=True,
                env=environment,
            )
            self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
            self.assertFalse(private.exists())
            self.assertEqual(state.joinpath("vault.status").read_text().strip(), "safe-to-terminate")
            self.assertEqual(state.joinpath("output-migration.status").read_text().strip(), "complete")
            calls = log.read_text(encoding="utf-8")
            self.assertEqual(calls.count(" forget "), 2)
            self.assertIn(f"--exclude {private}/output", calls)


class SwarmctlLlmTests(unittest.TestCase):
    def environment(self, root: pathlib.Path) -> tuple[dict[str, str], pathlib.Path, pathlib.Path]:
        workspace = root / "workspace"
        private = root / "private"
        fake_bin = root / "bin"
        workspace.mkdir()
        fake_bin.mkdir()
        mountpoint = fake_bin / "mountpoint"
        mountpoint.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        mountpoint.chmod(0o755)
        environment = os.environ.copy()
        environment.update({
            "PATH": f"{fake_bin}:{environment['PATH']}",
            "SWARM_WORKSPACE": str(workspace),
            "SWARM_PRIVATE": str(private),
            "SWARM_STATE": str(workspace / "state"),
            "SWARM_RUNTIME": str(root / "runtime"),
            "SWARM_REPOSITORY": str(workspace / "vault"),
            "SWARM_LLM_MODEL_DIR": str(workspace / "public" / "models" / "llm"),
            "SWARM_LLM_START_TIMEOUT": "2",
        })
        return environment, workspace, private

    def test_llm_start_refuses_locked_vault_without_creating_plaintext_tree(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            environment, _workspace, private = self.environment(root)
            result = subprocess.run(
                ["bash", str(SWARMCTL), "llm-start"],
                text=True,
                capture_output=True,
                env=environment,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("vault is locked", result.stdout + result.stderr)
            self.assertFalse(private.exists())

    def test_normal_stack_start_does_not_auto_start_llm(self):
        source = SWARMCTL.read_text(encoding="utf-8")
        start_services = source.split("start_services() {", 1)[1].split(
            "\n}", 1
        )[0]
        stop_services = source.split("stop_services() {", 1)[1].split(
            "\n}", 1
        )[0]
        self.assertNotIn("start_llm", start_services)
        self.assertLess(
            stop_services.index("stop_service llm"),
            stop_services.index("stop_service proxy"),
        )

    def test_llm_lifecycle_is_explicit_idempotent_and_stoppable(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            environment, workspace, private = self.environment(root)
            private.mkdir()
            (private / ".vault-version").write_text("test\n", encoding="utf-8")
            model_dir = workspace / "public" / "models" / "llm"
            model_dir.mkdir(parents=True)
            for name in (
                "gemma-4-12B-agentic-fable5-composer2.5-v2-3.5x-tau2-uncensored-heretic-Q4_K_M.gguf",
                "gemma-4-12B-agentic-fable5-composer2.5-v2-3.5x-tau2-uncensored-heretic-mmproj-BF16.gguf",
            ):
                (model_dir / name).write_bytes(b"GGUF")

            llama_server = root / "llama-server"
            llama_server.write_text(
                "#!/usr/bin/env python3\nimport time\ntime.sleep(60)\n",
                encoding="utf-8",
            )
            llama_server.chmod(0o755)
            environment["SWARM_LLM_SERVER"] = str(llama_server)
            curl = root / "bin" / "curl"
            curl.write_text("#!/bin/sh\nsleep 0.1\nexit 0\n", encoding="utf-8")
            curl.chmod(0o755)

            pid_file = root / "runtime" / "llm.pid"
            try:
                first = subprocess.run(
                    ["bash", str(SWARMCTL), "llm-start"],
                    text=True,
                    capture_output=True,
                    env=environment,
                )
                self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
                pid = int(pid_file.read_text(encoding="utf-8"))
                second = subprocess.run(
                    ["bash", str(SWARMCTL), "llm-start"],
                    text=True,
                    capture_output=True,
                    env=environment,
                )
                self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
                self.assertEqual(int(pid_file.read_text(encoding="utf-8")), pid)
                self.assertIn("already running", second.stdout)

                stopped = subprocess.run(
                    ["bash", str(SWARMCTL), "llm-stop"],
                    text=True,
                    capture_output=True,
                    env=environment,
                )
                self.assertEqual(stopped.returncode, 0, stopped.stdout + stopped.stderr)
                self.assertFalse(pid_file.exists())
                self.assertTrue((private / "logs" / "llm.log").exists())
            finally:
                if pid_file.exists():
                    os.kill(int(pid_file.read_text(encoding="utf-8")), signal.SIGKILL)


if __name__ == "__main__":
    unittest.main()
