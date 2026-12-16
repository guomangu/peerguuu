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
    sync_local_app,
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

    def fake_run_command(self, client: "FakePeergosCLI", command: str, timeout: int = 1800) -> str:
        client.commands.append(command)
        if command.startswith("cat "):
            return json.dumps({"version": client.remote_version})
        if command.startswith("ls "):
            return "assets"
        if command.startswith("mkdir "):
            return "created"
        if command.startswith("put "):
            client.uploads.append(command)
            if command.endswith("/peergos-app.json"):
                client.remote_version = "1.2.0"
            return "Successfully uploaded"
        self.fail(f"Unexpected fake Peergos CLI command: {command}")

    def test_sync_uploads_assets_then_manifest_without_app_data(self) -> None:
        (self.app_dir / "assets" / "app.js").write_text("// app", encoding="utf-8")
        data_dir = self.app_dir / "data"
        data_dir.mkdir()
        (data_dir / "progress.json").write_text("{\"position\": 7}", encoding="utf-8")
        client = FakePeergosCLI(remote_version="1.1.0")

        with patch("provision_apps.run_command", side_effect=self.fake_run_command):
            sync_local_app(client, self.app_dir, "guuu-media-center", "/test/.apps/guuumediacenter")

        targets = [command.rsplit(" ", 1)[-1] for command in client.uploads]
        self.assertEqual(
            targets,
            [
                "/test/.apps/guuumediacenter/assets/app.js",
                "/test/.apps/guuumediacenter/assets/index.html",
                "/test/.apps/guuumediacenter/peergos-app.json",
            ],
        )
        self.assertTrue(client.uploads[-1].endswith("/peergos-app.json"))
        self.assertEqual(client.remote_version, "1.2.0")
        self.assertFalse(any("data/" in command for command in client.commands))

    def test_sync_skips_all_writes_when_remote_version_matches(self) -> None:
        client = FakePeergosCLI(remote_version="1.2.0")

        with patch("provision_apps.run_command", side_effect=self.fake_run_command):
            sync_local_app(client, self.app_dir, "guuu-media-center", "/test/.apps/guuumediacenter")

        self.assertEqual(client.uploads, [])
        self.assertEqual(len(client.commands), 1)
        self.assertTrue(client.commands[0].startswith("cat "))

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


class FakePeergosCLI:
    def __init__(self, *, remote_version: str) -> None:
        self.remote_version = remote_version
        self.commands: list[str] = []
        self.uploads: list[str] = []


if __name__ == "__main__":
    unittest.main()
