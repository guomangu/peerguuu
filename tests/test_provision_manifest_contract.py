"""Pure contract tests for manifest parsing; no Peergos service is contacted."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from provision_apps import ProvisionError, app_id_from_manifest  # noqa: E402


class AppManifestContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.app_dir = Path(self.temp_dir.name) / "guuu-media-center"
        self.app_dir.mkdir()
        self.manifest = self.app_dir / "peergos-app.json"

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def write_manifest(self, value: object) -> None:
        self.manifest.write_text(json.dumps(value), encoding="utf-8")

    def test_derives_peergos_app_id_from_display_name(self) -> None:
        self.write_manifest({"displayName": "GUUU Media Center"})

        self.assertEqual(app_id_from_manifest(self.app_dir), "guuumediacenter")

    def test_prefers_explicit_id_when_present(self) -> None:
        self.write_manifest({"name": "guuu-media-center", "displayName": "GUUU Media Center"})

        self.assertEqual(app_id_from_manifest(self.app_dir), "guuu-media-center")

    def test_rejects_missing_or_malformed_manifest(self) -> None:
        with self.assertRaisesRegex(ProvisionError, "Manifeste absent"):
            app_id_from_manifest(self.app_dir)

        self.manifest.write_text("{", encoding="utf-8")
        with self.assertRaisesRegex(ProvisionError, "Manifeste invalide"):
            app_id_from_manifest(self.app_dir)

    def test_rejects_ids_that_could_escape_application_directory(self) -> None:
        for invalid in ("../other", "bad name", "../../etc", ".hidden"):
            with self.subTest(invalid=invalid):
                self.write_manifest({"name": invalid, "displayName": "GUUU Media Center"})
                with self.assertRaisesRegex(ProvisionError, "Nom d'application Peergos invalide"):
                    app_id_from_manifest(self.app_dir)

    def test_rejects_a_manifest_with_no_valid_app_id(self) -> None:
        self.write_manifest({"displayName": "!!!"})

        with self.assertRaisesRegex(ProvisionError, "Nom d'application Peergos invalide"):
            app_id_from_manifest(self.app_dir)

if __name__ == "__main__":
    unittest.main()
