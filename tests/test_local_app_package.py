"""Pure tests for local Peergos app packaging; no account or service is used."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from provision_apps import (  # noqa: E402
    ProvisionError,
    local_app_manifest,
    local_app_package_files,
    prepare_local_app_sources,
)


class LocalAppPackageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.app_dir = Path(self.temp_dir.name) / "guuu-media-center"
        (self.app_dir / "assets").mkdir(parents=True)
        (self.app_dir / "assets" / "index.html").write_text("<!doctype html>", encoding="utf-8")
        self.write_manifest()

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def write_manifest(
        self,
        *,
        app_id: str = "guuumediacenter",
        version: str = "1.2.0",
        launchable: bool = True,
    ) -> None:
        (self.app_dir / "peergos-app.json").write_text(
            json.dumps(
                {
                    "name": app_id,
                    "displayName": "GUUU Media Center",
                    "version": version,
                    "launchable": launchable,
                }
            ),
            encoding="utf-8",
        )

    def test_manifest_checks_expected_identity_semver_and_launchability(self) -> None:
        self.assertEqual(local_app_manifest("guuu-media-center", self.app_dir), ("guuumediacenter", "1.2.0"))

        self.write_manifest(app_id="unexpected")
        with self.assertRaisesRegex(ProvisionError, "identifiant.*ne correspond pas"):
            local_app_manifest("guuu-media-center", self.app_dir)

        self.write_manifest(version="1.2")
        with self.assertRaisesRegex(ProvisionError, "version.*invalide"):
            local_app_manifest("guuu-media-center", self.app_dir)

        self.write_manifest(launchable=False)
        with self.assertRaisesRegex(ProvisionError, "lancement"):
            local_app_manifest("guuu-media-center", self.app_dir)

    def test_package_contains_only_manifest_and_assets_and_rejects_symlinks(self) -> None:
        (self.app_dir / "assets" / "app.js").write_text("// app", encoding="utf-8")
        private_data = self.app_dir / "data"
        private_data.mkdir()
        (private_data / "progress.json").write_text("{}", encoding="utf-8")
        files = local_app_package_files(self.app_dir)
        relative = [path.relative_to(self.app_dir).as_posix() for path in files]
        self.assertEqual(relative, ["assets/app.js", "assets/index.html", "peergos-app.json"])

        (self.app_dir / "assets" / "linked.js").symlink_to(self.app_dir / "assets" / "app.js")
        with self.assertRaisesRegex(ProvisionError, "liens symboliques"):
            local_app_package_files(self.app_dir)

    def test_source_preparation_is_idempotent_and_preserves_existing_app_data(self) -> None:
        (self.app_dir / "assets" / "app.js").write_text("// app", encoding="utf-8")
        (self.app_dir / "data").mkdir()
        (self.app_dir / "data" / "progress.json").write_text("{\"position\": 3}", encoding="utf-8")

        root = Path(self.temp_dir.name) / "project"
        source = root / "apps" / "guuu-media-center"
        source.parent.mkdir(parents=True)
        os.replace(self.app_dir, source)
        community_data = root / "community-apps" / "guuu-media-center" / "data"
        community_data.mkdir(parents=True)
        marker = community_data / "keep.txt"
        marker.write_text("user data", encoding="utf-8")

        with patch("provision_apps.ROOT", root):
            first = prepare_local_app_sources()
            second = prepare_local_app_sources()

        self.assertEqual(first, second)
        self.assertIn("assets/index.html", first["guuu-media-center"][1])
        self.assertIn("peergos-app.json", first["guuu-media-center"][1])
        self.assertNotIn("data/progress.json", first["guuu-media-center"][1])
        self.assertFalse((root / "community-apps" / "guuu-media-center" / "data" / "progress.json").exists())
        self.assertEqual(marker.read_text(encoding="utf-8"), "user data")
        import_path = root / "community-apps" / "import" / "guuumediacenter"
        self.assertTrue(import_path.is_symlink())
        self.assertEqual(import_path.resolve(), (root / "community-apps" / "guuu-media-center").resolve())


if __name__ == "__main__":
    unittest.main()
