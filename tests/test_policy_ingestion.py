"""Manifest and Markdown validation before publication begins."""

import json
import tempfile
import unittest
from pathlib import Path

from app.db.policy_ingestion import load_manifest, parse_passages

PROJECT_ROOT = Path(__file__).resolve().parents[1]
EXAMPLE_MANIFEST = PROJECT_ROOT / "fixtures/policies/manifest.json"


class PolicyIngestionTests(unittest.TestCase):
    def test_current_manifest_has_stable_cited_passages(self) -> None:
        first_hash, policies = load_manifest(EXAMPLE_MANIFEST)
        second_hash, _ = load_manifest(EXAMPLE_MANIFEST)
        self.assertEqual(first_hash, second_hash)
        self.assertEqual([len(p.passages) for p in policies], [10, 15, 9])
        for policy in policies:
            self.assertTrue(policy.version)
            for passage in policy.passages:
                self.assertLessEqual(passage.start_line, passage.end_line)
                self.assertGreater(passage.start_line, 0)
                self.assertTrue(passage.content_hash)

    def test_markdown_blocks_keep_heading_and_source_lines(self) -> None:
        content = (
            "# Returns\n\n## Window\nA paragraph.\n\n"
            "| Item | Days |\n| --- | --- |\n| Return | 30 |\n"
        )
        passages = parse_passages(content)
        self.assertEqual(len(passages), 2)
        self.assertEqual(passages[0].heading_path, ("Returns", "Window"))
        self.assertEqual((passages[0].start_line, passages[0].end_line), (4, 4))
        self.assertIn("A paragraph.", passages[0].text)
        self.assertEqual(passages[1].block_type, "table")
        self.assertEqual((passages[1].start_line, passages[1].end_line), (6, 8))

    def test_empty_or_oversized_content_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            parse_passages("# Heading only\n")
        with self.assertRaises(ValueError):
            parse_passages("A" * 12001)

    def test_manifest_rejects_path_escape_and_invalid_rules(self) -> None:
        template = json.loads(EXAMPLE_MANIFEST.read_text())
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            directory = root / "policies"
            directory.mkdir()
            (root / "outside.md").write_text("Outside content.\n", encoding="utf-8")
            manifest = directory / "manifest.json"
            for change in (
                {"file": "../outside.md"},
                {"rule_config": {"window_days": -1}},
            ):
                entries = [dict(template[0])]
                entries[0].update(change)
                manifest.write_text(json.dumps(entries), encoding="utf-8")
                with self.subTest(change=change), self.assertRaises(ValueError):
                    load_manifest(manifest)
