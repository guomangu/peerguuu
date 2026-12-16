"""Pure tests for local Peergos app packaging; no account or service is used."""

from __future__ import annotations

import json
import io
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import provision_apps  # noqa: E402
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

    def create_project_with_local_source(self, root: Path) -> tuple[Path, Path, Path]:
        source = root / "apps" / "guuu-media-center"
        source.parent.mkdir(parents=True)
        shutil.copytree(self.app_dir, source)
        package = root / "peergos-apps" / "guuu-media-center"
        private_data = package / "data"
        private_data.mkdir(parents=True)
        marker = private_data / "preserve.txt"
        marker.write_text("private marker", encoding="utf-8")
        return source, package, marker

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
        staged_data = root / "peergos-apps" / "guuu-media-center" / "data"
        staged_data.mkdir(parents=True)
        marker = staged_data / "keep.txt"
        marker.write_text("user data", encoding="utf-8")

        with patch("provision_apps.ROOT", root):
            first = prepare_local_app_sources()
            second = prepare_local_app_sources()

        self.assertEqual(first, second)
        self.assertIn("assets/index.html", first["guuu-media-center"][1])
        self.assertIn("peergos-app.json", first["guuu-media-center"][1])
        self.assertNotIn("data/progress.json", first["guuu-media-center"][1])
        self.assertFalse((root / "peergos-apps" / "guuu-media-center" / "data" / "progress.json").exists())
        self.assertEqual(marker.read_text(encoding="utf-8"), "user data")
        import_path = root / "peergos-apps" / "import" / "guuumediacenter"
        self.assertTrue(import_path.is_symlink())
        self.assertEqual(import_path.resolve(), (root / "peergos-apps" / "guuu-media-center").resolve())

    def test_prepare_relabels_copied_assets_then_manifest_before_login_and_skips_data(self) -> None:
        root = Path(self.temp_dir.name) / "selinux-order-project"
        _source, package, marker = self.create_project_with_local_source(root)
        events: list[tuple[str, object]] = []
        real_relabel = provision_apps.relabel_local_app_staging

        def fake_run(command: list[str], **_kwargs: object) -> SimpleNamespace:
            events.append(("chcon", command))
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        def relabel_after_copy(staging_dir: Path) -> None:
            events.append(("relabel", staging_dir))
            self.assertEqual(staging_dir, package)
            self.assertTrue((staging_dir / "assets" / "index.html").is_file())
            self.assertTrue((staging_dir / "peergos-app.json").is_file())
            self.assertTrue((root / "peergos-apps" / "import" / "guuumediacenter").is_symlink())
            self.assertEqual(marker.read_text(encoding="utf-8"), "private marker")
            real_relabel(staging_dir, which=lambda _name: "/fake/chcon", run=fake_run)

        def read_environment() -> dict[str, str]:
            events.append(("read_env", None))
            return {"PEERGOS_ADMIN_USERNAME": "synthetic"}

        class FakeLoginChild:
            def close(self) -> None:
                events.append(("close", None))

        def login(_values: dict[str, str]) -> FakeLoginChild:
            events.append(("login", None))
            return FakeLoginChild()

        def install(_values: dict[str, str], _client: FakeLoginChild, _apps: object) -> None:
            events.append(("install", None))

        with (
            patch("provision_apps.ROOT", root),
            patch("provision_apps.selinux_is_active", return_value=True),
            patch("provision_apps.relabel_local_app_staging", side_effect=relabel_after_copy),
            patch("provision_apps.read_env", side_effect=read_environment),
            patch("provision_apps.login", side_effect=login),
            patch("provision_apps.install_apps", side_effect=install),
            redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(provision_apps.main(), 0)

        relabel_index = next(index for index, (kind, _value) in enumerate(events) if kind == "relabel")
        read_index = next(index for index, (kind, _value) in enumerate(events) if kind == "read_env")
        login_index = next(index for index, (kind, _value) in enumerate(events) if kind == "login")
        self.assertLess(relabel_index, read_index)
        self.assertLess(read_index, login_index)
        chcon_commands = [value for kind, value in events if kind == "chcon"]
        self.assertEqual(
            chcon_commands,
            [
                ["/fake/chcon", "-Rt", "container_file_t", str(package / "assets")],
                ["/fake/chcon", "-Rt", "container_file_t", str(package / "peergos-app.json")],
            ],
        )
        self.assertTrue(all("data" not in Path(command[-1]).parts for command in chcon_commands))
        self.assertEqual(marker.read_text(encoding="utf-8"), "private marker")

    def test_selinux_inactive_skips_chcon(self) -> None:
        package = Path(self.temp_dir.name) / "inactive-package"
        (package / "assets").mkdir(parents=True)
        (package / "peergos-app.json").write_text("{}", encoding="utf-8")
        run_calls: list[list[str]] = []

        def fake_run(command: list[str], **_kwargs: object) -> SimpleNamespace:
            run_calls.append(command)
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        with patch("provision_apps.selinux_is_active", return_value=False) as active:
            provision_apps.relabel_local_app_staging(package, which=lambda _name: None, run=fake_run)

        active.assert_called_once()
        self.assertEqual(run_calls, [])

    def test_active_selinux_chcon_missing_or_failed_stops_main_before_login_and_preserves_data(self) -> None:
        scenarios = (
            ("missing", None, 0, ""),
            ("failed", "/fake/chcon", 1, "permission denied"),
        )
        for label, chcon_path, return_code, stderr in scenarios:
            with self.subTest(label=label):
                root = Path(self.temp_dir.name) / f"selinux-failure-{label}"
                _source, package, marker = self.create_project_with_local_source(root)
                real_relabel = provision_apps.relabel_local_app_staging
                commands: list[list[str]] = []

                def fake_run(command: list[str], **_kwargs: object) -> SimpleNamespace:
                    commands.append(command)
                    return SimpleNamespace(returncode=return_code, stdout="", stderr=stderr)

                def relabel_with_fake_chcon(staging_dir: Path) -> None:
                    real_relabel(staging_dir, which=lambda _name: chcon_path, run=fake_run)

                read_env = Mock(return_value={})
                login = Mock()
                errors = io.StringIO()
                with (
                    patch("provision_apps.ROOT", root),
                    patch("provision_apps.selinux_is_active", return_value=True),
                    patch("provision_apps.relabel_local_app_staging", side_effect=relabel_with_fake_chcon),
                    patch("provision_apps.read_env", read_env),
                    patch("provision_apps.login", login),
                    redirect_stderr(errors),
                ):
                    self.assertEqual(provision_apps.main(), 1)

                read_env.assert_not_called()
                login.assert_not_called()
                message = errors.getvalue().lower()
                if chcon_path is None:
                    self.assertIn("chcon", message)
                else:
                    self.assertIn("relabel selinux", message)
                    self.assertIn(stderr, message)
                self.assertEqual(marker.read_text(encoding="utf-8"), "private marker")
                self.assertTrue(all("data" not in Path(command[-1]).parts for command in commands))


class FakePeergosCLI:
    def __init__(self, *, remote_version: str) -> None:
        self.remote_version = remote_version
        self.commands: list[str] = []
        self.uploads: list[str] = []


if __name__ == "__main__":
    unittest.main()
