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


class MetadataTests(unittest.TestCase):
    def test_plain_text_removes_html(self):
        self.assertEqual(
            civdl.plain_text("<p>Hello &amp; welcome</p><p>Second line</p>"),
            "Hello & welcome\nSecond line",
        )

    def test_build_swarm_metadata(self):
        version = {
            "modelId": 123,
            "name": "Version One",
            "description": "<p>Version description</p>",
            "createdAt": "2026-01-02T03:04:05Z",
            "baseModel": "Illustrious",
            "trainedWords": ["word one", "word two"],
        }
        model = {
            "name": "Model Name",
            "description": "<p>Model description</p>",
            "creator": {"username": "creator"},
            "tags": ["anime", "style"],
        }
        result = civdl.build_swarm_metadata(version, model, 456, "fallback")
        self.assertEqual(result["modelspec.title"], "Model Name - Version One")
        self.assertIn("https://civitai.com/models/123?modelVersionId=456", result["modelspec.description"])
        self.assertIn("Version description", result["modelspec.description"])
        self.assertEqual(result["modelspec.author"], "creator")
        self.assertEqual(result["modelspec.trigger_phrase"], "word one; word two")
        self.assertEqual(result["modelspec.tags"], "anime, style")
        self.assertEqual(result["modelspec.usage_hint"], "Illustrious")

    def test_preview_requires_trusted_image_url(self):
        version = {
            "images": [
                {"type": "video", "url": "https://image.civitai.com/video.mp4"},
                {"type": "image", "url": "https://example.com/untrusted.jpg"},
                {"type": "image", "url": "https://image.civitai.com/preview.jpeg"},
            ]
        }
        self.assertEqual(
            civdl.select_preview_url(version),
            "https://image.civitai.com/preview.jpeg",
        )

    def test_civitai_url_validation(self):
        self.assertTrue(civdl.is_trusted_civitai_url("https://civitai.com/file"))
        self.assertTrue(civdl.is_trusted_civitai_url("https://image.civitai.com/file"))
        self.assertFalse(civdl.is_trusted_civitai_url("http://civitai.com/file"))
        self.assertFalse(civdl.is_trusted_civitai_url("https://civitai.com.example.org/file"))

    def test_preview_magic(self):
        import tempfile

        with tempfile.TemporaryDirectory() as directory:
            path = pathlib.Path(directory) / "preview"
            path.write_bytes(b"\xff\xd8\xffjpeg")
            self.assertTrue(civdl.preview_matches_content_type(path, "image/jpeg"))
            self.assertFalse(civdl.preview_matches_content_type(path, "image/png"))


if __name__ == "__main__":
    unittest.main()
