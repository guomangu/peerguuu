"""Safe tests for the explicit Peergos app cleanup command.

Every client in this module is an in-memory fake. No Peergos account, service,
or network connection is used.
"""

from __future__ import annotations

import contextlib
import io
import sys
import unittest
from pathlib import Path
from unittest.mock import patch


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from provision_apps import LOCAL_APP_SOURCES  # noqa: E402
from remove_third_party_apps import (  # noqa: E402
    RemoteEntry,
    RemovalError,
    PeergosCliRemovalClient,
    apply_third_party_app_removal,
    inventory_removable_app_dirs,
    main as removal_main,
    parse_long_listing,
    preview_third_party_app_removal,
)


# These are the 20 app IDs observed in the read-only account inventory. The
# expected preview is intentionally independent of the cleanup implementation.
EXPECTED_INSTALLED_THIRD_PARTY_IDS = [
    "album",
    "chat",
    "chat-api",
    "chess",
    "devicecapture",
    "documentviewer",
    "doom",
    "drawio",
    "ebookreader",
    "email",
    "file2pdf",
    "filepicker",
    "folderpicker",
    "forum",
    "imageviewer",
    "miniphotoeditor",
    "pandoc",
    "passwords",
    "photoroll",
    "weboffice",
]


class FakeRemovalClient:
    """Minimal mutable remote tree implementing the removal client protocol."""

    def __init__(self, username: str, app_ids: list[str] | None = None) -> None:
        self.username = username
        self.root = f"/{username}/.apps"
        self.list_calls: list[str] = []
        self.removed_paths: list[str] = []
        self.entries: dict[str, list[RemoteEntry] | None] = {self.root: []}

        for app_id in app_ids or []:
            self.add_app(app_id)
        for source in LOCAL_APP_SOURCES.values():
            self.add_app(source["app_id"])

        # Empty directories and ordinary files are present in .apps but are not
        # removable app directories.
        self.entries[self.root].append(RemoteEntry("empty-folder", True))
        self.entries[f"{self.root}/empty-folder"] = []
        self.entries[self.root].append(RemoteEntry("readme.txt", False))

    def add_app(self, app_id: str) -> None:
        self.entries[self.root].append(RemoteEntry(app_id, True))
        self.entries[f"{self.root}/{app_id}"] = [RemoteEntry("peergos-app.json", False)]

    def list_directory(self, path: str) -> list[RemoteEntry] | None:
        self.list_calls.append(path)
        entries = self.entries.get(path)
        return None if entries is None else list(entries)

    def remove_directory_recursively(self, path: str) -> None:
        self.removed_paths.append(path)
        self.entries[self.root] = [
            entry for entry in self.entries[self.root] if f"{self.root}/{entry.name}" != path
        ]
        for existing_path in list(self.entries):
            if existing_path == path or existing_path.startswith(path + "/"):
                del self.entries[existing_path]


class FakeChildProcess:
    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        self.closed = True


def build_client(app_ids: list[str] | None = None) -> FakeRemovalClient:
    return FakeRemovalClient("test-user", app_ids)


def build_actual_cli_listing(
    *,
    extra_rows: tuple[str, ...] = (),
    echo: str = "ls -l /peerguuu/.apps",
    prompt: str | None = None,
) -> str:
    """Recreate the raw terminal envelope observed around `ls -l .apps`."""
    terminal_prefix = (
        "\x1b[?1l\x1b>\x1b[?1000l\x1b[?1002l\x1b[?1003l"
        "\x1b[?1005l\x1b[?1006l\x1b[?1015l\x1b[?1016l\x1b[?2004l"
    )
    if prompt is None:
        prompt = (
            "\x1b[?1h\x1b=\x1b[?2004h\x1b[31;40mpeerguuu"
            "\x1b[39m@\x1b[32mhttp://127.0.0.1:8000\x1b[0m"
        )
    listing_rows = [
        f"drw          -  2026-12-16 02:52  {app_id}/"
        for app_id in EXPECTED_INSTALLED_THIRD_PARTY_IDS
    ]
    listing_rows.extend(extra_rows)
    return (
        echo
        + "\n"
        + terminal_prefix
        + "\n".join(listing_rows)
        + "\n"
        + prompt
    )


class ThirdPartyAppRemovalTests(unittest.TestCase):
    def test_inventory_and_dry_run_preview_match_the_known_account_ids(self) -> None:
        client = build_client(EXPECTED_INSTALLED_THIRD_PARTY_IDS)

        inventory = inventory_removable_app_dirs(client, "test-user")
        preview = preview_third_party_app_removal(client, "test-user")

        self.assertEqual(inventory, EXPECTED_INSTALLED_THIRD_PARTY_IDS)
        self.assertEqual(preview, EXPECTED_INSTALLED_THIRD_PARTY_IDS)
        self.assertEqual(client.removed_paths, [])
        self.assertIn("/test-user/.apps", client.list_calls)
        self.assertIn("/test-user/.apps/album", client.list_calls)
        # GUUU's own app ID is excluded before probing its contents.
        self.assertNotIn("/test-user/.apps/guuumediacenter", client.list_calls)
        self.assertIn(
            "guuumediacenter",
            {entry.name for entry in client.entries[client.root]},
        )
        self.assertNotIn("/test-user/.apps/readme.txt", client.list_calls)
        self.assertIn("/test-user/.apps/empty-folder", client.list_calls)

    def test_unknown_and_native_ids_are_included_when_nonempty_directories(self) -> None:
        client = build_client(["addressbook", "legacy-unknown-app"])

        self.assertEqual(
            preview_third_party_app_removal(client, "test-user"),
            ["addressbook", "legacy-unknown-app"],
        )
        self.assertEqual(client.removed_paths, [])

    def test_recursive_removal_is_simulated_only_for_fresh_unowned_targets(self) -> None:
        requested_apps = ["addressbook", "legacy-unknown-app", *EXPECTED_INSTALLED_THIRD_PARTY_IDS]
        expected = sorted(requested_apps)
        client = build_client(requested_apps)

        removed = apply_third_party_app_removal(client, "test-user", expected)

        self.assertEqual(removed, expected)
        self.assertEqual(
            client.removed_paths,
            [f"/test-user/.apps/{app_id}" for app_id in expected],
        )
        remaining_ids = {entry.name for entry in client.entries[client.root]}
        self.assertTrue(
            {source["app_id"] for source in LOCAL_APP_SOURCES.values()} <= remaining_ids
        )
        self.assertIn("empty-folder", remaining_ids)
        self.assertIn("readme.txt", remaining_ids)

    def test_apply_refuses_a_stale_preview_without_deleting_anything(self) -> None:
        client = build_client(["album", "chat"])
        stale_preview = preview_third_party_app_removal(client, "test-user")
        client.entries[client.root] = [
            entry for entry in client.entries[client.root] if entry.name != "chat"
        ]
        del client.entries[f"{client.root}/chat"]

        with self.assertRaisesRegex(RemovalError, "inventaire a changé"):
            apply_third_party_app_removal(client, "test-user", stale_preview)

        self.assertEqual(client.removed_paths, [])

    def test_apply_rejects_malformed_or_unordered_targets_before_mutation(self) -> None:
        client = build_client(["album"])

        with self.assertRaises(RemovalError):
            apply_third_party_app_removal(client, "test-user", ["../outside"])
        with self.assertRaisesRegex(RemovalError, "triée"):
            apply_third_party_app_removal(client, "test-user", ["chat", "album"])

        self.assertEqual(client.removed_paths, [])

    def test_cli_defaults_to_read_only_preview_with_full_remote_paths(self) -> None:
        client = build_client(EXPECTED_INSTALLED_THIRD_PARTY_IDS)
        child = FakeChildProcess()
        output = io.StringIO()
        input_called = False

        def unexpected_input(_prompt: str) -> str:
            nonlocal input_called
            input_called = True
            self.fail("dry-run ne doit pas demander de confirmation")

        with contextlib.redirect_stdout(output):
            status = removal_main(
                [],
                client_factory=lambda _child: client,
                env_reader=lambda: {"PEERGOS_ADMIN_USERNAME": "test-user"},
                login_fn=lambda _values: child,
                input_fn=unexpected_input,
            )

        shown_paths = [line[2:] for line in output.getvalue().splitlines() if line.startswith("- ")]
        self.assertEqual(
            shown_paths,
            [f"/test-user/.apps/{app_id}" for app_id in EXPECTED_INSTALLED_THIRD_PARTY_IDS],
        )
        self.assertEqual(status, 0)
        self.assertFalse(input_called)
        self.assertEqual(client.removed_paths, [])
        self.assertTrue(child.closed)

    def test_cli_requires_exact_delete_confirmation_before_fake_apply(self) -> None:
        apps = ["addressbook", "legacy-unknown-app"]
        client = build_client(apps)
        child = FakeChildProcess()
        output = io.StringIO()

        with contextlib.redirect_stdout(output):
            status = removal_main(
                ["--apply"],
                client_factory=lambda _child: client,
                env_reader=lambda: {"PEERGOS_ADMIN_USERNAME": "test-user"},
                login_fn=lambda _values: child,
                input_fn=lambda _prompt: "no",
            )

        self.assertEqual(status, 0)
        self.assertIn("aucune suppression", output.getvalue())
        self.assertEqual(client.removed_paths, [])

        client = build_client(apps)
        child = FakeChildProcess()
        with contextlib.redirect_stdout(io.StringIO()):
            status = removal_main(
                ["--apply"],
                client_factory=lambda _child: client,
                env_reader=lambda: {"PEERGOS_ADMIN_USERNAME": "test-user"},
                login_fn=lambda _values: child,
                input_fn=lambda _prompt: "DELETE",
            )

        self.assertEqual(status, 0)
        self.assertEqual(
            client.removed_paths,
            ["/test-user/.apps/addressbook", "/test-user/.apps/legacy-unknown-app"],
        )
        self.assertTrue(child.closed)

    def test_provisioner_startup_never_invokes_the_separate_cleanup_command(self) -> None:
        import provision_apps
        import remove_third_party_apps

        child = FakeChildProcess()
        with (
            patch("provision_apps.prepare_local_app_sources", return_value={"guuu-media-center": ()}),
            patch("provision_apps.read_env", return_value={}),
            patch("provision_apps.login", return_value=child),
            patch("provision_apps.install_apps") as install_apps,
            patch.object(remove_third_party_apps, "main") as cleanup_main,
        ):
            self.assertEqual(provision_apps.main(), 0)

        install_apps.assert_called_once()
        cleanup_main.assert_not_called()
        self.assertTrue(child.closed)

    def test_provisioner_without_local_sources_skips_login_and_install(self) -> None:
        import provision_apps

        with (
            patch("provision_apps.prepare_local_app_sources", return_value={}),
            patch("provision_apps.read_env") as read_env,
            patch("provision_apps.login") as login,
            patch("provision_apps.install_apps") as install_apps,
        ):
            self.assertEqual(provision_apps.main(), 0)

        read_env.assert_not_called()
        login.assert_not_called()
        install_apps.assert_not_called()

    def test_provisioner_local_source_set_contains_only_guuu(self) -> None:
        self.assertEqual(
            {source["app_id"] for source in LOCAL_APP_SOURCES.values()},
            {"guuumediacenter"},
        )

    def test_cli_parser_rejects_extra_confirmation_flags_as_invalid_arguments(self) -> None:
        with self.assertRaises(SystemExit):
            removal_main(["--delete"])

    def test_long_listing_parser_distinguishes_directories_files_and_bad_output(self) -> None:
        output = (
            "drw  123456789  2026-12-16 08:15  media-app/\n"
            "-rw  123456789  2026-12-16 08:16  readme.txt\n"
        )

        self.assertEqual(
            parse_long_listing(output),
            [
                RemoteEntry("media-app", True),
                RemoteEntry("readme.txt", False),
            ],
        )
        with self.assertRaisesRegex(RemovalError, "Nom direct sous `.apps` mal formé"):
            parse_long_listing("drw  123456789  2026-12-16 08:15  bad.name/\n")
        with self.assertRaisesRegex(RemovalError, "Format `ls -l` Peergos inattendu"):
            parse_long_listing("unexpected output\n")

    def test_real_cli_terminal_envelope_yields_exactly_the_20_app_ids(self) -> None:
        child = FakeChildProcess()
        client = PeergosCliRemovalClient(child)
        raw_output = build_actual_cli_listing()

        with patch("remove_third_party_apps.run_command", return_value=raw_output) as command:
            entries = client.list_directory("/peerguuu/.apps")

        command.assert_called_once_with(child, "ls -l /peerguuu/.apps", timeout=120)
        self.assertEqual(
            entries,
            [RemoteEntry(app_id, True) for app_id in EXPECTED_INSTALLED_THIRD_PARTY_IDS],
        )

    def test_real_cli_terminal_envelope_still_rejects_an_unknown_listing_line(self) -> None:
        client = PeergosCliRemovalClient(FakeChildProcess())
        raw_output = build_actual_cli_listing(extra_rows=("unexpected listing row",))

        with patch("remove_third_party_apps.run_command", return_value=raw_output):
            with self.assertRaisesRegex(RemovalError, "Format `ls -l` Peergos inattendu"):
                client.list_directory("/peerguuu/.apps")

    def test_real_cli_terminal_envelope_rejects_an_unexpected_echo_or_prompt(self) -> None:
        client = PeergosCliRemovalClient(FakeChildProcess())
        invalid_envelopes = (
            build_actual_cli_listing(echo="ls /peerguuu/.apps"),
            build_actual_cli_listing(prompt="\x1b[31;40mother-user\x1b[0m"),
        )

        for raw_output in invalid_envelopes:
            with self.subTest(raw_output=raw_output[:40]), patch(
                "remove_third_party_apps.run_command", return_value=raw_output
            ):
                with self.assertRaises(RemovalError):
                    client.list_directory("/peerguuu/.apps")


if __name__ == "__main__":
    unittest.main()
