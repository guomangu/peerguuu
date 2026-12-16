#!/usr/bin/env python3
"""Run the portable Peergos container under a user systemd service."""

from __future__ import annotations

import http.client
import ipaddress
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Mapping


ROOT = Path(__file__).resolve().parent
ENV_PATH = ROOT / ".env"
SERVICE_NAME = "peerguuu.service"
CONTAINER_DEFAULT = "peergos"
S3_ENV_TO_CONFIG = {
    "S3_BUCKET": "s3.bucket",
    "S3_REGION": "s3.region",
    "S3_ENDPOINT": "s3.region.endpoint",
    "S3_ACCESS_KEY": "s3.accessKey",
    "S3_SECRET_KEY": "s3.secretKey",
}
SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,62}$")
SAFE_CONFIG_VALUE = re.compile(r"^[A-Za-z0-9._:/+\-]+$")


class SetupError(RuntimeError):
    pass


def read_env(path: Path = ENV_PATH) -> dict[str, str]:
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError:
        raise SetupError("Impossible de lire le fichier .env local.") from None
    values: dict[str, str] = {}
    for line_number, row in enumerate(raw.splitlines(), 1):
        line = row.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = row.partition("=")
        key = key.strip()
        if not sep or not re.fullmatch(r"[A-Z][A-Z0-9_]*", key) or key in values:
            raise SetupError(f"Syntaxe .env invalide à la ligne {line_number}.")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            quote = value[0]
            value = value[1:-1]
            if quote == '"':
                value = value.replace(r"\n", "\n").replace(r"\t", "\t").replace(r'\"', '"').replace(r"\\", "\\")
        if any(ord(c) < 32 or ord(c) == 127 for c in value):
            raise SetupError(f"Caractère de contrôle dans .env à la ligne {line_number}.")
        values[key] = value
    return values


def required(values: Mapping[str, str], key: str, default: str | None = None) -> str:
    value = values.get(key, default)
    if value is None or value == "":
        raise SetupError(f"Configuration manquante: {key}.")
    return value


def project_path(values: Mapping[str, str], key: str, default: str) -> Path:
    configured = Path(values.get(key, default))
    path = configured if configured.is_absolute() else ROOT / configured
    try:
        return path.resolve(strict=False)
    except OSError:
        raise SetupError(f"Chemin invalide: {key}.") from None


def write_atomic_private(path: Path, data: str) -> None:
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    try:
        path.parent.chmod(0o700)
    except OSError:
        pass
    fd, temp_name = tempfile.mkstemp(prefix=".peergos-config-", dir=path.parent)
    temp = Path(temp_name)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
        dir_fd = os.open(path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    finally:
        try:
            temp.unlink()
        except FileNotFoundError:
            pass


def ensure_config(values: Mapping[str, str], data_dir: Path) -> Path:
    config = data_dir / "config"
    lines: list[str] = []
    seen: set[str] = set()
    if config.exists():
        if config.is_symlink() or not config.is_file():
            raise SetupError("Le fichier config Peergos n'est pas un fichier sûr.")
        try:
            old = config.read_text(encoding="utf-8")
        except OSError:
            raise SetupError("Impossible de lire la configuration Peergos existante.") from None
        for number, row in enumerate(old.splitlines(), 1):
            stripped = row.strip()
            if not stripped or stripped.startswith("#"):
                lines.append(row)
                continue
            key, sep, value = row.partition("=")
            key = key.strip()
            if not sep or not re.fullmatch(r"[A-Za-z][A-Za-z0-9._-]*", key) or key in seen:
                raise SetupError(f"Configuration Peergos invalide à la ligne {number}.")
            seen.add(key)
            if key not in S3_ENV_TO_CONFIG.values():
                lines.append(row)

    managed: list[str] = []
    for env_key, config_key in S3_ENV_TO_CONFIG.items():
        value = required(values, env_key)
        if value != value.strip() or not value.isascii() or not SAFE_CONFIG_VALUE.fullmatch(value) or "=" in value:
            raise SetupError(f"Valeur non prise en charge pour {env_key}; configuration non modifiée.")
        managed.append(f"{config_key} = {value}")
    if lines and lines[-1] != "":
        lines.append("")
    lines.extend(managed)
    write_atomic_private(config, "\n".join(lines) + "\n")
    return config


def ensure_env_permissions() -> None:
    if ENV_PATH.is_symlink() or not ENV_PATH.is_file():
        raise SetupError(".env doit être un fichier local régulier.")
    try:
        os.chmod(ENV_PATH, 0o600)
    except OSError:
        raise SetupError("Impossible de protéger les permissions de .env.") from None


def container_command(values: Mapping[str, str], data_dir: Path, app_dir: Path) -> list[str]:
    name = required(values, "PEERGOS_CONTAINER_NAME", CONTAINER_DEFAULT)
    if not SAFE_NAME.fullmatch(name):
        raise SetupError("PEERGOS_CONTAINER_NAME contient un nom invalide.")
    image = required(values, "PEERGOS_IMAGE")
    web_host = required(values, "PEERGOS_WEB_PUBLISHED_HOST", "10.8.0.4")
    api_host = required(values, "PEERGOS_API_PUBLISHED_HOST", "10.8.0.4")
    p2p_host = required(values, "PUBLIC_BIND_HOST", "0.0.0.0")
    for host_key, host in (("PEERGOS_WEB_PUBLISHED_HOST", web_host), ("PEERGOS_API_PUBLISHED_HOST", api_host), ("PUBLIC_BIND_HOST", p2p_host)):
        try:
            ipaddress.ip_address(host)
        except ValueError:
            raise SetupError(f"{host_key} doit être une adresse IP.") from None
    web_port = required(values, "PEERGOS_WEB_PUBLISHED_PORT", "8888")
    api_port = required(values, "PEERGOS_API_PUBLISHED_PORT", "3333")
    health_host = required(values, "PEERGOS_HEALTH_PUBLISHED_HOST", "127.0.0.1")
    health_port = required(values, "PEERGOS_HEALTH_PUBLISHED_PORT", "18888")
    p2p_port = required(values, "PEERGOS_P2P_PUBLISHED_PORT", "4001")
    for key, port in (("PEERGOS_WEB_PUBLISHED_PORT", web_port), ("PEERGOS_API_PUBLISHED_PORT", api_port), ("PEERGOS_HEALTH_PUBLISHED_PORT", health_port), ("PEERGOS_P2P_PUBLISHED_PORT", p2p_port)):
        if not port.isdecimal() or not 1 <= int(port) <= 65535:
            raise SetupError(f"Port invalide: {key}.")

    argv = [
        "podman", "run", "--detach", "--replace", "--pull=never", "--name", name,
        "--memory", required(values, "PEERGOS_MEMORY_LIMIT", "1536m"),
        "--cpus", required(values, "PEERGOS_CPU_LIMIT", "2.0"),
        "--volume", f"{data_dir}:/opt/peergos/data:rw,Z",
        "--volume", f"{app_dir}:/opt/peergos/community-apps:ro,Z",
        "--publish", f"{web_host}:{web_port}:8000/tcp",
        "--publish", f"{api_host}:{api_port}:8000/tcp",
        "--publish", f"{health_host}:{health_port}:8000/tcp",
        "--publish", f"{p2p_host}:{p2p_port}:4001/tcp",
        "--env", "PEERGOS_PATH=/opt/peergos/data",
    ]
    java_options = values.get("JAVA_TOOL_OPTIONS", "")
    if java_options:
        argv.extend(["--env", f"JAVA_TOOL_OPTIONS={java_options}"])
    argv.append(image)
    argv.extend([
        "daemon", "-listen-host", "0.0.0.0", "-port", "8000",
        "-generate-token", "false",
        "-public-domain", required(values, "PEERGOS_DOMAIN"),
        "-public-server", "true", "-use-s3", "true",
        "-authed-s3-reads", values.get("PEERGOS_AUTHED_S3_READS", "false"),
        "-direct-s3-writes", values.get("PEERGOS_DIRECT_S3_WRITES", "false"),
        "-max-users", required(values, "PEERGOS_MAX_USERS", "5"),
        "-default-quota", required(values, "PEERGOS_DEFAULT_QUOTA", "2199023255552"),
    ])
    admin = values.get("PEERGOS_ADMIN_USERNAME", "")
    if admin:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}", admin):
            raise SetupError("PEERGOS_ADMIN_USERNAME contient un nom invalide.")
        argv.extend(["-admin-usernames", admin])
    bootstrap = values.get("IPFS_BOOTSTRAP_NODES", "")
    if bootstrap:
        argv.extend(["-ipfs-config-bootstrap-node-list", bootstrap])
    argv.extend(["-ipfs-swarm-addrs", "/ip4/0.0.0.0/tcp/4001"])
    return argv


def systemd_user_dir() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "systemd" / "user"


def service_unit(values: Mapping[str, str]) -> str:
    script = ROOT / "start.sh"
    name = required(values, "PEERGOS_CONTAINER_NAME", CONTAINER_DEFAULT)
    return "\n".join([
        "[Unit]",
        "Description=Peergos portable peerguuu",
        "After=network-online.target",
        "Wants=network-online.target",
        "",
        "[Service]",
        "Type=simple",
        f"WorkingDirectory={ROOT}",
        f"ExecStart={script} --service",
        f"ExecStop=/usr/bin/podman stop -t 45 {name}",
        f"ExecStopPost=/usr/bin/podman rm -f {name}",
        "Restart=always",
        "RestartSec=10",
        "TimeoutStartSec=0",
        "TimeoutStopSec=75",
        "KillMode=mixed",
        "",
        "[Install]",
        "WantedBy=default.target",
        "",
    ])


def install_service(values: Mapping[str, str]) -> int:
    if not Path("/usr/bin/systemctl").exists():
        raise SetupError("systemctl est introuvable sur cette machine.")
    unit_dir = systemd_user_dir()
    unit_dir.mkdir(parents=True, exist_ok=True)
    unit_path = unit_dir / SERVICE_NAME
    data = service_unit(values)
    fd, tmp_name = tempfile.mkstemp(prefix=".peerguuu-", dir=unit_dir)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(data)
        os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, unit_path)
    finally:
        try:
            os.unlink(tmp_name)
        except FileNotFoundError:
            pass
    for action in (("daemon-reload",), ("enable", SERVICE_NAME), ("restart", SERVICE_NAME)):
        result = subprocess.run(["systemctl", "--user", *action], check=False)
        if result.returncode:
            raise SetupError(f"systemctl --user {action[0]} a échoué.")
    print("Service peerguuu.service activé et démarré (Restart=always).")
    return 0


def interface_has_ip(host: str) -> bool:
    result = subprocess.run(["ip", "-4", "addr", "show"], capture_output=True, text=True, check=False)
    return result.returncode == 0 and re.search(rf"\binet\s+{re.escape(host)}/", result.stdout) is not None


def wait_for_bind(host: str, seconds: int = 120) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if interface_has_ip(host):
            return
        time.sleep(2)
    raise SetupError(f"L'adresse réseau {host} n'est pas disponible après {seconds} secondes.")


def local_http_ready(host: str, port: int, domain: str) -> bool:
    try:
        conn = http.client.HTTPConnection(host, port, timeout=3)
        conn.request("GET", "/", headers={"Host": domain})
        response = conn.getresponse()
        status = response.status
        conn.close()
        return status < 500
    except (OSError, TimeoutError):
        return False


def start_container(values: Mapping[str, str]) -> int:
    ensure_env_permissions()
    data_dir = project_path(values, "PEERGOS_DATA_DIR", "./peergos-data")
    app_dir = ROOT / "peergos-apps"
    data_dir.mkdir(parents=True, mode=0o700, exist_ok=True)
    if app_dir.is_symlink():
        raise SetupError("Le répertoire local des applications Peergos ne peut pas être un lien symbolique.")
    if app_dir.exists() and not app_dir.is_dir():
        raise SetupError("Le chemin local des applications Peergos n'est pas un dossier.")
    try:
        app_dir.mkdir(parents=True, mode=0o700, exist_ok=True)
    except OSError:
        raise SetupError("Impossible de préparer le staging local des applications Peergos.") from None
    if not app_dir.is_dir():
        raise SetupError("Le chemin local des applications Peergos n'est pas un dossier.")
    ensure_config(values, data_dir)
    web_host = required(values, "PEERGOS_WEB_PUBLISHED_HOST", "10.8.0.4")
    wait_for_bind(web_host)

    podman = shutil.which("podman")
    if podman is None:
        raise SetupError("Podman est introuvable.")
    image = required(values, "PEERGOS_IMAGE")
    exists = subprocess.run([podman, "image", "exists", image], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if exists.returncode:
        pulled = subprocess.run([podman, "pull", image], check=False)
        if pulled.returncode:
            raise SetupError("Impossible de récupérer l'image Peergos configurée.")
    argv = container_command(values, data_dir, app_dir)
    argv[0] = podman
    run = subprocess.run(argv, check=False)
    if run.returncode:
        raise SetupError("Podman n'a pas démarré le conteneur Peergos.")

    container_name = required(values, "PEERGOS_CONTAINER_NAME", CONTAINER_DEFAULT)
    try:
        health_host = required(values, "PEERGOS_HEALTH_PUBLISHED_HOST", "127.0.0.1")
        health_port = int(required(values, "PEERGOS_HEALTH_PUBLISHED_PORT", "18888"))
    except ValueError:
        raise SetupError("PEERGOS_HEALTH_PUBLISHED_PORT est invalide.") from None
    domain = required(values, "PEERGOS_DOMAIN")
    print(f"Conteneur {container_name} lancé; attente du service Peergos.", flush=True)
    deadline = time.monotonic() + 300
    while time.monotonic() < deadline:
        if local_http_ready(health_host, health_port, domain):
            break
        time.sleep(3)
    else:
        raise SetupError("Peergos n'a pas répondu sur son port local après 300 secondes.")

    provisioner = ROOT / "provision_apps.py"
    for attempt in range(1, 4):
        result = subprocess.run([sys.executable, "-B", str(provisioner)], cwd=ROOT, check=False)
        if result.returncode == 0:
            break
        print(f"Provisionnement différé (tentative {attempt}/3); le service Peergos reste disponible.", flush=True)
        if attempt < 3:
            time.sleep(30)

    print("Supervision du conteneur Peergos active.", flush=True)
    waited = subprocess.run([podman, "wait", container_name], capture_output=True, text=True, check=False)
    if waited.returncode:
        print("La supervision Podman s'est arrêtée; systemd relancera le service.", flush=True)
        return 1
    try:
        return int(waited.stdout.strip())
    except ValueError:
        return 1


def main(argv: list[str]) -> int:
    try:
        values = read_env()
        if argv == ["install-service"]:
            ensure_env_permissions()
            return install_service(values)
        if argv == ["service"]:
            return start_container(values)
        print("Usage interne: peerguuu.py install-service|service", file=sys.stderr)
        return 2
    except SetupError as exc:
        print(f"Peergos: {exc}", file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
