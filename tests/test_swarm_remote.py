#!/usr/bin/env python3
"""Unit tests for the fixed swarm-remote protocol and filesystem safety."""

from __future__ import annotations

import hashlib
import io
import importlib.machinery
import importlib.util
import json
import os
import pathlib
import subprocess
import tempfile
import time
import unittest
import uuid
from unittest.mock import patch


REMOTE_SCRIPT = pathlib.Path(__file__).resolve().parent.parent / "scripts" / "swarm-remote"


def load_remote(root: pathlib.Path):
    workspace = root / "workspace"
    private = root / "private"
    runtime = root / "runtime"
    service_runtime = root / "services"
    os.environ.update({
        "SWARM_REMOTE_WORKSPACE": str(workspace),
        "SWARM_REMOTE_PRIVATE": str(private),
        "SWARM_REMOTE_RUNTIME": str(runtime),
        "SWARM_REMOTE_SERVICE_RUNTIME": str(service_runtime),
        "SWARM_REMOTE_STABLE_SECONDS": "0",
    })
    name = f"swarm_remote_{uuid.uuid4().hex}"
    loader = importlib.machinery.SourceFileLoader(name, str(REMOTE_SCRIPT))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def install_asset(module, storage: str, asset_type: str, name: str, content: bytes, version_id: str | None = None):
    root = module.target_root(storage, asset_type)
    root.mkdir(parents=True, exist_ok=True)
    path = root / name
    path.write_bytes(content)
    metadata = {"modelspec.title": name.removesuffix(".safetensors")}
    if version_id:
        metadata.update({
            "modelspec.source": f"https://civitai.com/models/1?modelVersionId={version_id}",
            "swarm_remote.model_version_id": version_id,
            "swarm_remote.sha256": hashlib.sha256(content).hexdigest(),
        })
    path.with_suffix(".swarm.json").write_text(json.dumps(metadata), encoding="utf-8")
    return path


class SwarmRemoteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.temp.name)
        self.remote = load_remote(self.root)
        (self.remote.PRIVATE).mkdir(parents=True)
        (self.remote.PRIVATE / ".vault-version").write_text("test\n", encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def test_inventory_reads_public_and_private_assets(self):
        install_asset(self.remote, "public", "lora", "public.safetensors", b"public", "123")
        install_asset(self.remote, "private", "checkpoint", "private.safetensors", b"private", "456")
        assets, complete = self.remote.inventory()
        self.assertTrue(complete)
        self.assertEqual({item["assetId"] for item in assets}, {"civitai:123", "civitai:456"})
        self.assertNotIn("_path", assets[0])

    def test_locked_inventory_is_explicitly_incomplete(self):
        (self.remote.PRIVATE / ".vault-version").unlink()
        install_asset(self.remote, "public", "vae", "public.safetensors", b"public", "123")
        assets, complete = self.remote.inventory()
        self.assertFalse(complete)
        self.assertEqual(len(assets), 1)
        self.assertEqual(assets[0]["storage"], "public")

    def test_inventory_reuses_hash_until_file_changes(self):
        path = install_asset(self.remote, "public", "vae", "public.safetensors", b"public", "123")
        self.remote.inventory()
        original = self.remote.sha256_file
        self.remote.sha256_file = lambda _path: self.fail("unchanged model was re-hashed")
        self.remote.inventory()
        self.remote.sha256_file = original
        path.write_bytes(b"changed")
        assets, _complete = self.remote.inventory()
        self.assertEqual(assets[0]["sha256"], hashlib.sha256(b"changed").hexdigest())

    def test_remove_deletes_only_selected_bundle(self):
        selected = install_asset(self.remote, "public", "lora", "selected.safetensors", b"one", "123")
        other = install_asset(self.remote, "public", "lora", "other.safetensors", b"two", "456")
        selected.with_name("selected.preview.png").write_bytes(b"preview")
        removed = self.remote.remove_asset("lora", "civitai:123")
        self.assertEqual(removed["assetId"], "civitai:123")
        self.assertFalse(selected.exists())
        self.assertFalse(selected.with_suffix(".swarm.json").exists())
        self.assertFalse(selected.with_name("selected.preview.png").exists())
        self.assertTrue(other.exists())
        self.assertTrue(other.with_suffix(".swarm.json").exists())

    def test_duplicate_download_completes_without_reading_a_token(self):
        install_asset(self.remote, "public", "lora", "existing.safetensors", b"same", "123")
        self.remote.read_secret = lambda *_args, **_kwargs: self.fail("duplicate requested a token")
        job = self.remote.start_download("lora", "public", "123")
        self.assertEqual(job["state"], "completed")
        self.assertEqual(job["assetId"], "civitai:123")

    def test_download_token_is_optional_in_remote_request(self):
        with patch("sys.stdin", io.StringIO("{}")):
            self.assertEqual(self.remote.read_optional_secret("civitaiToken"), "")
        with patch("sys.stdin", io.StringIO('{"civitaiToken":"secret"}')):
            self.assertEqual(self.remote.read_optional_secret("civitaiToken"), "secret")

    def test_download_authentication_failures_are_actionable(self):
        self.assertEqual(self.remote.download_error(3)["code"], "CIVITAI_TOKEN_REQUIRED")
        self.assertEqual(self.remote.download_error(4)["code"], "CIVITAI_TOKEN_REJECTED")
        self.assertIsInstance(self.remote.download_error(1), str)

    def test_download_scheduler_runs_four_and_queues_the_fifth(self):
        fake_civdl = self.root / "fake-civdl"
        fake_civdl.write_text("#!/bin/sh\nsleep 30\n", encoding="utf-8")
        fake_civdl.chmod(0o755)
        self.remote.CIVDL = str(fake_civdl)
        self.remote.read_optional_secret = lambda *_args, **_kwargs: "token"
        jobs = [self.remote.start_download("lora", "public", str(100 + index)) for index in range(5)]
        deadline = time.time() + 5
        states = []
        while time.time() < deadline:
            states = [self.remote.load_job(job["id"])["state"] for job in jobs]
            if states.count("downloading") == 4 and states.count("queued") == 1:
                break
            time.sleep(0.05)
        self.assertEqual(states.count("downloading"), 4)
        self.assertEqual(states.count("queued"), 1)
        pids = [self.remote.load_job(job["id"])["pid"] for job in jobs]
        for job in jobs:
            self.remote.cancel_job(job["id"])
        for pid in pids:
            try:
                os.waitpid(pid, 0)
            except ChildProcessError:
                pass

    def test_manual_transfer_deletes_only_verified_unchanged_file(self):
        output = self.remote.OUTPUT / "nested"
        output.mkdir(parents=True)
        generated = output / "image.png"
        generated.write_bytes(b"image")
        session = self.remote.prepare_transfer("manual")
        result = self.remote.commit_transfer(session["id"], session["manifestSha256"])
        self.assertEqual(result["deletedFiles"], 1)
        self.assertFalse(generated.exists())

    def test_manual_transfer_preserves_file_changed_after_manifest(self):
        self.remote.OUTPUT.mkdir(parents=True)
        generated = self.remote.OUTPUT / "image.png"
        generated.write_bytes(b"first")
        session = self.remote.prepare_transfer("manual")
        generated.write_bytes(b"changed")
        result = self.remote.commit_transfer(session["id"], session["manifestSha256"])
        self.assertEqual(result["deletedFiles"], 0)
        self.assertTrue(generated.exists())

    def test_close_stops_then_requires_manifest_confirmation(self):
        calls = []
        self.remote.run_swarmctl = lambda command, password=None: calls.append((command, password)) or "ok"
        self.remote.OUTPUT.mkdir(parents=True)
        generated = self.remote.OUTPUT / "image.png"
        generated.write_bytes(b"image")
        session = self.remote.prepare_transfer("close")
        result = self.remote.commit_transfer(
            session["id"], session["manifestSha256"], password="vault-secret"
        )
        self.assertEqual(calls, [("stop", None), ("close-finalize", "vault-secret")])
        self.assertTrue(result["safeToTerminate"])
        self.assertFalse(generated.exists())

    def test_close_retry_does_not_request_already_confirmed_outputs_again(self):
        calls = []

        def fake_swarmctl(command, password=None):
            calls.append((command, password))
            if command == "close-finalize" and sum(item[0] == command for item in calls) == 1:
                raise self.remote.RemoteError("VAULT_SAVE_FAILED", "retry", retryable=True)
            return "ok"

        self.remote.run_swarmctl = fake_swarmctl
        self.remote.OUTPUT.mkdir(parents=True)
        generated = self.remote.OUTPUT / "image.png"
        generated.write_bytes(b"image")
        session = self.remote.prepare_transfer("close")
        with self.assertRaises(self.remote.RemoteError):
            self.remote.commit_transfer(session["id"], session["manifestSha256"], password="wrong")
        self.assertFalse(generated.exists())
        resumed = self.remote.prepare_transfer("close")
        self.assertTrue(resumed["outputsConfirmed"])
        result = self.remote.commit_transfer(
            resumed["id"], resumed["manifestSha256"], password="correct"
        )
        self.assertTrue(result["safeToTerminate"])

    def test_close_rejects_symbolic_links_in_output(self):
        self.remote.run_swarmctl = lambda *_args, **_kwargs: "ok"
        self.remote.OUTPUT.mkdir(parents=True)
        target = self.root / "outside"
        target.write_bytes(b"outside")
        (self.remote.OUTPUT / "link").symlink_to(target)
        with self.assertRaises(self.remote.RemoteError) as raised:
            self.remote.prepare_transfer("close")
        self.assertEqual(raised.exception.code, "OUTPUT_TRANSFER_FAILED")
        self.assertTrue(target.exists())

    def test_close_state_blocks_new_downloads_and_asset_removal(self):
        self.remote.run_swarmctl = lambda *_args, **_kwargs: "ok"
        install_asset(self.remote, "public", "lora", "installed.safetensors", b"model", "123")
        self.remote.OUTPUT.mkdir(parents=True)
        self.remote.prepare_transfer("close")
        with self.assertRaises(self.remote.RemoteError) as download_error:
            self.remote.start_download("lora", "public", "456")
        self.assertEqual(download_error.exception.code, "OPERATION_CONFLICT")
        with self.assertRaises(self.remote.RemoteError) as removal_error:
            self.remote.remove_asset("lora", "civitai:123")
        self.assertEqual(removal_error.exception.code, "OPERATION_CONFLICT")

    def test_manifest_confirmation_must_match(self):
        self.remote.OUTPUT.mkdir(parents=True)
        (self.remote.OUTPUT / "image.png").write_bytes(b"image")
        session = self.remote.prepare_transfer("manual")
        with self.assertRaises(self.remote.RemoteError) as raised:
            self.remote.commit_transfer(session["id"], "0" * 64)
        self.assertEqual(raised.exception.code, "OUTPUT_TRANSFER_FAILED")
        self.assertTrue((self.remote.OUTPUT / "image.png").exists())

    def test_status_reports_llm_without_changing_core_stack_state(self):
        self.remote.service_running = lambda service: service != "llm"
        current = self.remote.status()
        self.assertEqual(current["stack"]["state"], "running")
        self.assertEqual(current["stack"]["llm"], "stopped")

    def test_llm_dispatch_uses_only_fixed_start_and_stop_commands(self):
        calls = []
        self.remote.run_swarmctl = lambda command, password=None: calls.append(command) or "ok"
        self.remote.status = lambda: {"stack": {"llm": "running"}}
        start = self.remote.dispatch(self.remote.parser().parse_args(["llm", "start"]))
        stop = self.remote.dispatch(self.remote.parser().parse_args(["llm", "stop"]))
        self.assertEqual(calls, ["llm-start", "llm-stop"])
        self.assertEqual(start["status"]["stack"]["llm"], "running")
        self.assertEqual(stop["status"]["stack"]["llm"], "running")

    def test_llm_start_is_blocked_during_close(self):
        self.remote.active_close_session = lambda: {"state": "prepared"}
        with self.assertRaises(self.remote.RemoteError) as raised:
            self.remote.dispatch(self.remote.parser().parse_args(["llm", "start"]))
        self.assertEqual(raised.exception.code, "OPERATION_CONFLICT")

    def test_llm_start_failure_has_a_specific_error_code(self):
        failed = subprocess.CompletedProcess(
            args=["swarmctl", "llm-start"],
            returncode=1,
            stdout="",
            stderr="model missing",
        )
        with patch.object(self.remote.subprocess, "run", return_value=failed):
            with self.assertRaises(self.remote.RemoteError) as raised:
                self.remote.run_swarmctl("llm-start")
        self.assertEqual(raised.exception.code, "LLM_START_FAILED")


if __name__ == "__main__":
    unittest.main()
