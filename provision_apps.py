#!/usr/bin/env python3
"""Import community apps missing from the already-created Peergos account."""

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
from typing import Pattern

from peerguuu import ROOT, SetupError, read_env, required


APP_FOLDERS = (
    "vlc.js", "webamp", "album", "photoroll", "img-viewer",
    "mini-photo-editor", "exiftool", "device-capture", "weboffice",
    "doc-viewer", "pandoc", "file2pdf", "ebookreader", "projectify",
    "drawio", "calculator", "forum", "chat", "email", "address-book",
    "passwords", "chess", "doom", "chat-api", "file-picker", "folder-picker",
)
APP_PATCH_VERSIONS = {
    "vlc.js": "0.6.3",
    "album": "1.1.2",
    "doc-viewer": "1.0.2",
    "forum": "1.0.2",
}
LOCAL_APP_SOURCES = {
    # Tracked source lives outside the ignored upstream app checkout. The package
    # is mirrored into community-apps just before provisioning.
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


def patch_manifest_version(folder: Path, version: str) -> None:
    manifest = folder / "peergos-app.json"
    try:
        props = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise ProvisionError(f"Manifeste invalide: {folder.name}.") from None
    if props.get("version") != version:
        props["version"] = version
        manifest.write_text(json.dumps(props, ensure_ascii=False, indent=4) + "\n", encoding="utf-8")


def patch_message_template(folder: Path) -> None:
    asset = folder / "assets" / "index.html"
    try:
        source = asset.read_text(encoding="utf-8")
    except OSError:
        raise ProvisionError(f"Fichier principal absent: {folder.name}.") from None
    old = "let matches = reply.chats.filter(c => c.chatId = ChatId);"
    new = "let matches = reply.chats.filter(c => c.chatId === ChatId);"
    if old in source:
        source = source.replace(old, new, 1)
        asset.write_text(source, encoding="utf-8")
    elif new not in source:
        raise ProvisionError(f"La correction de conversation ne reconnaît pas {folder.name}.")


def patch_vlc_source(folder: Path) -> None:
    asset = folder / "assets" / "index.html"
    try:
        source = asset.read_text(encoding="utf-8")
    except OSError:
        raise ProvisionError("Le fichier VLC.js est absent.") from None

    if "function rangeTotal(response, unsatisfied = false)" not in source:
        stream_pattern = re.compile(
            r"function stream\(video, vlcFile, videoFileSize, offset\) \{.*?\n\}\n\nasync function initializeVLCControls",
            re.S,
        )
        replacement = '''function rangeTotal(response, unsatisfied = false) {
    let contentRange = response.headers.get('Content-Range') || '';
    let match = unsatisfied ? contentRange.match(/^(?:bytes\\s+)?\\*\\/(\\d+)$/i) : contentRange.match(/^bytes\\s+\\d+-\\d+\\/(\\d+)$/i);
    let size = match ? Number(match[1]) : NaN;
    return Number.isSafeInteger(size) && size > 0 ? size : null;
}

async function requestMediaRange(video, start, end, knownSize) {
    let response = await fetch(video.source, {headers: {'range': 'bytes=' + start + '-' + end}});
    let actualSize = response.status === 416 ? rangeTotal(response, true) : rangeTotal(response);
    if (response.status === 416 && actualSize && start < actualSize) {
        let retryEnd = start === 0 ? start + 1 : start + (1024 * 1024) - 1;
        let reducedEnd = Math.min(end, retryEnd, actualSize - 1);
        if (reducedEnd < end) {
            end = reducedEnd;
            response = await fetch(video.source, {headers: {'range': 'bytes=' + start + '-' + end}});
        }
    }
    if (response.status !== 206) {
        let contentRange = response.headers.get('Content-Range') || '(absent)';
        throw new Error('Range request failed with HTTP ' + response.status + ' for bytes=' + start + '-' + end + ' (Content-Range: ' + contentRange + ').');
    }
    return {response: response, size: rangeTotal(response) || actualSize || knownSize};
}

function stream(video, vlcFile, videoFileSize, offset) {
    bufferedPercentage = Math.min(100, (offset / videoFileSize) * 100.0);
    if (offset < videoFileSize) {
        let startRange = offset;
        let endRange = Math.min(videoFileSize, offset + (5 * 1024 * 1024) -1);
        requestMediaRange(video, startRange, endRange, videoFileSize).then(result => result.response.arrayBuffer()).then(buffer => {
            let bytes = new Uint8Array(buffer);
            if (bytes.length === 0) {
                throw new Error('The server returned an empty byte range.');
            }
            vlcFile.set(bytes, startRange);
            updateSeekBar();
            stream(video, vlcFile, videoFileSize, offset + bytes.length);
        }).catch(error => {
            console.error('VLC.js could not read the next media range:', error);
        });
    } else {
        updateSeekBar();
    }
}

async function initializeVLCControls'''
        source, count = stream_pattern.subn(replacement, source, count=1)
        if count != 1:
            raise ProvisionError("La correction VLC.js ne reconnaît pas la boucle de streaming.")

    if "let firstRange = await requestMediaRange(video, 0, endRange, videoFileSize);" not in source:
        init_pattern = re.compile(
            r"let headResponse = await fetch\(video\.source, \{ method: 'HEAD' \}\);.*?"
            r"let startBytes = await startOfFileResponse\.arrayBuffer\(\)\.then\(buffer => new Uint8Array\(buffer\)\);",
            re.S,
        )
        init_replacement = '''let headResponse = await fetch(video.source, { method: 'HEAD' });
            if (!headResponse.ok) {
                throw new Error('Unable to read media metadata (HTTP ' + headResponse.status + ').');
            }
            let videoFileSize = Number(headResponse.headers.get('Content-Length'));
            if (!Number.isSafeInteger(videoFileSize) || videoFileSize <= 0) {
                throw new Error('The server did not provide a valid media file size.');
            }
            var endRange = Math.min(videoFileSize - 1, 1);
            let firstRange = await requestMediaRange(video, 0, endRange, videoFileSize);
            videoFileSize = firstRange.size;
            if (!Number.isSafeInteger(videoFileSize) || videoFileSize <= 0) {
                throw new Error('Unable to determine the media file size from the range response.');
            }
            let startBytes = await firstRange.response.arrayBuffer().then(buffer => new Uint8Array(buffer));'''
        source, count = init_pattern.subn(init_replacement, source, count=1)
        if count != 1:
            raise ProvisionError("La correction VLC.js ne reconnaît pas la première plage vidéo.")

    if "let lastRange = await requestMediaRange(video, startRange, endRange, videoFileSize);" not in source:
        tail_pattern = re.compile(
            r"var startRange = Math\.max\(0, videoFileSize - \(5 \* 1024 \* 1024\)\);.*?"
            r"let endBytes = await endOfFileRequest\.arrayBuffer\(\)\.then\(buffer => new Uint8Array\(buffer\));",
            re.S,
        )
        tail_replacement = '''var startRange = Math.max(0, videoFileSize - (5 * 1024 * 1024));
            endRange = videoFileSize -1;
            let endBytes = new Uint8Array(0);
            if (startRange > 0) {
                let lastRange = await requestMediaRange(video, startRange, endRange, videoFileSize);
                videoFileSize = lastRange.size;
                endBytes = await lastRange.response.arrayBuffer().then(buffer => new Uint8Array(buffer));
            }'''
        source, count = tail_pattern.subn(tail_replacement, source, count=1)
        if count != 1:
            raise ProvisionError("La correction VLC.js ne reconnaît pas la plage finale vidéo.")

    if "stream(video, vlcFile, videoFileSize, startBytes.length);" not in source:
        source = source.replace(
            "stream(video, vlcFile, videoFileSize, 5 * 1014 * 1024);",
            "stream(video, vlcFile, videoFileSize, startBytes.length);",
            1,
        )
        if "stream(video, vlcFile, videoFileSize, startBytes.length);" not in source:
            raise ProvisionError("La correction VLC.js ne reconnaît pas l'offset de reprise.")

    parser_old = r"contentRange.match(/^bytes\s+\*\/(\d+)$/i)"
    parser_new = r"contentRange.match(/^(?:bytes\s+)?\*\/(\d+)$/i)"
    if parser_old in source:
        source = source.replace(parser_old, parser_new, 1)
    elif parser_new not in source:
        raise ProvisionError("La correction VLC.js ne reconnaît pas l'en-tête Content-Range.")

    retry_new = """let retryEnd = start === 0 ? start + 1 : start + (1024 * 1024) - 1;
        let reducedEnd = Math.min(end, retryEnd, actualSize - 1);
        if (reducedEnd < end) {
            end = reducedEnd;
            response = await fetch(video.source, {headers: {'range': 'bytes=' + start + '-' + end}});
        }"""
    retry_legacy = """end = Math.min(end, actualSize - 1);
        response = await fetch(video.source, {headers: {'range': 'bytes=' + start + '-' + end}});"""
    retry_intermediate = """let retryEnd = start === 0 ? start + 1 : start + (1024 * 1024) - 1;
        end = Math.min(end, retryEnd, actualSize - 1);
        response = await fetch(video.source, {headers: {'range': 'bytes=' + start + '-' + end}});"""
    if retry_legacy in source:
        source = source.replace(retry_legacy, retry_new, 1)
    elif retry_intermediate in source:
        source = source.replace(retry_intermediate, retry_new, 1)
    elif retry_new not in source:
        raise ProvisionError("La correction VLC.js ne reconnaît pas le repli de plage.")

    error_old = "throw new Error('Range request failed with HTTP ' + response.status + '.');"
    error_new = """let contentRange = response.headers.get('Content-Range') || '(absent)';
        throw new Error('Range request failed with HTTP ' + response.status + ' for bytes=' + start + '-' + end + ' (Content-Range: ' + contentRange + ').');"""
    if error_old in source:
        source = source.replace(error_old, error_new, 1)
    elif error_new not in source:
        raise ProvisionError("La correction VLC.js ne reconnaît pas le diagnostic HTTP 416.")

    first_range_old = "var endRange = Math.min(videoFileSize, 5 * 1024 * 1024) -1;"
    first_range_new = "var endRange = Math.min(videoFileSize - 1, 1);"
    if first_range_old in source:
        source = source.replace(first_range_old, first_range_new, 1)
    elif first_range_new not in source:
        raise ProvisionError("La correction VLC.js ne reconnaît pas la sonde initiale.")

    asset.write_text(source, encoding="utf-8")


def patch_album_source(folder: Path) -> None:
    asset = folder / "assets" / "index.html"
    try:
        source = asset.read_text(encoding="utf-8")
    except OSError:
        raise ProvisionError("Le fichier Album est absent.") from None

    if 'id="album-init-error"' not in source:
        if '<div id="photostream">' not in source:
            raise ProvisionError("La correction Album ne reconnaît pas la zone photo.")
        source = source.replace(
            '<div id="photostream">',
            '<div id="album-init-error" role="alert" style="display:none;max-width:48rem;margin:1.5rem auto;padding:1rem;text-align:center;color:inherit;"></div>\n\t\t\t<div id="photostream">',
            1,
        )

    if "function showInitError(message)" not in source:
        init_pattern = re.compile(r"function init\(\)\s*\{.*?\n\s*function exportAlbum\(\)\s*\{", re.S)
        init_replacement = '''function showInitError(message) {
            completedInit = true;
            hideSpinner();
            let status = document.getElementById("album-init-error");
            status.textContent = message;
            status.style.display = "block";
        }
        function init() {
            let url = new URL(window.location.href);
            Username = url.searchParams.get("username");
            ChatId = url.searchParams.get("chatId");
            if (!ChatId) {
                showInitError("Pour ouvrir Album, utilisez « Partager » sur son icône, puis choisissez ou créez une conversation.");
                return;
            }
            showSpinner();
            let settled = false;
            let timeout = window.setTimeout(() => {
                if (!settled) {
                    settled = true;
                    showInitError("Album ne répond pas. Vérifiez le partage et les autorisations de l’application, puis réessayez.");
                }
            }, 20000);
            loadTopics((loaded) => {
                if (settled) return;
                settled = true;
                window.clearTimeout(timeout);
                if (loaded === false) {
                    showInitError("Album ne trouve pas cette conversation. Ouvrez-le depuis « Partager » et choisissez une conversation valide.");
                    return;
                }
                displayPhotos();
                hideSpinner();
                completedInit = true;
            });
        }
        function exportAlbum() {'''
        source, count = init_pattern.subn(init_replacement, source, count=1)
        if count != 1:
            raise ProvisionError("La correction Album ne reconnaît pas son initialisation.")

    missing_chat_pattern = re.compile(
        r"if \(matches\.length != 1\) \{\s*console\.log\('Chat not found!'\);\s*\} else \{",
        re.S,
    )
    source, count = missing_chat_pattern.subn(
        "if (matches.length != 1) {\n                            console.log('Chat not found!');\n                            callback(false);\n                        } else {",
        source,
        count=1,
    )
    if count == 0 and "callback(false);" not in source:
        raise ProvisionError("La correction Album ne reconnaît pas le cas de conversation absente.")

    failed_chat_pattern = re.compile(
        r"console\.log\('Unable to retrieve chat'\);\s*callback\(\);",
        re.S,
    )
    source, count = failed_chat_pattern.subn(
        "console.log('Unable to retrieve chat');\n\t\t\t\t\tcallback(false);",
        source,
        count=1,
    )
    if count == 0 and "console.log('Unable to retrieve chat');" in source and "callback(false);" not in source:
        raise ProvisionError("La correction Album ne reconnaît pas l’erreur de chargement.")

    asset.write_text(source, encoding="utf-8")


def patch_document_viewer(folder: Path) -> None:
    manifest = folder / "peergos-app.json"
    asset = folder / "assets" / "index.html"
    try:
        props = json.loads(manifest.read_text(encoding="utf-8"))
        source = asset.read_text(encoding="utf-8")
    except (OSError, json.JSONDecodeError):
        raise ProvisionError("Les fichiers de Document Viewer sont absents ou invalides.") from None

    if 'id="open-document"' not in source:
        if '<div><span id="status"></span></div>' not in source:
            raise ProvisionError("La correction Document Viewer ne reconnaît pas son statut.")
        source = source.replace(
            '<div><span id="status"></span></div>',
            '<div><span id="status" role="status" aria-live="polite"></span></div>\n        <button id="open-document" type="button" onclick="chooseDocument()" style="display:none;margin:1rem;padding:.6rem 1rem;">Open a DOCX or ODT document</button>',
            1,
        )

    if "async function chooseDocument()" not in source:
        viewer_pattern = re.compile(r"function onload\(\)\s*\{.*?\n\s*function renderDocx\(text\)\s*\{", re.S)
        viewer_replacement = '''function onload() {
            let filePath = new URL(window.location.href).searchParams.get("path");
            if (filePath) {
                loadDocument(filePath);
                return;
            }
            setStatus("Select a DOCX or ODT document to view.");
            document.getElementById("open-document").style.display = "block";
        }
        async function chooseDocument() {
            const button = document.getElementById("open-document");
            button.disabled = true;
            setStatus("Choose a DOCX or ODT document.");
            try {
                const response = await fetch('/peergos-api/v0/file-picker?extension=docx,odt');
                if (!response.ok) throw new Error('File picker returned HTTP ' + response.status);
                const selected = await response.json();
                if (!Array.isArray(selected) || selected.length === 0) {
                    setStatus("No document selected.");
                    return;
                }
                loadDocument(selected[0]);
            } catch (error) {
                setStatus("Unable to select a document.");
                console.error("Document Viewer file selection failed:", error);
            } finally {
                button.disabled = false;
            }
        }
        function loadDocument(filePath) {
            setStatus('Loading file...');
            fetch(filePath, { method: 'GET' }).then(function(response) {
                if (!response.ok) throw new Error('File request returned HTTP ' + response.status);
                return response.arrayBuffer();
            }).then(function(fileContents) {
                if (filePath.toLowerCase().endsWith('.odt')) {
                    let x2t = window.Module;
                    let convert = function() {
                        try {
                            if (!x2t.FS.analyzePath('/working').exists) x2t.FS.mkdir('/working');
                            let data = new Uint8Array(fileContents);
                            let filename = filePath.substring(filePath.lastIndexOf('/') + 1);
                            let output = x2tConvertDataInternal(x2t, data, filename, 'odt', 'docx');
                            renderDocx(output);
                        } catch (error) {
                            setStatus("Unable to convert document.");
                            console.error("Document Viewer conversion failed:", error);
                        }
                    };
                    if (x2t.calledRun) {
                        convert();
                    } else {
                        x2t.onRuntimeInitialized = convert;
                        x2t.run();
                    }
                } else {
                    renderDocx(fileContents);
                }
            }).catch(function(error) {
                setStatus("Unable to load document.");
                console.error("Document Viewer could not load the selected file:", error);
            });
        }
        function renderDocx(text) {'''
        source, count = viewer_pattern.subn(viewer_replacement, source, count=1)
        if count != 1:
            raise ProvisionError("La correction Document Viewer ne reconnaît pas son initialisation.")

    asset.write_text(source, encoding="utf-8")
    props["launchable"] = True
    manifest.write_text(json.dumps(props, ensure_ascii=False, indent=4) + "\n", encoding="utf-8")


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
    community_dir = ROOT / "community-apps"
    if community_dir.is_symlink():
        raise ProvisionError("Le répertoire des applications communautaires est invalide.")
    community_dir.mkdir(parents=True, exist_ok=True)
    import_dir = community_dir / "import"
    if import_dir.is_symlink() or (import_dir.exists() and not import_dir.is_dir()):
        raise ProvisionError("Le répertoire d’import communautaire est invalide.")
    import_dir.mkdir(parents=True, exist_ok=True)
    prepared: dict[str, tuple[str, list[str]]] = {}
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
    return prepared


def prepare_community_app_patches() -> None:
    apps_dir = ROOT / "community-apps"
    for folder_name, version in APP_PATCH_VERSIONS.items():
        folder = apps_dir / folder_name
        if not folder.is_dir():
            raise ProvisionError(f"Dossier communautaire manquant: {folder_name}.")
        if folder_name == "vlc.js":
            patch_vlc_source(folder)
        elif folder_name == "album":
            patch_album_source(folder)
        elif folder_name == "doc-viewer":
            patch_document_viewer(folder)
        else:
            patch_message_template(folder)
        patch_manifest_version(folder, version)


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


def sync_compatibility_patch(child: PtyProcess, folder: Path, folder_name: str, dest: str) -> None:
    expected_version = APP_PATCH_VERSIONS[folder_name]
    manifest_path = f"{dest}/peergos-app.json"
    if remote_manifest_version(child, manifest_path) == expected_version:
        print(f"Déjà corrigée: {folder_name} ({expected_version}).", flush=True)
        return

    for relative_path in ("assets/index.html", "peergos-app.json"):
        local_path = f"/opt/peergos/community-apps/{folder_name}/{relative_path}"
        remote_path = f"{dest}/{relative_path}"
        output = run_command(child, f"put {local_path} {remote_path}", timeout=900)
        if "Successfully uploaded" not in output:
            raise ProvisionError(f"Impossible de mettre à jour {folder_name}.")
    if remote_manifest_version(child, manifest_path) != expected_version:
        raise ProvisionError(f"La version corrigée de {folder_name} n'a pas été confirmée.")
    print(f"Corrigée et mise à jour: {folder_name} ({expected_version}).", flush=True)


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
        print(f"Déjà à jour: {folder_name} ({expected_version}).", flush=True)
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
    print(f"Mise à jour des ressources uniquement: {folder_name} ({expected_version}).", flush=True)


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


def install_apps(
    values: dict[str, str],
    child: PtyProcess,
    prepared_local_apps: dict[str, tuple[str, list[str]]] | None = None,
) -> None:
    username = required(values, "PEERGOS_ADMIN_USERNAME")
    apps_dir = ROOT / "community-apps"
    apps_root = f"/{username}/.apps"
    local_apps = prepared_local_apps or {}
    if not remote_exists(child, apps_root):
        output = run_command(child, f"mkdir {apps_root}", timeout=120)
        if "Failed" in output or not remote_exists(child, apps_root):
            raise ProvisionError("Impossible de préparer le dossier privé des applications.")

    for folder_name in (*APP_FOLDERS, *local_apps):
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
            if folder_name in local_apps:
                sync_local_app(child, folder, folder_name, dest)
            elif folder_name in APP_PATCH_VERSIONS:
                sync_compatibility_patch(child, folder, folder_name, dest)
            else:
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
        local_apps = prepare_local_app_sources()
        prepare_community_app_patches()
        child = login(values)
        try:
            install_apps(values, child, local_apps)
        finally:
            child.close()
        return 0
    except (SetupError, ProvisionError, OSError, subprocess.SubprocessError) as exc:
        print(f"Provisionnement Peergos incomplet: {exc}", file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
