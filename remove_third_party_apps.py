#!/usr/bin/env python3
"""One-shot, explicitly confirmed cleanup of unowned folders in Peergos .apps."""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from typing import Callable, Protocol, Sequence

from peerguuu import SetupError, read_env, required
from provision_apps import (
    LOCAL_APP_SOURCES,
    MISSING_REMOTE,
    PROMPT,
    ProvisionError,
    PtyProcess,
    login,
    run_command,
)


SAFE_USERNAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}\Z")
SAFE_APP_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z")
LONG_ENTRY = re.compile(
    r"^(?P<mode>[d-][rw-][rw-]) {2}.{9} {2}"
    r"\d{4}-\d{2}-\d{2} \d{2}:\d{2} {2}(?P<name>.+)$"
)
ANSI_ESCAPE = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|[=>])")
DELETE_DIRECTORY_PROMPT = re.compile(
    r"Delete directory and all contents of ([^\r\n]+) \(Y/N\)"
)


class RemovalError(RuntimeError):
    pass


@dataclass(frozen=True)
class RemoteEntry:
    name: str
    is_directory: bool


class RemovalClient(Protocol):
    def list_directory(self, path: str) -> list[RemoteEntry] | None:
        """List direct entries, or return None when the path does not exist."""

    def remove_directory_recursively(self, path: str) -> None:
        """Remove one directory and its contents, or raise on any ambiguity."""


def apps_root(username: str) -> str:
    if not SAFE_USERNAME.fullmatch(username):
        raise RemovalError("Nom de compte Peergos mal formé; aucun chemin n'a été utilisé.")
    return f"/{username}/.apps"


def parse_long_listing(output: str, *, validate_names: bool = True) -> list[RemoteEntry]:
    """Parse the Peergos CLI `ls -l` format (directory marker plus trailing slash)."""
    entries: list[RemoteEntry] = []
    for line in output.replace("\r", "").splitlines():
        if not line.strip():
            continue
        match = LONG_ENTRY.fullmatch(line)
        if not match:
            raise RemovalError("Format `ls -l` Peergos inattendu; arrêt sans suppression.")
        raw_name = match.group("name")
        is_directory = match.group("mode").startswith("d")
        has_directory_suffix = raw_name.endswith("/")
        if has_directory_suffix != is_directory:
            raise RemovalError("Type d'entrée `ls -l` incohérent; arrêt sans suppression.")
        name = raw_name[:-1] if has_directory_suffix else raw_name
        if not name or name in {".", ".."} or any(ord(char) < 32 or ord(char) == 127 for char in name):
            raise RemovalError("Nom d'entrée distant mal formé; arrêt sans suppression.")
        if validate_names and is_directory and not SAFE_APP_ID.fullmatch(name):
            raise RemovalError("Nom direct sous `.apps` mal formé; arrêt sans suppression.")
        entries.append(RemoteEntry(name=name, is_directory=is_directory))
    return entries


def normalize_cli_listing_output(output: str, command: str, username: str) -> str:
    """Remove only the expected PTY echo and final Peergos prompt from CLI output."""
    if not SAFE_USERNAME.fullmatch(username):
        raise RemovalError("Nom de compte Peergos mal formé; sortie CLI rejetée.")
    cleaned = ANSI_ESCAPE.sub("", output).replace("\r\n", "\n").replace("\r", "\n")
    lines = cleaned.splitlines()
    nonblank = [index for index, line in enumerate(lines) if line.strip()]
    if not nonblank:
        raise RemovalError("Sortie `ls -l` Peergos vide; arrêt sans suppression.")

    first = nonblank[0]
    if lines[first] == command:
        lines.pop(first)
    nonblank = [index for index, line in enumerate(lines) if line.strip()]
    if not nonblank:
        raise RemovalError("La sortie `ls -l` ne contient pas le prompt Peergos attendu.")

    final = nonblank[-1]
    prompt_line = re.fullmatch(rf"{re.escape(username)}@https?://\S+", lines[final].strip())
    if prompt_line is None or any(line.strip() for line in lines[final + 1 :]):
        raise RemovalError("La sortie `ls -l` ne se termine pas par le prompt Peergos attendu.")
    lines.pop(final)
    return "\n".join(line for line in lines if line.strip())


def _owned_app_ids() -> set[str]:
    owned: set[str] = set()
    for source in LOCAL_APP_SOURCES.values():
        app_id = source.get("app_id")
        if not isinstance(app_id, str) or not SAFE_APP_ID.fullmatch(app_id):
            raise RemovalError("Identifiant d'application locale mal formé; arrêt sans suppression.")
        owned.add(app_id)
    return owned


def inventory_removable_app_dirs(client: RemovalClient, username: str) -> list[str]:
    """Return unowned, non-empty direct child directories of the account .apps folder."""
    root = apps_root(username)
    entries = client.list_directory(root)
    if entries is None:
        return []

    seen: set[str] = set()
    owned = _owned_app_ids()
    removable: list[str] = []
    for entry in entries:
        if not entry.is_directory:
            continue
        if not SAFE_APP_ID.fullmatch(entry.name) or entry.name in {".", ".."}:
            raise RemovalError("Nom direct sous `.apps` mal formé; arrêt sans suppression.")
        if entry.name in seen:
            raise RemovalError("Entrées `.apps` ambiguës; arrêt sans suppression.")
        seen.add(entry.name)
        if entry.name in owned:
            continue
        contents = client.list_directory(f"{root}/{entry.name}")
        if contents is None:
            # The directory disappeared after the parent listing; it is no longer a target.
            continue
        # A file listed through `ls -l <path>` is returned as its own stat row, not as children.
        if len(contents) == 1 and not contents[0].is_directory and contents[0].name == entry.name:
            continue
        if contents:
            removable.append(entry.name)
    return sorted(removable)


def preview_third_party_app_removal(client: RemovalClient, username: str) -> list[str]:
    """Read-only inventory used by both preview and the explicit apply flow."""
    return inventory_removable_app_dirs(client, username)


def apply_third_party_app_removal(
    client: RemovalClient,
    username: str,
    app_ids: Sequence[str],
    *,
    session_factory: Callable[[], RemovalClient],
) -> list[str]:
    """Delete a fresh preview batch, reconnect after each rm, then verify its absence."""
    root = apps_root(username)
    selected = list(app_ids)
    if any(not isinstance(app_id, str) or not SAFE_APP_ID.fullmatch(app_id) for app_id in selected):
        raise RemovalError("Un identifiant ciblé est mal formé; aucune suppression lancée.")
    if len(set(selected)) != len(selected):
        raise RemovalError("La liste ciblée contient des doublons; aucune suppression lancée.")
    if selected != sorted(selected):
        raise RemovalError("La liste ciblée doit être triée comme l'aperçu; aucune suppression lancée.")

    fresh = inventory_removable_app_dirs(client, username)
    if selected != fresh:
        raise RemovalError("L'inventaire a changé depuis l'aperçu; relancez une prévisualisation.")

    current_client = client
    removed: list[str] = []
    try:
        for index, app_id in enumerate(selected):
            path = f"{root}/{app_id}"
            current_client.remove_directory_recursively(path)
            close = getattr(current_client, "close", None)
            if callable(close):
                close()
            try:
                current_client = session_factory()
            except Exception as exc:
                raise RemovalError("Impossible de rouvrir la session Peergos pour vérifier le nettoyage.") from exc

            expected_remaining = selected[index + 1 :]
            remaining = inventory_removable_app_dirs(current_client, username)
            if remaining != expected_remaining:
                raise RemovalError(
                    f"L’inventaire après suppression de {app_id} ne correspond plus au lot prévisualisé; arrêt avant la suppression suivante."
                )
            removed.append(app_id)
            print(f"Supprimé et vérifié: {app_id}", flush=True)
        return removed
    finally:
        close = getattr(current_client, "close", None)
        if callable(close):
            close()


class PeergosCliRemovalClient:
    """Adapter around the existing interactive CLI session; never uses `rm -r`."""

    def __init__(self, child: PtyProcess):
        self.child = child

    def close(self) -> None:
        self.child.close()

    def list_directory(self, path: str) -> list[RemoteEntry] | None:
        if not path.startswith("/") or any(not SAFE_APP_ID.fullmatch(part) and part != ".apps" for part in path.split("/")[1:]):
            raise RemovalError("Chemin Peergos mal formé; aucun appel CLI exécuté.")
        command = f"ls -l {path}"
        output = normalize_cli_listing_output(
            run_command(self.child, command, timeout=120),
            command,
            path.split("/", 2)[1],
        )
        if MISSING_REMOTE in output:
            return None
        strict_names = path.endswith("/.apps")
        return parse_long_listing(output, validate_names=strict_names)

    def remove_directory_recursively(self, path: str) -> None:
        if not re.fullmatch(r"/[A-Za-z0-9][A-Za-z0-9_-]{0,31}/\.apps/[A-Za-z0-9][A-Za-z0-9_-]{0,63}", path):
            raise RemovalError("Chemin de suppression Peergos mal formé; aucun appel CLI exécuté.")
        self.child.sendline(f"rm {path}")
        outcome, match, output = self.child.expect_any(
            [DELETE_DIRECTORY_PROMPT, PROMPT], timeout=120
        )
        if outcome != 0 or match.group(1) != path:
            raise RemovalError("Peergos n'a pas confirmé un dossier récursif; suppression interrompue.")
        self.child.sendline("y")
        try:
            self.child.expect(PROMPT, timeout=120)
        except ProvisionError:
            # Some Peergos CLI builds close the session after rm. A fresh ls in
            # apply_third_party_app_removal() is the authority on the result.
            if self.child.closed:
                return
            raise


def run_cleanup(
    client: RemovalClient,
    username: str,
    *,
    apply: bool,
    input_fn=input,
    session_factory: Callable[[], RemovalClient] | None = None,
) -> int:
    targets = preview_third_party_app_removal(client, username)
    print("Dossiers non possédés et non vides trouvés sous .apps:", flush=True)
    if targets:
        for app_id in targets:
            print(f"- /{username}/.apps/{app_id}", flush=True)
    else:
        print("(aucun)", flush=True)
    if not apply or not targets:
        print("Aucune suppression exécutée.", flush=True)
        return 0
    confirmation = input_fn("Pour supprimer exactement cette liste, saisissez DELETE: ")
    if confirmation != "DELETE":
        print("Confirmation absente; aucune suppression exécutée.", flush=True)
        return 0
    if session_factory is None:
        raise RemovalError("La suppression exige une factory de session Peergos injectable.")
    removed = apply_third_party_app_removal(
        client,
        username,
        targets,
        session_factory=session_factory,
    )
    print(f"Suppression vérifiée: {len(removed)} dossier(s).", flush=True)
    return 0


def main(
    argv: Sequence[str] | None = None,
    *,
    client_factory=None,
    session_factory: Callable[[], RemovalClient] | None = None,
    env_reader=None,
    login_fn=None,
    input_fn=None,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="après aperçu, demander DELETE puis supprimer les dossiers non possédés",
    )
    args = parser.parse_args(argv)
    try:
        values = (env_reader or read_env)()
        username = required(values, "PEERGOS_ADMIN_USERNAME")
        if session_factory is None:
            open_login = login_fn or login
            make_client = client_factory or PeergosCliRemovalClient

            def session_factory() -> RemovalClient:
                return make_client(open_login(values))

        client = session_factory()
        try:
            return run_cleanup(
                client,
                username,
                apply=args.apply,
                input_fn=input_fn or input,
                session_factory=session_factory,
            )
        finally:
            close = getattr(client, "close", None)
            if callable(close):
                close()
    except (SetupError, ProvisionError, RemovalError, OSError) as exc:
        print(f"Nettoyage Peergos interrompu: {exc}", file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
