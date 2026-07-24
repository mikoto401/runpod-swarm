#!/usr/bin/env python3
"""Lifecycle regression tests with a fake Restic repository."""

from __future__ import annotations

import os
import pathlib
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


if __name__ == "__main__":
    unittest.main()
