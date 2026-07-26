#!/usr/bin/env python3
"""Unit tests for the pinned LLM conversion and installation boundary."""

from __future__ import annotations

import hashlib
import importlib.machinery
import importlib.util
import os
import pathlib
import tempfile
import types
import unittest
import uuid
from unittest.mock import patch


INSTALLER = (
    pathlib.Path(__file__).resolve().parent.parent
    / "scripts"
    / "install-llm-model"
)


def load_installer(root: pathlib.Path):
    workspace = root / "workspace"
    os.environ.update({
        "SWARM_LLM_WORKSPACE": str(workspace),
        "SWARM_LLM_BUILD_ROOT": str(root / "build" / "llm"),
        "SWARM_LLM_MODEL_DIRECTORY": str(
            workspace / "public" / "models" / "llm"
        ),
        "SWARM_LLM_SKIP_MOUNTPOINT_CHECK": "1",
    })
    name = f"install_llm_model_{uuid.uuid4().hex}"
    loader = importlib.machinery.SourceFileLoader(name, str(INSTALLER))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class InstallLlmModelTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.temp.name)
        self.installer = load_installer(self.root)

    def tearDown(self):
        self.temp.cleanup()

    def test_exact_source_revision_and_public_destination_are_pinned(self):
        self.assertEqual(
            self.installer.SOURCE_REPOSITORY,
            "llmfan46/gemma-4-12B-agentic-fable5-composer2.5-v2-3.5x-tau2-uncensored-heretic",
        )
        self.assertEqual(
            self.installer.SOURCE_REVISION,
            "76e6ccb37dc8cd448f7ecd0f1429d254b545cc41",
        )
        self.assertEqual(self.installer.LLAMA_CPP_COMMIT, "9e3b928fd")
        self.assertEqual(
            self.installer.MODEL_DIRECTORY,
            self.installer.WORKSPACE / "public" / "models" / "llm",
        )
        self.assertIn("Q4_K_M", self.installer.MODEL_FILENAME)
        self.assertIn("mmproj-BF16", self.installer.MMPROJ_FILENAME)

    def test_conversion_requires_65_gib_of_container_disk(self):
        self.installer.BUILD_ROOT.parent.mkdir(parents=True)
        with patch.object(
            self.installer.shutil,
            "disk_usage",
            return_value=types.SimpleNamespace(free=64 * 1024**3),
        ):
            with self.assertRaisesRegex(RuntimeError, "at least 65 GiB"):
                self.installer.require_free_space()

    def test_completed_conversions_can_resume_with_12_gib_free(self):
        self.installer.BUILD_ROOT.mkdir(parents=True)
        bf16 = self.installer.BUILD_ROOT / "fable-composer-v2-BF16.gguf"
        mmproj = self.installer.BUILD_ROOT / self.installer.MMPROJ_FILENAME
        bf16.write_bytes(b"GGUF")
        mmproj.write_bytes(b"GGUF")

        with (
            patch.object(
                self.installer,
                "installed_manifest",
                return_value=None,
            ),
            patch.object(
                self.installer.shutil,
                "disk_usage",
                return_value=types.SimpleNamespace(free=12 * 1024**3),
            ),
            patch.object(
                self.installer,
                "source_snapshot",
                side_effect=AssertionError("resume must not fetch source"),
            ),
            patch.object(
                self.installer,
                "validate_gguf",
                side_effect=RuntimeError("stop after resume preflight"),
            ),
        ):
            with self.assertRaisesRegex(
                RuntimeError,
                "stop after resume preflight",
            ):
                self.installer.install()

    def test_verified_copy_is_atomic_and_preserves_digest(self):
        source = self.root / "source.gguf"
        target = self.root / "models" / "target.gguf"
        source.write_bytes(b"GGUF" + b"model")
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        self.installer.copy_verified(source, target, digest)
        self.assertEqual(target.read_bytes(), source.read_bytes())
        self.assertFalse(list(target.parent.glob("*.part")))

    def test_failed_quantization_removes_partial_artifact(self):
        source = self.root / "source.gguf"
        target = self.root / "target.gguf"
        source.write_bytes(b"GGUF")

        def fail_after_partial(command):
            pathlib.Path(command[2]).write_bytes(b"partial")
            raise self.installer.subprocess.CalledProcessError(1, command)

        self.installer.run = fail_after_partial
        with self.assertRaises(self.installer.subprocess.CalledProcessError):
            self.installer.quantize(source, target)
        self.assertFalse(target.exists())
        self.assertFalse(target.with_name(f".{target.name}.part").exists())

    def test_cleanup_refuses_unverified_install(self):
        self.installer.BUILD_ROOT.mkdir(parents=True)
        (self.installer.BUILD_ROOT / "source").write_text(
            "retained\n", encoding="utf-8"
        )
        with self.assertRaisesRegex(RuntimeError, "Refusing to remove"):
            self.installer.cleanup()
        self.assertTrue(self.installer.BUILD_ROOT.exists())


if __name__ == "__main__":
    unittest.main()
