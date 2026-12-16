#!/usr/bin/env python3
"""Synchronize tracked app source files to an existing Peergos account."""

from __future__ import annotations

import json
import fcntl
import os
import pty
import re
import select
import shutil
import signal
import struct
import subprocess
import sys
import termios
import time
from pathlib import Path
from typing import Any, Callable, Pattern

from peerguuu import ROOT, SetupError, read_env, required


LOCAL_APP_SOURCES = {
    "guuu-media-center": {
        "source": "apps/guuu-media-center",
        "app_id": "guuumediacenter",
    },
}
APP_VERSION = re.compile(r"\d+\.\d+\.\d+(?:-[A-Za-z0-9][A-Za-z0-9.-]*)?\Z")
APP_PATH_PART = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z")
PROMPT = re.compile(r" > ")
GENERATED_PASSWORD = re.compile(r"Generated password:\s*([^\r\n]+)")
LOGIN_PROMPT = re.compile(r"Enter password for ['\"]?[^\r\n>]+['\"]?")
CLI_ERROR = re.compile(r"(?:Login failed:|Sign up failed:|Could not reach )")
MISSING_REMOTE = "Could not find remote specified remote path"


class ProvisionError(RuntimeError):
    pass


def selinux_is_active(
    *,
    which: Callable[[str], str | None] | None = None,
    run: Callable[..., Any] | None = None,
) -> bool:
    """Detect active SELinux without changing host or container state."""
    which = which or shutil.which
    run = run or subprocess.run
    probe = which("selinuxenabled")
    if probe:
        try:
            result = run([probe], capture_output=True, text=True, check=False)
        except (OSError, subprocess.SubprocessError):
            result = None
        if result is not None:
            if result.returncode == 0:
                return True
            if result.returncode == 1:
                return False

    probe = which("getenforce")
    if probe:
        try:
            result = run([probe], capture_output=True, text=True, check=False)
        except (OSError, subprocess.SubprocessError):
            result = None
        if result is not None and result.returncode == 0:
            mode = (result.stdout or "").strip().casefold()
            if mode in {"enforcing", "permissive"}:
                return True
            if mode == "disabled":
                return False
            raise ProvisionError("Impossible de déterminer l’état SELinux avec getenforce.")

    for enforce_path in (Path("/sys/fs/selinux/enforce"), Path("/selinux/enforce")):
        try:
            mode = enforce_path.read_text(encoding="ascii").strip()
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise ProvisionError("Impossible de déterminer l’état SELinux.") from exc
        if mode in {"0", "1"}:
            # SELinux remains active in permissive mode (enforce=0).
            return True
        raise ProvisionError("Impossible de déterminer l’état SELinux depuis selinuxfs.")
    return False


def relabel_local_app_staging(
    staging_dir: Path,
    *,
    which: Callable[[str], str | None] | None = None,
    run: Callable[..., Any] | None = None,
) -> None:
    """Label only copied package content, never a package's private data/."""
    which = which or shutil.which
    run = run or subprocess.run
    if not selinux_is_active(which=which, run=run):
        return
    chcon = which("chcon")
    if not chcon:
        raise ProvisionError("SELinux est actif, mais la commande chcon est introuvable.")

    if staging_dir.is_symlink() or not staging_dir.is_dir():
        raise ProvisionError("Le staging du paquet GUUU est invalide pour le relabel SELinux.")
    managed_paths = (
        (staging_dir / "assets", "directory"),
        (staging_dir / "peergos-app.json", "file"),
    )
    for path, kind in managed_paths:
        valid_type = path.is_dir() if kind == "directory" else path.is_file()
        if path.is_symlink() or not valid_type:
            raise ProvisionError(f"Impossible de relabelliser le paquet GUUU: {path.name} absent ou invalide.")
        try:
            result = run(
                [chcon, "-Rt", "container_file_t", str(path)],
                capture_output=True,
                text=True,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise ProvisionError(f"Échec de chcon (relabel SELinux) pour {path.name}.") from exc
        if result.returncode != 0:
            detail = ((result.stderr or result.stdout) or "").strip()
            suffix = f" ({detail})" if detail else ""
            raise ProvisionError(f"Échec de chcon (relabel SELinux) pour {path.name}{suffix}.")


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


def local_app_package_files(folder: Path) -> list[Path]:
    """Return only app assets and manifest; app-owned data is never packaged."""
    manifest = folder / "peergos-app.json"
    assets = folder / "assets"
    if folder.is_symlink() or manifest.is_symlink() or assets.is_symlink():
        raise ProvisionError("Le paquet GUUU Media Center ne peut pas contenir de liens symboliques.")
    if not manifest.is_file() or not assets.is_dir():
        raise ProvisionError("Le paquet GUUU Media Center doit contenir son manifeste et assets/.")
    entrypoint = assets / "index.html"
    if not entrypoint.is_file() or entrypoint.is_symlink():
        raise ProvisionError("Le paquet GUUU Media Center doit fournir assets/index.html.")

    files: list[Path] = []
    for path in sorted(assets.rglob("*")):
        if path.is_symlink():
            raise ProvisionError("Le paquet GUUU Media Center ne peut pas contenir de liens symboliques.")
        if not path.is_file():
            continue
        relative = path.relative_to(folder)
        if any(not APP_PATH_PART.fullmatch(part) for part in relative.parts):
            raise ProvisionError("Le paquet GUUU Media Center contient un chemin non pris en charge.")
        files.append(path)
    files.append(manifest)
    return files


def local_app_manifest(folder_name: str, folder: Path) -> tuple[str, str]:
    """Validate the managed package identity and return its app id and version."""
    try:
        props = json.loads((folder / "peergos-app.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise ProvisionError("Le manifeste GUUU Media Center est absent ou invalide.") from None
    app_id = app_id_from_manifest(folder)
    expected_id = LOCAL_APP_SOURCES[folder_name]["app_id"]
    if app_id != expected_id:
        raise ProvisionError("L’identifiant du manifeste GUUU Media Center ne correspond pas au paquet.")
    version = props.get("version")
    if not isinstance(version, str) or not APP_VERSION.fullmatch(version):
        raise ProvisionError("La version du manifeste GUUU Media Center est invalide.")
    if props.get("launchable") is not True:
        raise ProvisionError("Le manifeste GUUU Media Center doit autoriser son lancement depuis le Launcher.")
    return app_id, version


def prepare_local_app_sources() -> dict[str, tuple[str, list[str]]]:
    """Mirror tracked local apps to the ignored container context without data/."""
    available = [
        (folder_name, ROOT / config["source"])
        for folder_name, config in LOCAL_APP_SOURCES.items()
        if (ROOT / config["source"]).exists()
    ]
    if not available:
        return {}
    community_dir = ROOT / "peergos-apps"
    if community_dir.is_symlink():
        raise ProvisionError("Le répertoire des applications communautaires est invalide.")
    community_dir.mkdir(parents=True, exist_ok=True)
    import_dir = community_dir / "import"
    if import_dir.is_symlink() or (import_dir.exists() and not import_dir.is_dir()):
        raise ProvisionError("Le répertoire d’import communautaire est invalide.")
    import_dir.mkdir(parents=True, exist_ok=True)
    prepared: dict[str, tuple[str, list[str]]] = {}
    staged_packages: list[Path] = []
    for folder_name, source in available:
        if source.is_symlink() or not source.is_dir():
            raise ProvisionError(f"Source locale invalide: {folder_name}.")
        files = local_app_package_files(source)
        app_id, version = local_app_manifest(folder_name, source)
        if app_id != LOCAL_APP_SOURCES[folder_name]["app_id"]:
            raise ProvisionError(f"Identifiant d’application inattendu: {folder_name}.")

        destination = community_dir / folder_name
        if destination.is_symlink():
            raise ProvisionError(f"Destination locale invalide: {folder_name}.")
        destination.mkdir(parents=True, exist_ok=True)
        copied: list[str] = []
        for source_file in files:
            relative = source_file.relative_to(source)
            target = destination / relative
            current = destination
            for part in relative.parts[:-1]:
                current = current / part
                if current.is_symlink():
                    raise ProvisionError(f"Destination locale invalide: {folder_name}.")
            if target.is_symlink():
                raise ProvisionError(f"Destination locale invalide: {folder_name}.")
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source_file, target)
            copied.append(relative.as_posix())
        import_link = import_dir / app_id
        expected_link = Path("..") / folder_name
        if import_link.is_symlink():
            if os.readlink(import_link) != expected_link.as_posix():
                raise ProvisionError(f"Le lien d’import local est inattendu: {folder_name}.")
        elif import_link.exists():
            raise ProvisionError(f"La destination d’import existe déjà: {folder_name}.")
        else:
            import_link.symlink_to(expected_link, target_is_directory=True)
        prepared[folder_name] = (version, copied)
        staged_packages.append(destination)
    for staging_dir in staged_packages:
        relabel_local_app_staging(staging_dir)
    return prepared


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


def remote_manifest_version(child: PtyProcess, manifest_path: str) -> str | None:
    output = run_command(child, f"cat {manifest_path}", timeout=120)
    match = re.search(r'"version"\s*:\s*"([^"\r\n]+)"', output)
    return match.group(1) if match else None


def ensure_remote_app_parent(child: PtyProcess, dest: str, relative: Path) -> None:
    current = dest
    for part in relative.parts[:-1]:
        current = f"{current}/{part}"
        if remote_exists(child, current):
            continue
        result = run_command(child, f"mkdir {current}", timeout=120)
        if "Failed" in result and not remote_exists(child, current):
            raise ProvisionError("Impossible de préparer un dossier de ressources GUUU Media Center.")


def sync_local_app(child: PtyProcess, folder: Path, folder_name: str, dest: str) -> None:
    """Update tracked package assets in place without touching Peergos app data/."""
    _, expected_version = local_app_manifest(folder_name, folder)
    if remote_manifest_version(child, f"{dest}/peergos-app.json") == expected_version:
        print(f"Sources déjà synchronisées: {folder_name} ({expected_version}).", flush=True)
        return

    for local_path in local_app_package_files(folder):
        relative = local_path.relative_to(folder)
        ensure_remote_app_parent(child, dest, relative)
        source = f"/opt/peergos/community-apps/{folder_name}/{relative.as_posix()}"
        target = f"{dest}/{relative.as_posix()}"
        output = run_command(child, f"put {source} {target}", timeout=900)
        if "Successfully uploaded" not in output:
            raise ProvisionError(f"Impossible de mettre à jour {folder_name}.")
    if remote_manifest_version(child, f"{dest}/peergos-app.json") != expected_version:
        raise ProvisionError(f"La version mise à jour de {folder_name} n'a pas été confirmée.")
    print(f"Sources synchronisées: {folder_name} ({expected_version}).", flush=True)


def app_id_from_manifest(folder: Path) -> str:
    manifest_path = folder / "peergos-app.json"
    if not manifest_path.is_file():
        raise ProvisionError(f"Manifeste absent: {folder.name}.")
    try:
        props = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise ProvisionError(f"Manifeste invalide: {folder.name}.") from None
    if not isinstance(props, dict):
        raise ProvisionError(f"Manifeste invalide: {folder.name}.")
    raw_name = props.get("name")
    if raw_name is not None and not isinstance(raw_name, str):
        raise ProvisionError(f"Nom d'application Peergos invalide: {folder.name}.")
    display_name = props.get("displayName", "")
    if not isinstance(display_name, str):
        raise ProvisionError(f"Nom d'application Peergos invalide: {folder.name}.")
    name = raw_name or re.sub(r"\s+", "", display_name).lower().strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", name):
        raise ProvisionError(f"Nom d'application Peergos invalide: {folder.name}.")
    return name


def sync_apps(
    values: dict[str, str],
    child: PtyProcess,
    prepared_local_apps: dict[str, tuple[str, list[str]]],
) -> None:
    """Sync package sources under Peergos .apps without registering a Launcher app."""
    if not prepared_local_apps:
        return
    username = required(values, "PEERGOS_ADMIN_USERNAME")
    staging_dir = ROOT / "peergos-apps"
    apps_root = f"/{username}/.apps"
    if not remote_exists(child, apps_root):
        output = run_command(child, f"mkdir {apps_root}", timeout=120)
        if "Failed" in output or not remote_exists(child, apps_root):
            raise ProvisionError("Impossible de préparer le dossier privé des applications.")

    for folder_name in prepared_local_apps:
        folder = staging_dir / folder_name
        if not folder.is_dir():
            raise ProvisionError(f"Paquet GUUU local manquant: {folder_name}.")
        app_id, version = local_app_manifest(folder_name, folder)
        dest = f"{apps_root}/{app_id}"
        if remote_exists(child, dest):
            sync_local_app(child, folder, folder_name, dest)
            continue

        source = f"/opt/peergos/community-apps/import/{app_id}"
        output = run_command(child, f"put --skip-existing {source} {apps_root}", timeout=1800)
        if "Failed to execute put" in output or "Successfully uploaded" not in output:
            raise ProvisionError("Échec de la synchronisation des sources GUUU Media Center.")
        if not remote_exists(child, f"{dest}/data"):
            result = run_command(child, f"mkdir {dest}/data", timeout=120)
            if "Failed" in result and not remote_exists(child, f"{dest}/data"):
                raise ProvisionError("Impossible de préparer les données privées de GUUU Media Center.")
        if remote_manifest_version(child, f"{dest}/peergos-app.json") != version:
            raise ProvisionError("La version synchronisée de GUUU Media Center n’a pas été confirmée.")
        print(f"Sources synchronisées: {folder_name} ({app_id}, {version}).", flush=True)


def main() -> int:
    try:
        local_apps = prepare_local_app_sources()
        if not local_apps:
            print("Aucune source locale à provisionner.", flush=True)
            return 0
        values = read_env()
        child = login(values)
        try:
            sync_apps(values, child, local_apps)
        finally:
            child.close()
        return 0
    except (SetupError, ProvisionError, OSError, subprocess.SubprocessError) as exc:
        print(f"Provisionnement Peergos incomplet: {exc}", file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
