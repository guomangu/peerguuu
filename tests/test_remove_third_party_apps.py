"""Safe tests for the explicit Peergos app cleanup command.

Every client in this module is an in-memory fake. No Peergos account, service,
or network connection is used.
"""

from __future__ import annotations

import contextlib
import io
import sys
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest.mock import patch


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from provision_apps import LOCAL_APP_SOURCES, ProvisionError  # noqa: E402
from remove_third_party_apps import (  # noqa: E402
    RemoteEntry,
    RemovalError,
    PeergosCliRemovalClient,
    SnapshotEntry,
    apply_third_party_app_removal,
    inventory_removable_app_dirs,
    main as removal_main,
    parse_long_listing,
    preview_third_party_app_removal,
    snapshot_app_tree,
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


class FakePtyProcess:
    """The first response wait fails before the simulated rm confirmation."""

    def __init__(self) -> None:
        self.commands: list[str] = []
        self.closed = False

    def sendline(self, value: str) -> None:
        self.commands.append(value)

    def expect_any(self, _patterns: list[object], timeout: int = 120) -> tuple[int, object, str]:
        raise ProvisionError("simulated Peergos prompt read failure")

    def expect(self, _pattern: object, timeout: int = 120) -> str:
        raise ProvisionError("simulated Peergos prompt read failure")

    def close(self) -> None:
        self.closed = True


class SessionAwareFakeRemovalClient:
    """A session becomes unusable immediately after its simulated recursive rm."""

    def __init__(self, factory: "FakeRemovalSessionFactory", session_id: int) -> None:
        self.factory = factory
        self.session_id = session_id
        self.alive = True
        self.closed = False
        self.pty = FakePtyProcess()

    def list_directory(self, path: str) -> list[RemoteEntry] | None:
        if not self.alive:
            self.factory.events.append(("dead-list", self.session_id, path))
            raise AssertionError("a dead Peergos session was used for listing")
        if path == self.factory.root and self.session_id in self.factory.fail_verify_sessions:
            self.factory.events.append(("verify-failed", self.session_id, path))
            raise RemovalError("simulated fresh-session verification failure")

        if path == self.factory.root:
            entries = [
                self.factory.trees[app_id]["."]
                for app_id in sorted(self.factory.apps)
                if app_id in self.factory.trees
            ]
        else:
            relative_to_apps = path[len(self.factory.root) + 1 :]
            app_id, separator, child_path = relative_to_apps.partition("/")
            tree = self.factory.trees.get(app_id)
            relative_parent = child_path if separator else "."
            if tree is None or relative_parent not in tree:
                entries = None
            else:
                entries = []
                for relative_path, entry in tree.items():
                    if relative_path in {".", relative_parent}:
                        continue
                    parent_path = relative_path.rpartition("/")[0] or "."
                    if parent_path == relative_parent:
                        entries.append(entry)
                entries.sort(key=lambda entry: entry.name)
        names = None if entries is None else tuple(entry.name for entry in entries)
        self.factory.events.append(("list", self.session_id, path, names))
        return None if entries is None else list(entries)

    def remove_directory_recursively(self, path: str) -> None:
        if not self.alive:
            raise AssertionError("a dead Peergos session was used for removal")
        if not path.startswith(self.factory.root + "/"):
            raise AssertionError(f"removal escaped .apps: {path}")
        app_id = path.rsplit("/", 1)[-1]
        self.factory.attempted_paths.append(path)
        if self.factory.fail_rm_prompt:
            PeergosCliRemovalClient(self.pty).remove_directory_recursively(path)
        self.factory.events.append(("remove", self.session_id, app_id, path))
        self.factory.deleted_paths.append(path)
        if app_id in self.factory.leave_empty_after_remove:
            root_node = self.factory.trees[app_id]["."]
            self.factory.trees[app_id] = {".": root_node}
        elif app_id not in self.factory.keep_after_remove:
            self.factory.drop_app(app_id)
        mutation = self.factory.after_remove.get(app_id)
        if mutation is not None:
            mutation(self.factory)
        self.alive = False
        self.factory.events.append(("killed", self.session_id))

    def close(self) -> None:
        if not self.closed:
            self.closed = True
            self.alive = False
            self.pty.close()
            self.factory.events.append(("close", self.session_id))


class FakeRemovalSessionFactory:
    """Creates fresh client sessions over shared in-memory remote state."""

    def __init__(
        self,
        app_ids: list[str],
        *,
        fail_open_attempt: int | None = None,
        fail_verify_sessions: set[int] | None = None,
        keep_after_remove: set[str] | None = None,
        leave_empty_after_remove: set[str] | None = None,
        fail_rm_prompt: bool = False,
        after_remove: dict[str, Callable[["FakeRemovalSessionFactory"], None]] | None = None,
    ) -> None:
        self.username = "test-user"
        self.root = f"/{self.username}/.apps"
        self.apps = set(app_ids) | {
            source["app_id"] for source in LOCAL_APP_SOURCES.values()
        }
        self.trees = {app_id: self._make_app_tree(app_id) for app_id in self.apps}
        self.fail_open_attempt = fail_open_attempt
        self.fail_verify_sessions = fail_verify_sessions or set()
        self.keep_after_remove = keep_after_remove or set()
        self.leave_empty_after_remove = leave_empty_after_remove or set()
        self.fail_rm_prompt = fail_rm_prompt
        self.after_remove = after_remove or {}
        self.open_attempts = 0
        self.events: list[tuple] = []
        self.sessions: list[SessionAwareFakeRemovalClient] = []
        self.deleted_paths: list[str] = []
        self.attempted_paths: list[str] = []

    @staticmethod
    def _make_app_tree(app_id: str) -> dict[str, RemoteEntry]:
        modified = "2026-12-16 02:50"
        return {
            ".": RemoteEntry(app_id, True, "4096", modified),
            "assets": RemoteEntry("assets", True, "4096", modified),
            "assets/index.html": RemoteEntry("index.html", False, "1024", modified),
            "assets/Movie Poster.jpg": RemoteEntry("Movie Poster.jpg", False, "812", modified),
            "peergos-app.json": RemoteEntry("peergos-app.json", False, "128", modified),
        }

    def add_app(self, app_id: str) -> None:
        self.apps.add(app_id)
        self.trees[app_id] = self._make_app_tree(app_id)

    def drop_app(self, app_id: str) -> None:
        self.apps.discard(app_id)
        self.trees.pop(app_id, None)

    def __call__(self) -> SessionAwareFakeRemovalClient:
        self.open_attempts += 1
        session_id = self.open_attempts - 1
        if self.open_attempts == self.fail_open_attempt:
            self.events.append(("open-failed", session_id))
            raise RemovalError("simulated session reopen failure")
        session = SessionAwareFakeRemovalClient(self, session_id)
        self.sessions.append(session)
        self.events.append(("open", session_id))
        return session


class FakeChildProcess:
    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        self.closed = True


def build_client(app_ids: list[str] | None = None) -> FakeRemovalClient:
    return FakeRemovalClient("test-user", app_ids)


def capture_snapshots(
    client: SessionAwareFakeRemovalClient,
    app_ids: list[str],
) -> dict[str, tuple[SnapshotEntry, ...]]:
    return {
        app_id: snapshot_app_tree(client, "test-user", app_id)
        for app_id in app_ids
    }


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
        sessions = FakeRemovalSessionFactory(requested_apps)
        client = sessions()
        snapshots = capture_snapshots(client, expected)

        removed = apply_third_party_app_removal(
            client,
            "test-user",
            expected,
            session_factory=sessions,
            expected_snapshots=snapshots,
        )

        self.assertEqual(removed, expected)
        self.assertEqual(
            sessions.deleted_paths,
            [f"/test-user/.apps/{app_id}" for app_id in expected],
        )
        remaining_ids = sessions.apps
        self.assertTrue(
            {source["app_id"] for source in LOCAL_APP_SOURCES.values()} <= remaining_ids
        )
        self.assertEqual(sessions.open_attempts, len(expected) + 1)
        self.assertEqual(
            [event[1] for event in sessions.events if event[0] == "open"],
            list(range(len(expected) + 1)),
        )
        remove_events = [event for event in sessions.events if event[0] == "remove"]
        self.assertEqual(
            [(event[1], event[2]) for event in remove_events],
            list(enumerate(expected)),
        )
        self.assertFalse(any(event[0] == "dead-list" for event in sessions.events))
        for index, app_id in enumerate(expected):
            fresh_root_reads = [
                event
                for event in sessions.events
                if event[0] == "list"
                and event[1] == index + 1
                and event[2] == sessions.root
                and app_id not in event[3]
            ]
            self.assertTrue(fresh_root_reads, f"{app_id} must be verified from a fresh session")
            removal_event_index = sessions.events.index(
                ("remove", index, app_id, f"/test-user/.apps/{app_id}")
            )
            open_event_index = sessions.events.index(("open", index + 1))
            verification_event_index = sessions.events.index(fresh_root_reads[0])
            self.assertLess(removal_event_index, open_event_index)
            self.assertLess(open_event_index, verification_event_index)
            if index + 1 < len(expected):
                next_app_id = expected[index + 1]
                next_removal_event_index = sessions.events.index(
                    ("remove", index + 1, next_app_id, f"/test-user/.apps/{next_app_id}")
                )
                self.assertLess(verification_event_index, next_removal_event_index)

    def test_apply_stops_after_session_reopen_failure_before_next_delete(self) -> None:
        sessions = FakeRemovalSessionFactory(["album", "chat"], fail_open_attempt=2)
        client = sessions()
        snapshots = capture_snapshots(client, ["album", "chat"])

        with self.assertRaisesRegex(RemovalError, "Impossible de rouvrir"):
            apply_third_party_app_removal(
                client,
                "test-user",
                ["album", "chat"],
                session_factory=sessions,
                expected_snapshots=snapshots,
            )

        self.assertEqual(sessions.deleted_paths, ["/test-user/.apps/album"])
        self.assertEqual(
            [event for event in sessions.events if event[0] == "remove"],
            [("remove", 0, "album", "/test-user/.apps/album")],
        )
        self.assertEqual(sessions.open_attempts, 2)
        self.assertFalse(any(event[0] == "dead-list" for event in sessions.events))

    def test_apply_stops_after_login_failure_on_session_reopen(self) -> None:
        sessions = FakeRemovalSessionFactory(["album", "chat"])
        login_calls = 0

        def fake_login(_values: dict[str, str]) -> FakeChildProcess:
            nonlocal login_calls
            login_calls += 1
            if login_calls == 2:
                raise ProvisionError("simulated login failure")
            return FakeChildProcess()

        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            status = removal_main(
                ["--apply"],
                client_factory=lambda _child: sessions(),
                env_reader=lambda: {"PEERGOS_ADMIN_USERNAME": "test-user"},
                login_fn=fake_login,
                input_fn=lambda _prompt: "DELETE",
            )

        self.assertEqual(status, 1)
        self.assertEqual(login_calls, 2)
        self.assertEqual(sessions.deleted_paths, ["/test-user/.apps/album"])
        self.assertFalse(any(event[0] == "dead-list" for event in sessions.events))
        self.assertNotIn("Traceback", stderr.getvalue())
        self.assertNotIn("chat", [event[2] for event in sessions.events if event[0] == "remove"])

    def test_rm_prompt_read_failure_sends_no_confirmation_and_stops(self) -> None:
        sessions = FakeRemovalSessionFactory(["album", "chat"], fail_rm_prompt=True)
        stdout = io.StringIO()
        stderr = io.StringIO()

        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            status = removal_main(
                ["--apply"],
                session_factory=sessions,
                env_reader=lambda: {"PEERGOS_ADMIN_USERNAME": "test-user"},
                input_fn=lambda _prompt: "DELETE",
            )

        self.assertEqual(status, 1)
        self.assertEqual(sessions.attempted_paths, ["/test-user/.apps/album"])
        self.assertEqual(sessions.deleted_paths, [])
        self.assertEqual(sessions.open_attempts, 1)
        self.assertEqual(sessions.sessions[0].pty.commands, ["rm /test-user/.apps/album"])
        self.assertNotIn("Traceback", stderr.getvalue())


    def test_eof_at_delete_confirmation_cancels_without_mutation_or_traceback(self) -> None:
        sessions = FakeRemovalSessionFactory(["album", "chat"])
        stdout = io.StringIO()
        stderr = io.StringIO()

        def end_input(_prompt: str) -> str:
            raise EOFError

        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            status = removal_main(
                ["--apply"],
                session_factory=sessions,
                env_reader=lambda: {"PEERGOS_ADMIN_USERNAME": "test-user"},
                input_fn=end_input,
            )

        self.assertEqual(status, 0)
        self.assertEqual(sessions.deleted_paths, [])
        self.assertIn("Entrée fermée; aucune suppression exécutée.", stdout.getvalue())
        self.assertNotIn("Traceback", stderr.getvalue())
        self.assertNotIn("Nettoyage Peergos interrompu", stderr.getvalue())
        self.assertTrue(sessions.sessions[0].closed)

    def test_apply_stops_if_deleted_app_still_exists_after_reconnect(self) -> None:
        sessions = FakeRemovalSessionFactory(["album", "chat"], keep_after_remove={"album"})
        client = sessions()
        snapshots = capture_snapshots(client, ["album", "chat"])

        with self.assertRaisesRegex(RemovalError, "entrée `.apps/album` est encore présente"):
            apply_third_party_app_removal(
                client,
                "test-user",
                ["album", "chat"],
                session_factory=sessions,
                expected_snapshots=snapshots,
            )

        self.assertEqual(sessions.deleted_paths, ["/test-user/.apps/album"])
        self.assertEqual(sessions.open_attempts, 2)
        self.assertIn(
            ("list", 1, sessions.root, ("album", "chat", "guuumediacenter")),
            sessions.events,
        )
        self.assertFalse(any(event[0] == "dead-list" for event in sessions.events))

    def test_apply_stops_after_fresh_verification_listing_error(self) -> None:
        sessions = FakeRemovalSessionFactory(["album", "chat"], fail_verify_sessions={1})
        client = sessions()
        snapshots = capture_snapshots(client, ["album", "chat"])

        with self.assertRaisesRegex(RemovalError, "simulated fresh-session verification failure"):
            apply_third_party_app_removal(
                client,
                "test-user",
                ["album", "chat"],
                session_factory=sessions,
                expected_snapshots=snapshots,
            )

        self.assertEqual(sessions.deleted_paths, ["/test-user/.apps/album"])
        self.assertEqual(sessions.open_attempts, 2)
        self.assertFalse(any(event[0] == "dead-list" for event in sessions.events))

    def test_apply_revalidates_remaining_batch_before_the_next_delete(self) -> None:
        def inject_unplanned_app(sessions: FakeRemovalSessionFactory) -> None:
            sessions.add_app("unexpected-app")

        sessions = FakeRemovalSessionFactory(
            ["album", "chat"],
            after_remove={"album": inject_unplanned_app},
        )
        client = sessions()
        snapshots = capture_snapshots(client, ["album", "chat"])

        with self.assertRaisesRegex(RemovalError, "ne correspond plus au lot prévisualisé"):
            apply_third_party_app_removal(
                client,
                "test-user",
                ["album", "chat"],
                session_factory=sessions,
                expected_snapshots=snapshots,
            )

        self.assertEqual(sessions.deleted_paths, ["/test-user/.apps/album"])
        self.assertIn("chat", sessions.apps)
        self.assertIn("unexpected-app", sessions.apps)
        self.assertEqual(sessions.open_attempts, 2)
        self.assertFalse(any(event[0] == "dead-list" for event in sessions.events))

    def test_apply_stops_if_a_planned_remaining_app_disappears_between_steps(self) -> None:
        def remove_next_app(sessions: FakeRemovalSessionFactory) -> None:
            sessions.drop_app("chat")

        sessions = FakeRemovalSessionFactory(
            ["album", "chat"],
            after_remove={"album": remove_next_app},
        )
        client = sessions()
        snapshots = capture_snapshots(client, ["album", "chat"])

        with self.assertRaisesRegex(RemovalError, "ne correspond plus au lot prévisualisé"):
            apply_third_party_app_removal(
                client,
                "test-user",
                ["album", "chat"],
                session_factory=sessions,
                expected_snapshots=snapshots,
            )

        self.assertEqual(sessions.deleted_paths, ["/test-user/.apps/album"])
        self.assertNotIn("chat", sessions.apps)
        self.assertEqual(sessions.open_attempts, 2)
        self.assertFalse(any(event[0] == "dead-list" for event in sessions.events))

    def test_apply_detects_recursive_snapshot_node_changes(self) -> None:
        changes = (
            ("size", "2048"),
            ("modified", "2026-12-16 02:51"),
            ("name", "renamed.html"),
            ("type", "directory"),
        )
        for field, new_value in changes:
            with self.subTest(field=field):
                def mutate_next_app(sessions: FakeRemovalSessionFactory) -> None:
                    node = sessions.trees["chat"]["assets/index.html"]
                    tree = sessions.trees["chat"]
                    if field == "name":
                        del tree["assets/index.html"]
                        tree[f"assets/{new_value}"] = RemoteEntry(
                            new_value,
                            False,
                            node.size,
                            node.modified,
                        )
                    else:
                        tree["assets/index.html"] = RemoteEntry(
                            node.name,
                            new_value == "directory" if field == "type" else node.is_directory,
                            new_value if field == "size" else node.size,
                            new_value if field == "modified" else node.modified,
                        )

                sessions = FakeRemovalSessionFactory(
                    ["album", "chat"],
                    after_remove={"album": mutate_next_app},
                )
                client = sessions()
                snapshots = capture_snapshots(client, ["album", "chat"])

                with self.assertRaisesRegex(RemovalError, "snapshot de chat a changé"):
                    apply_third_party_app_removal(
                        client,
                        "test-user",
                        ["album", "chat"],
                        session_factory=sessions,
                        expected_snapshots=snapshots,
                    )

                baseline_node = next(
                    entry
                    for entry in snapshots["chat"]
                    if entry.relative_path == "assets/index.html"
                )
                tree = sessions.trees["chat"]
                if field == "name":
                    self.assertNotIn("assets/index.html", tree)
                    self.assertIn("assets/renamed.html", tree)
                else:
                    changed_node = tree["assets/index.html"]
                    self.assertEqual(changed_node.name, baseline_node.relative_path.rsplit("/", 1)[-1])
                    if field == "type":
                        self.assertTrue(changed_node.is_directory)
                    elif field == "size":
                        self.assertFalse(changed_node.is_directory)
                        self.assertNotEqual(changed_node.size, baseline_node.size)
                    elif field == "modified":
                        self.assertFalse(changed_node.is_directory)
                        self.assertNotEqual(changed_node.modified, baseline_node.modified)
                self.assertEqual(sessions.deleted_paths, ["/test-user/.apps/album"])
                self.assertIn("chat", sessions.apps)

    def test_apply_rejects_a_target_directory_left_empty_after_rm(self) -> None:
        sessions = FakeRemovalSessionFactory(
            ["album", "chat"],
            leave_empty_after_remove={"album"},
        )
        client = sessions()
        snapshots = capture_snapshots(client, ["album", "chat"])

        with self.assertRaisesRegex(RemovalError, "entrée `.apps/album` est encore présente"):
            apply_third_party_app_removal(
                client,
                "test-user",
                ["album", "chat"],
                session_factory=sessions,
                expected_snapshots=snapshots,
            )

        self.assertEqual(sessions.deleted_paths, ["/test-user/.apps/album"])
        self.assertEqual(set(sessions.trees["album"]), {"."})
        self.assertIn("chat", sessions.apps)
        fresh_client = sessions()
        self.assertEqual(inventory_removable_app_dirs(fresh_client, "test-user"), ["chat"])
        fresh_client.close()
        self.assertFalse(any(event[0] == "dead-list" for event in sessions.events))

    def test_snapshot_captures_spaced_file_name_without_using_it_as_a_path(self) -> None:
        sessions = FakeRemovalSessionFactory(["album"])
        client = sessions()

        snapshot = snapshot_app_tree(client, "test-user", "album")

        poster = next(entry for entry in snapshot if entry.relative_path == "assets/Movie Poster.jpg")
        self.assertFalse(poster.is_directory)
        self.assertEqual(poster.size, "812")
        self.assertEqual(poster.modified, "2026-12-16 02:50")
        self.assertFalse(any("Movie Poster.jpg" in event[2] for event in sessions.events if event[0] == "list"))

    def test_snapshot_fails_closed_for_an_unsafe_directory_component(self) -> None:
        sessions = FakeRemovalSessionFactory(["album"])
        sessions.trees["album"]["assets/bad folder"] = RemoteEntry(
            "bad folder",
            True,
            "4096",
            "2026-12-16 02:50",
        )
        client = sessions()

        with self.assertRaises(RemovalError):
            snapshot_app_tree(client, "test-user", "album")

    def test_apply_refuses_a_stale_preview_without_deleting_anything(self) -> None:
        client = build_client(["album", "chat"])
        stale_preview = preview_third_party_app_removal(client, "test-user")
        snapshots = {
            app_id: snapshot_app_tree(client, "test-user", app_id)
            for app_id in stale_preview
        }
        client.entries[client.root] = [
            entry for entry in client.entries[client.root] if entry.name != "chat"
        ]
        del client.entries[f"{client.root}/chat"]

        with self.assertRaisesRegex(RemovalError, "inventaire a changé"):
            apply_third_party_app_removal(
                client,
                "test-user",
                stale_preview,
                session_factory=lambda: client,
                expected_snapshots=snapshots,
            )

        self.assertEqual(client.removed_paths, [])

    def test_apply_rejects_malformed_or_unordered_targets_before_mutation(self) -> None:
        client = build_client(["album"])

        with self.assertRaises(RemovalError):
            apply_third_party_app_removal(
                client,
                "test-user",
                ["../outside"],
                session_factory=lambda: client,
                expected_snapshots={},
            )
        with self.assertRaisesRegex(RemovalError, "triée"):
            apply_third_party_app_removal(
                client,
                "test-user",
                ["chat", "album"],
                session_factory=lambda: client,
                expected_snapshots={},
            )

        self.assertEqual(client.removed_paths, [])

    def test_cli_defaults_to_read_only_preview_with_full_remote_paths(self) -> None:
        sessions = FakeRemovalSessionFactory(EXPECTED_INSTALLED_THIRD_PARTY_IDS)
        output = io.StringIO()
        input_called = False

        def unexpected_input(_prompt: str) -> str:
            nonlocal input_called
            input_called = True
            self.fail("dry-run ne doit pas demander de confirmation")

        with contextlib.redirect_stdout(output):
            status = removal_main(
                [],
                session_factory=sessions,
                env_reader=lambda: {"PEERGOS_ADMIN_USERNAME": "test-user"},
                input_fn=unexpected_input,
            )

        shown_paths = [line[2:] for line in output.getvalue().splitlines() if line.startswith("- ")]
        self.assertEqual(
            shown_paths,
            [f"/test-user/.apps/{app_id}" for app_id in EXPECTED_INSTALLED_THIRD_PARTY_IDS],
        )
        self.assertEqual(status, 0)
        self.assertFalse(input_called)
        self.assertEqual(sessions.deleted_paths, [])
        self.assertEqual(sessions.open_attempts, 1)
        self.assertTrue(sessions.sessions[0].closed)

    def test_cli_requires_exact_delete_confirmation_before_fake_apply(self) -> None:
        apps = ["addressbook", "legacy-unknown-app"]
        sessions = FakeRemovalSessionFactory(apps)
        output = io.StringIO()

        with contextlib.redirect_stdout(output):
            status = removal_main(
                ["--apply"],
                session_factory=sessions,
                env_reader=lambda: {"PEERGOS_ADMIN_USERNAME": "test-user"},
                input_fn=lambda _prompt: "no",
            )

        self.assertEqual(status, 0)
        self.assertIn("aucune suppression", output.getvalue())
        self.assertEqual(sessions.deleted_paths, [])
        self.assertEqual(sessions.open_attempts, 1)

        sessions = FakeRemovalSessionFactory(apps)
        with contextlib.redirect_stdout(io.StringIO()):
            status = removal_main(
                ["--apply"],
                session_factory=sessions,
                env_reader=lambda: {"PEERGOS_ADMIN_USERNAME": "test-user"},
                input_fn=lambda _prompt: "DELETE",
            )

        self.assertEqual(status, 0)
        self.assertEqual(
            sessions.deleted_paths,
            ["/test-user/.apps/addressbook", "/test-user/.apps/legacy-unknown-app"],
        )
        self.assertEqual(sessions.open_attempts, 3)
        self.assertTrue(all(session.closed for session in sessions.sessions))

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
                RemoteEntry("media-app", True, "123456789", "2026-12-16 08:15"),
                RemoteEntry("readme.txt", False, "123456789", "2026-12-16 08:16"),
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
            [
                RemoteEntry(app_id, True, None, "2026-12-16 02:52")
                for app_id in EXPECTED_INSTALLED_THIRD_PARTY_IDS
            ],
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
