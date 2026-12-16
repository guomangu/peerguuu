"""Loopback-only Peergos preview with synthetic data; never contacts Peergos."""

from __future__ import annotations

import argparse
import base64
import io
import json
import mimetypes
import re
import threading
import wave
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit


PROJECT_ROOT = Path(__file__).resolve().parents[1]
ASSETS_ROOT = PROJECT_ROOT / "apps" / "guuu-media-center" / "assets"
GRANT_ID = "synthetic-preview-grant"
AUDIO_NAME = "Sample Audio.wav"


def make_silent_wav() -> bytes:
    """Return a short mono PCM WAV for native audio-element previews."""
    data = io.BytesIO()
    with wave.open(data, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(8_000)
        audio.writeframes(b"\0\0" * 800)
    return data.getvalue()


SILENT_WAV = make_silent_wav()
# 24-byte PNG header sufficient for the client's signature check. It is a
# synthetic fixture, not a redistributable image asset.
TINY_PNG = bytes.fromhex("89504e470d0a1a0a0000000d494844520000000100000001")
TINY_PNG_BASE64 = base64.b64encode(TINY_PNG).decode("ascii")


@dataclass(frozen=True)
class PreviewReply:
    status: int = 200
    body: str | bytes = TINY_PNG_BASE64
    content_type: str = "text/plain; charset=utf-8"


@dataclass
class MockPeergosState:
    """In-memory synthetic grant tree and preview replies for local QA."""

    grant_id: str = GRANT_ID
    grants: list[dict[str, object]] = field(default_factory=lambda: [
        {
            "grantId": GRANT_ID,
            "path": "/Preview Library",
            "persist": True,
            "write": False,
            "granted": 1_798_000_000_000,
            "stale": False,
        }
    ])
    directories: dict[tuple[str, ...], dict[str, list[str]]] = field(default_factory=lambda: {
        (): {"files": [AUDIO_NAME], "subFolders": []},
    })
    files: dict[tuple[str, ...], bytes] = field(default_factory=lambda: {
        (AUDIO_NAME,): SILENT_WAV,
    })
    file_types: dict[tuple[str, ...], str] = field(default_factory=lambda: {
        (AUDIO_NAME,): "audio/wav",
    })
    previews: dict[tuple[str, ...], PreviewReply | str | bytes | None] = field(default_factory=dict)
    requests: list[dict[str, object]] = field(default_factory=list)


def _json_bytes(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False).encode("utf-8")


def make_handler(assets_root: Path = ASSETS_ROOT, state: MockPeergosState | None = None):
    """Create an isolated request handler rooted at local app assets."""
    resolved_assets = assets_root.resolve()
    preview_state = state or MockPeergosState()

    class MockPeergosHandler(BaseHTTPRequestHandler):
        server_version = "GUUU-Peergos-Preview/1"

        def log_message(self, _format: str, *_args: object) -> None:
            # Keep previews quiet; synthetic requests contain no user data.
            return

        def _send(self, status: int, body: bytes, content_type: str, *, extra: dict[str, str] | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for name, value in (extra or {}).items():
                self.send_header(name, value)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _send_json(self, status: int, value: object) -> None:
            self._send(status, _json_bytes(value), "application/json; charset=utf-8")

        def do_HEAD(self) -> None:  # noqa: N802 - stdlib HTTP handler API
            self.do_GET()

        def do_GET(self) -> None:  # noqa: N802 - stdlib HTTP handler API
            parsed = urlsplit(self.path)
            path = parsed.path

            if path == "/peergos-api/v0/grants/":
                preview_state.requests.append({"method": self.command, "path": self.path})
                self._send_json(200, preview_state.grants)
                return

            if path == "/peergos-api/v0/folders/":
                preview_state.requests.append({"method": self.command, "path": self.path})
                # The preview cannot open Peergos' native picker; an empty list
                # represents a user cancelling that synthetic interaction.
                self._send_json(200, [])
                return

            folder_prefix = "/peergos-api/v0/folder/"
            if path.startswith(folder_prefix):
                self._serve_folder_request(parsed, preview_state, folder_prefix)
                return

            asset_prefix = "/apps/guuu-media-center/assets/"
            if path.startswith(asset_prefix):
                requested = unquote(path[len(asset_prefix):])
                asset = (resolved_assets / requested).resolve()
                if not asset.is_relative_to(resolved_assets) or not asset.is_file():
                    self._send_json(404, {"error": "asset-not-found"})
                    return
                content_type = mimetypes.guess_type(asset.name)[0] or "application/octet-stream"
                self._send(200, asset.read_bytes(), content_type)
                return

            self._send_json(404, {"error": "not-found"})

        def _serve_folder_request(self, parsed, state: MockPeergosState, prefix: str) -> None:
            remainder = parsed.path[len(prefix):]
            raw_grant_id, separator, raw_segments = remainder.partition("/")
            grant_id = unquote(raw_grant_id)
            segments = tuple(unquote(segment) for segment in raw_segments.split("/") if segment) if separator else ()
            query = parse_qs(parsed.query, keep_blank_values=True)
            state.requests.append({
                "method": self.command,
                "path": self.path,
                "grantId": grant_id,
                "segments": segments,
                "query": query,
            })

            active_grant = any(
                grant.get("grantId") == grant_id and grant.get("stale") is False
                for grant in state.grants
            )
            if not active_grant:
                self._send_json(404, {"error": "stale-grant"})
                return

            if query.get("preview") == ["true"]:
                reply = state.previews.get(segments)
                if reply is None:
                    self._send_json(404, {"error": "preview-not-found"})
                elif isinstance(reply, PreviewReply):
                    body = reply.body.encode("utf-8") if isinstance(reply.body, str) else reply.body
                    self._send(reply.status, body, reply.content_type)
                elif isinstance(reply, str):
                    self._send(200, reply.encode("utf-8"), "text/plain; charset=utf-8")
                else:
                    self._send(200, reply, "text/plain; charset=utf-8")
                return

            listing = state.directories.get(segments)
            if listing is not None:
                self._send_json(200, listing)
                return

            file_bytes = state.files.get(segments)
            if file_bytes is not None:
                content_type = state.file_types.get(segments) or mimetypes.guess_type(segments[-1])[0] or "application/octet-stream"
                self._send_bytes(file_bytes, content_type)
                return

            self._send_json(404, {"error": "not-found"})

        def _send_bytes(self, content: bytes, content_type: str) -> None:
            range_header = self.headers.get("Range")
            if not range_header:
                self._send(200, content, content_type, extra={"Accept-Ranges": "bytes"})
                return
            match = re.fullmatch(r"bytes=(\d*)-(\d*)", range_header.strip())
            if not match:
                self._send(416, b"", content_type, extra={"Content-Range": f"bytes */{len(content)}"})
                return
            first, last = match.groups()
            if first:
                start = int(first)
                end = int(last) if last else len(content) - 1
            elif last:
                suffix = int(last)
                start = max(0, len(content) - suffix)
                end = len(content) - 1
            else:
                self._send(416, b"", content_type, extra={"Content-Range": f"bytes */{len(content)}"})
                return
            if start >= len(content) or end < start:
                self._send(416, b"", content_type, extra={"Content-Range": f"bytes */{len(content)}"})
                return
            end = min(end, len(content) - 1)
            body = content[start:end + 1]
            self._send(
                206,
                body,
                content_type,
                extra={
                    "Accept-Ranges": "bytes",
                    "Content-Range": f"bytes {start}-{end}/{len(content)}",
                },
            )

        def _send_audio(self) -> None:
            self._send_bytes(SILENT_WAV, "audio/wav")

        def do_POST(self) -> None:  # noqa: N802 - reject all write paths
            self._send_json(405, {"error": "preview-is-read-only"})

        do_PUT = do_POST
        do_PATCH = do_POST
        do_DELETE = do_POST

    return MockPeergosHandler


def make_server(
    assets_root: Path = ASSETS_ROOT,
    state: MockPeergosState | None = None,
    *,
    port: int = 0,
) -> ThreadingHTTPServer:
    """Bind only to IPv4 loopback on an ephemeral port by default."""
    effective_state = state if state is not None else MockPeergosState()
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(assets_root, effective_state))
    server.preview_state = effective_state
    return server


def serve_forever(assets_root: Path = ASSETS_ROOT, port: int = 0) -> None:
    server = make_server(assets_root, port=port)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    print(f"Preview synthétique : http://127.0.0.1:{server.server_port}/apps/guuu-media-center/assets/index.html")
    try:
        thread.join()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets-root", type=Path, default=ASSETS_ROOT)
    parser.add_argument("--port", type=int, default=0, help="Port local fixe pour la revue; 0 choisit un port libre")
    args = parser.parse_args()
    serve_forever(args.assets_root, args.port)


if __name__ == "__main__":
    main()
