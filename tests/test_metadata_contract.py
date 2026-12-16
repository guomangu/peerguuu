"""Dependency-free checks for the media-center JSON contracts and examples."""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_DIR = PROJECT_ROOT / "schemas"


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def resolve_local_ref(root: dict[str, Any], value: dict[str, Any]) -> dict[str, Any]:
    reference = value.get("$ref")
    if not isinstance(reference, str) or not reference.startswith("#/"):
        return value
    current: Any = root
    for token in reference[2:].split("/"):
        current = current[token.replace("~1", "/").replace("~0", "~")]
    return current


def collect_refs(value: Any) -> list[str]:
    if isinstance(value, dict):
        refs = [value["$ref"]] if isinstance(value.get("$ref"), str) else []
        for nested in value.values():
            refs.extend(collect_refs(nested))
        return refs
    if isinstance(value, list):
        return [reference for nested in value for reference in collect_refs(nested)]
    return []


class MetadataContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.schema = load_json(SCHEMA_DIR / "metadata-v2.schema.json")

    def test_schemas_use_2020_12_and_every_internal_reference_resolves(self) -> None:
        schema_files = sorted(SCHEMA_DIR.glob("*.schema.json"))
        self.assertGreaterEqual(len(schema_files), 4)
        for schema_path in schema_files:
            with self.subTest(schema=schema_path.name):
                schema = load_json(schema_path)
                self.assertEqual(schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
                for reference in collect_refs(schema):
                    self.assertTrue(reference.startswith("#/"), reference)
                    resolve_local_ref(schema, {"$ref": reference})

    def test_v2_requires_a_single_target_and_preserves_unknown_legacy_fields(self) -> None:
        self.assertIn("schemaVersion", self.schema["required"])
        self.assertIn("target", self.schema["required"])
        self.assertIn("type", self.schema["required"])
        self.assertEqual(self.schema["properties"]["schemaVersion"]["const"], 2)
        self.assertIs(self.schema["additionalProperties"], True)

        target = resolve_local_ref(self.schema, self.schema["properties"]["target"])
        self.assertEqual(set(target["required"]), {"kind", "name"})
        self.assertEqual(target["properties"]["kind"]["enum"], ["file", "folder"])
        self.assertIs(target["additionalProperties"], True)

    def test_file_identity_is_one_safe_physical_name_not_a_path(self) -> None:
        target = resolve_local_ref(self.schema, self.schema["properties"]["target"])
        basename = resolve_local_ref(self.schema, target["properties"]["name"])
        pattern = re.compile(basename["pattern"])

        for safe in ("Kyoto.mp4", "Aurore #2.flac", "été %.jpg"):
            with self.subTest(safe=safe):
                self.assertRegex(safe, pattern)
        for unsafe in ("", ".hidden", "../private.mp4", "/tmp/private.mp4", "a/b.mp4", "a\\b.mp4", ".."):
            with self.subTest(unsafe=unsafe):
                self.assertNotRegex(unsafe, pattern)

    def test_remote_provenance_requires_identifier_url_timestamp_and_reuse_terms(self) -> None:
        source = self.schema["$defs"]["source"]
        self.assertEqual(source["required"], ["id", "provider", "fields"])
        non_manual = source["allOf"][0]["else"]["required"]
        self.assertEqual(
            set(non_manual),
            {"externalId", "url", "retrievedAt", "reuseTerms"},
        )
        self.assertEqual(source["properties"]["url"]["pattern"], "^https://")

    def test_locked_fields_require_an_explicit_confirmation_record(self) -> None:
        conditional = self.schema["allOf"][0]
        self.assertIn("lockApproval", conditional["then"]["required"])
        approval = self.schema["$defs"]["lockApproval"]
        self.assertEqual(approval["properties"]["confirmed"]["const"], True)

    def test_examples_are_bounded_single_targets_and_cover_required_media_kinds(self) -> None:
        examples_dir = SCHEMA_DIR / "examples"
        examples = [
            load_json(path)
            for path in sorted(examples_dir.glob("*.json"))
            if path.name != "legacy-movie-v1.json"
        ]
        self.assertGreaterEqual(len(examples), 4)

        kinds: set[str] = set()
        for example in examples:
            with self.subTest(title=example.get("title")):
                self.assertEqual(example["schemaVersion"], 2)
                self.assertIn(example["type"], self.schema["properties"]["type"]["enum"])
                self.assertIn(example["target"]["kind"], ("file", "folder"))
                self.assertRegex(example["target"]["name"], r"^[^./\\\x00-\x1f\x7f][^/\\\x00-\x1f\x7f]*$")
                kinds.add(example["type"])

        self.assertIn("episode", kinds)
        self.assertIn("album", kinds)
        self.assertIn("collection", kinds)

    def test_legacy_schema_keeps_known_old_fields_without_closing_extension_fields(self) -> None:
        legacy = load_json(SCHEMA_DIR / "metadata-v1-legacy.schema.json")
        self.assertEqual(legacy["type"], "object")
        self.assertIs(legacy["additionalProperties"], True)
        for field in (
            "type",
            "title",
            "originalTitle",
            "year",
            "overview",
            "genres",
            "rating",
            "durationMinutes",
            "cast",
            "videoFile",
            "subtitles",
        ):
            with self.subTest(field=field):
                self.assertIn(field, legacy["properties"])

        legacy_record = load_json(SCHEMA_DIR / "examples" / "legacy-movie-v1.json")
        self.assertNotIn("schemaVersion", legacy_record)
        self.assertEqual(legacy_record["videoFile"], "Kyoto.mp4")
        self.assertIn("localLegacyField", legacy_record)

    def test_artwork_and_playback_only_reference_safe_neighbor_names(self) -> None:
        artwork_file = resolve_local_ref(
            self.schema,
            self.schema["$defs"]["artworkItem"]["properties"]["file"],
        )
        original_file = resolve_local_ref(
            self.schema,
            self.schema["$defs"]["playback"]["properties"]["original"],
        )
        alternative_file = resolve_local_ref(
            self.schema,
            self.schema["$defs"]["playback"]["properties"]["alternatives"]["items"]["properties"]["file"],
        )
        self.assertEqual(artwork_file["pattern"], original_file["pattern"])
        self.assertEqual(artwork_file["pattern"], alternative_file["pattern"])
        self.assertNotIn("url", self.schema["$defs"]["artworkItem"]["properties"])

    def test_private_progress_uses_bounded_relative_paths_and_no_capabilities(self) -> None:
        progress = load_json(SCHEMA_DIR / "progress-v1.schema.json")
        self.assertIn("items", progress["required"])
        self.assertLessEqual(progress["properties"]["items"]["maxItems"], 50000)
        self.assertIs(progress["additionalProperties"], True)

        item = resolve_local_ref(
            progress,
            progress["properties"]["items"]["items"],
        )
        self.assertTrue({"rootKey", "relativePath", "positionSeconds", "updatedAt"}.issubset(item["required"]))
        self.assertRegex(item["properties"]["rootKey"]["pattern"], r"64")
        self.assertGreaterEqual(item["properties"]["positionSeconds"]["minimum"], 0)
        self.assertLessEqual(item["properties"]["positionSeconds"]["maximum"], 10000000)
        self.assertIn("relativePath", item["properties"])
        for forbidden in ("grantId", "absolutePath", "url", "mediaUrl"):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, item["properties"])


if __name__ == "__main__":
    unittest.main()
