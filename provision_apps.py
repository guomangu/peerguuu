#!/usr/bin/env python3
"""Import community apps missing from the already-created Peergos account."""

from __future__ import annotations

import json
import fcntl
import os
import pty
import re
import select
import signal
import struct
import subprocess
import sys
import termios
import time
from pathlib import Path
from typing import Pattern

from peerguuu import ROOT, SetupError, read_env, required


APP_FOLDERS = (
    "vlc.js", "webamp", "album", "photoroll", "img-viewer",
    "mini-photo-editor", "exiftool", "device-capture", "weboffice",
    "doc-viewer", "pandoc", "file2pdf", "ebookreader", "projectify",
    "drawio", "calculator", "forum", "chat", "email", "address-book",
    "passwords", "chess", "doom", "chat-api", "file-picker", "folder-picker",
)
PROMPT = re.compile(r" > ")
GENERATED_PASSWORD = re.compile(r"Generated password:\s*([^\r\n]+)")
LOGIN_PROMPT = re.compile(r"Enter password for ['\"]?[^\r\n>]+['\"]?")
CLI_ERROR = re.compile(r"(?:Login failed:|Sign up failed:|Could not reach )")
MISSING_REMOTE = "Could not find remote specified remote path"


class ProvisionError(RuntimeError):
    pass


class PtyProcess:
    def __init__(self, argv: list[str], env: dict[str, str]):
        self.buffer = ""
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            try:
                fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack("HHHH", 40, 200, 0, 0))
            except Exception:
                pass
            try:
                attrs = termios.tcgetattr(0)
                attrs[3] &= ~(termios.ECHO | termios.ECHONL)
                termios.tcsetattr(0, termios.TCSANOW, attrs)
            except Exception:
                pass
            child_env = os.environ.copy()
            child_env.update(env)
            child_env["TERM"] = "dumb"
            child_env["NO_COLOR"] = "1"
            os.execvpe(argv[0], argv, child_env)
        self.closed = False

    def _read(self, deadline: float) -> None:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ProvisionError("Délai dépassé pendant la communication avec Peergos.")
        ready, _, _ = select.select([self.fd], [], [], min(remaining, 1.0))
        if not ready:
            status = os.waitpid(self.pid, os.WNOHANG)
            if status[0] == self.pid:
                self.closed = True
                raise ProvisionError("La session CLI Peergos s'est terminée prématurément.")
            return
        try:
            data = os.read(self.fd, 8192)
        except OSError:
            data = b""
        if not data:
            self.closed = True
            raise ProvisionError("La session CLI Peergos s'est terminée prématurément.")
        self.buffer += data.decode("utf-8", errors="replace")
        if len(self.buffer) > 65536:
            self.buffer = self.buffer[-32768:]

    def expect_any(self, patterns: list[Pattern[str]], timeout: int = 120) -> tuple[int, re.Match[str], str]:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            matches = [(m.start(), i, m) for i, pattern in enumerate(patterns) if (m := pattern.search(self.buffer))]
            if matches:
                _, index, match = min(matches, key=lambda item: (item[0], item[1]))
                before = self.buffer[:match.start()]
                self.buffer = self.buffer[match.end():]
                return index, match, before
            self._read(deadline)
        raise ProvisionError("Délai dépassé pendant la communication avec Peergos.")

    def expect(self, pattern: Pattern[str] | str, timeout: int = 120) -> str:
        compiled = re.compile(pattern) if isinstance(pattern, str) else pattern
        _, _, before = self.expect_any([compiled], timeout)
        return before

    def sendline(self, value: str) -> None:
        if self.closed:
            raise ProvisionError("La session CLI Peergos est déjà fermée.")
        os.write(self.fd, value.encode("utf-8") + b"\n")

    def close(self) -> None:
        if not self.closed:
            try:
                os.write(self.fd, b"exit\n")
            except OSError:
                pass
            deadline = time.monotonic() + 8
            while time.monotonic() < deadline:
                try:
                    result = os.waitpid(self.pid, os.WNOHANG)
                except ChildProcessError:
                    self.closed = True
                    break
                if result[0] == self.pid:
                    self.closed = True
                    break
                time.sleep(0.1)
            if not self.closed:
                try:
                    os.kill(self.pid, signal.SIGTERM)
                    os.waitpid(self.pid, 0)
                except (OSError, ChildProcessError):
                    pass
                self.closed = True
        try:
            os.close(self.fd)
        except OSError:
            pass


def container(values: dict[str, str]) -> str:
    return required(values, "PEERGOS_CONTAINER_NAME", "peergos")


def cli_shell(values: dict[str, str], username: str) -> PtyProcess:
    args = [
        "podman", "exec", "-it", "--env", "PATH=/opt/jre/bin:/usr/bin:/bin",
        container(values), "/opt/peergos/docker-entrypoint.sh", "shell",
        "-peergos-url", "http://127.0.0.1:8000", "-username", username,
    ]
    child = PtyProcess(args, {"PATH": "/usr/bin:/bin"})
    return child


def login(values: dict[str, str]) -> PtyProcess:
    username = required(values, "PEERGOS_ADMIN_USERNAME")
    password = required(values, "PEERGOS_ADMIN_PASSWORD")
    child = cli_shell(values, username)
    choice, _, _ = child.expect_any([LOGIN_PROMPT, GENERATED_PASSWORD, CLI_ERROR, PROMPT], timeout=300)
    if choice == 0:
        child.sendline(password)
        outcome = child.expect_any([CLI_ERROR, PROMPT], timeout=180)
        if outcome[0] == 0:
            child.close()
            raise ProvisionError("La connexion Peergos du compte administrateur a échoué.")
    elif choice == 1:
        child.close()
        raise ProvisionError("Le compte administrateur n'a pas été créé.")
    elif choice == 2:
        child.close()
        raise ProvisionError("Peergos ne répond pas à la session CLI administrateur.")
    return child


def run_command(child: PtyProcess, command: str, timeout: int = 1800) -> str:
    child.sendline(command)
    return child.expect(PROMPT, timeout=timeout)


def remote_exists(child: PtyProcess, remote_path: str) -> bool:
    output = run_command(child, f"ls {remote_path}", timeout=120)
    return MISSING_REMOTE not in output


def app_id_from_manifest(folder: Path) -> str:
    manifest_path = folder / "peergos-app.json"
    if not manifest_path.is_file():
        raise ProvisionError(f"Manifeste absent: {folder.name}.")
    try:
        props = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise ProvisionError(f"Manifeste invalide: {folder.name}.") from None
    name = props.get("name") or re.sub(r"\s+", "", str(props.get("displayName", ""))).lower().strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", name):
        raise ProvisionError(f"Nom d'application Peergos invalide: {folder.name}.")
    return name


def install_apps(values: dict[str, str], child: PtyProcess) -> None:
    username = required(values, "PEERGOS_ADMIN_USERNAME")
    apps_dir = ROOT / "community-apps"
    apps_root = f"/{username}/.apps"
    if not remote_exists(child, apps_root):
        output = run_command(child, f"mkdir {apps_root}", timeout=120)
        if "Failed" in output or not remote_exists(child, apps_root):
            raise ProvisionError("Impossible de préparer le dossier privé des applications.")

    for folder_name in APP_FOLDERS:
        folder = apps_dir / folder_name
        if not folder.is_dir():
            raise ProvisionError(f"Dossier communautaire manquant: {folder_name}.")
        app_id = app_id_from_manifest(folder)
        if folder_name == "address-book":
            print("Address Book: fonctionnalité native déjà présente dans cette version.", flush=True)
            continue
        if folder_name == "chat":
            install_store_chat(values, child, username, apps_dir, app_id)
            continue
        dest = f"{apps_root}/{app_id}"
        if remote_exists(child, dest):
            print(f"Déjà présente: {folder_name} ({app_id}).", flush=True)
            continue
        source = f"/opt/peergos/community-apps/import/{app_id}"
        output = run_command(child, f"put --skip-existing {source} {apps_root}")
        if "Failed to execute put" in output or "Successfully uploaded" not in output:
            raise ProvisionError(f"Échec d'import de l'application {folder_name}.")
        if not remote_exists(child, f"{dest}/data"):
            result = run_command(child, f"mkdir {dest}/data", timeout=120)
            if "Failed" in result and not remote_exists(child, f"{dest}/data"):
                raise ProvisionError(f"Impossible de préparer les données de {folder_name}.")
        if not remote_exists(child, f"{dest}/peergos-app.json"):
            raise ProvisionError(f"Manifeste non trouvé après l'import de {folder_name}.")
        print(f"Installée: {folder_name} ({app_id}).", flush=True)


def install_store_chat(values: dict[str, str], child: PtyProcess, username: str, apps_dir: Path, app_id: str) -> None:
    apps_root = f"/{username}/.apps"
    dest = f"{apps_root}/{app_id}"
    if remote_exists(child, dest):
        print("Déjà présente: chat.", flush=True)
        return
    source = "/peergos/recommended-apps/chat"
    if not remote_exists(child, source):
        print("Chat: galerie officielle indisponible sur ce serveur; nouvel essai au prochain démarrage.", flush=True)
        return
    make_dir = subprocess.run(
        ["podman", "exec", container(values), "mkdir", "-p", "/opt/peergos/app-store"],
        capture_output=True, text=True, check=False,
    )
    if make_dir.returncode:
        raise ProvisionError("Impossible de préparer l'import depuis la galerie Peergos.")
    output = run_command(child, f"get {source} /opt/peergos/app-store", timeout=1800)
    if "Downloaded" not in output:
        raise ProvisionError("Impossible de récupérer Chat depuis la galerie officielle Peergos.")
    store_manifest = f"/opt/peergos/app-store/chat/peergos-app.json"
    manifest_result = subprocess.run(
        ["podman", "exec", container(values), "cat", store_manifest],
        capture_output=True, text=True, timeout=60, check=False,
    )
    if manifest_result.returncode:
        raise ProvisionError("Le manifeste Chat de la galerie officielle est absent.")
    try:
        props = json.loads(manifest_result.stdout)
    except json.JSONDecodeError:
        raise ProvisionError("Le manifeste Chat de la galerie officielle est invalide.") from None
    if (props.get("name") or re.sub(r"\s+", "", str(props.get("displayName", "")))).lower() != "chat":
        raise ProvisionError("La galerie Peergos n'a pas fourni le module Chat attendu.")
    output = run_command(child, f"put --skip-existing /opt/peergos/app-store/chat {apps_root}", timeout=1800)
    if "Successfully uploaded" not in output:
        raise ProvisionError("Échec de l'import de Chat depuis la galerie officielle.")
    if not remote_exists(child, f"{dest}/data"):
        run_command(child, f"mkdir {dest}/data", timeout=120)
    if not remote_exists(child, f"{dest}/peergos-app.json"):
        raise ProvisionError("Manifeste Chat introuvable après l'import.")
    print("Installée depuis la galerie officielle: chat.", flush=True)


def main() -> int:
    try:
        values = read_env()
        child = login(values)
        try:
            install_apps(values, child)
        finally:
            child.close()
        return 0
    except (SetupError, ProvisionError, OSError, subprocess.SubprocessError) as exc:
        print(f"Provisionnement Peergos incomplet: {exc}", file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
