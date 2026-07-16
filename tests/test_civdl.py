#!/usr/bin/env python3
"""Unit tests for the helper functions in scripts/civdl."""

import importlib.machinery
import importlib.util
import pathlib
import unittest

_CIVDL = pathlib.Path(__file__).resolve().parent.parent / "scripts" / "civdl"
_loader = importlib.machinery.SourceFileLoader("civdl", str(_CIVDL))
_spec = importlib.util.spec_from_loader("civdl", _loader)
civdl = importlib.util.module_from_spec(_spec)
_loader.exec_module(civdl)


def make_item(remove=(), **overrides):
    item = {
        "name": "model.safetensors",
        "metadata": {"format": "SafeTensor"},
        "pickleScanResult": "Success",
        "virusScanResult": "Success",
    }
    item.update(overrides)
    for key in remove:
        item.pop(key, None)
    return item


class IsSafeFileTests(unittest.TestCase):
    def test_table(self):
        cases = [
            ("fully valid item", make_item(), True),
            ("missing virus scan", make_item(remove=("virusScanResult",)), False),
            ("failed virus scan", make_item(virusScanResult="Danger"), False),
            ("missing pickle scan", make_item(remove=("pickleScanResult",)), False),
            ("failed pickle scan", make_item(pickleScanResult="Error"), False),
            ("non-safetensor format", make_item(metadata={"format": "PickleTensor"}), False),
            ("wrong file extension", make_item(name="model.ckpt"), False),
            ("metadata is None", make_item(metadata=None), False),
        ]
        for label, item, expected in cases:
            with self.subTest(label):
                self.assertIs(civdl.is_safe_file(item), expected)


class SelectSingleCandidateTests(unittest.TestCase):
    def test_single_safe_file_is_returned(self):
        item = make_item()
        self.assertIs(civdl.select_single_candidate([item]), item)

    def test_primary_wins_among_several(self):
        primary = make_item(name="primary.safetensors", primary=True)
        files = [make_item(name="a.safetensors"), primary, make_item(name="b.safetensors")]
        self.assertIs(civdl.select_single_candidate(files), primary)

    def test_multiple_candidates_without_primary_fail(self):
        files = [make_item(name="a.safetensors"), make_item(name="b.safetensors")]
        with self.assertRaises(SystemExit):
            civdl.select_single_candidate(files)

    def test_multiple_primaries_fail(self):
        files = [
            make_item(name="a.safetensors", primary=True),
            make_item(name="b.safetensors", primary=True),
        ]
        with self.assertRaises(SystemExit):
            civdl.select_single_candidate(files)


if __name__ == "__main__":
    unittest.main()
