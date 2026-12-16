"""Loopback-only Peergos preview with synthetic data; never contacts Peergos."""

from __future__ import annotations

import argparse
import io
import json
import mimetypes
import re
import threading
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit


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


def _json_bytes(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False).encode("utf-8")


def make_handler(assets_root: Path = ASSETS_ROOT):
    """Create an isolated request handler rooted at local app assets."""
    resolved_assets = assets_root.resolve()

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
            path = urlsplit(self.path).path

            if path == "/peergos-api/v0/grants/":
                self._send_json(
                    200,
                    {
                        "grants": [
                            {
                                "grantId": GRANT_ID,
                                "path": "/Preview Library",
                                "persist": True,
                                "write": False,
                                "stale": False,
                            }
                        ]
                    },
                )
                return

            if path == "/peergos-api/v0/folders/":
                # The preview cannot open Peergos' native picker; an empty list
                # represents a user cancelling that synthetic interaction.
                self._send_json(200, [])
                return

            listing_prefix = f"/peergos-api/v0/folder/{GRANT_ID}/"
            if path == listing_prefix:
                self._send_json(
                    200,
                    {
                        "files": [
                            {
                                "name": AUDIO_NAME,
                                "size": len(SILENT_WAV),
                                "mimeType": "audio/wav",
                            }
                        ],
                        "subFolders": [],
                    },
                )
                return

            audio_path = listing_prefix + AUDIO_NAME.replace(" ", "%20")
            if path == audio_path or unquote(path) == listing_prefix + AUDIO_NAME:
                self._send_audio()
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

        def _send_audio(self) -> None:
            range_header = self.headers.get("Range")
            if not range_header:
                self._send(200, SILENT_WAV, "audio/wav", extra={"Accept-Ranges": "bytes"})
                return
            match = re.fullmatch(r"bytes=(\d*)-(\d*)", range_header.strip())
            if not match:
                self._send(416, b"", "audio/wav", extra={"Content-Range": f"bytes */{len(SILENT_WAV)}"})
                return
            first, last = match.groups()
            if first:
                start = int(first)
                end = int(last) if last else len(SILENT_WAV) - 1
            elif last:
                suffix = int(last)
                start = max(0, len(SILENT_WAV) - suffix)
                end = len(SILENT_WAV) - 1
            else:
                self._send(416, b"", "audio/wav", extra={"Content-Range": f"bytes */{len(SILENT_WAV)}"})
                return
            if start >= len(SILENT_WAV) or end < start:
                self._send(416, b"", "audio/wav", extra={"Content-Range": f"bytes */{len(SILENT_WAV)}"})
                return
            end = min(end, len(SILENT_WAV) - 1)
            body = SILENT_WAV[start:end + 1]
            self._send(
                206,
                body,
                "audio/wav",
                extra={
                    "Accept-Ranges": "bytes",
                    "Content-Range": f"bytes {start}-{end}/{len(SILENT_WAV)}",
                },
            )

        def do_POST(self) -> None:  # noqa: N802 - reject all write paths
            self._send_json(405, {"error": "preview-is-read-only"})

        do_PUT = do_POST
        do_PATCH = do_POST
        do_DELETE = do_POST

    return MockPeergosHandler


def make_server(assets_root: Path = ASSETS_ROOT) -> ThreadingHTTPServer:
    """Bind only to IPv4 loopback on an ephemeral port by default."""
    return ThreadingHTTPServer(("127.0.0.1", 0), make_handler(assets_root))


def serve_forever(assets_root: Path = ASSETS_ROOT) -> None:
    server = make_server(assets_root)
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
    args = parser.parse_args()
    serve_forever(args.assets_root)


if __name__ == "__main__":
    main()
