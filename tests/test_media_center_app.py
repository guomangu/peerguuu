"""Lot A package and loopback preview checks; no Peergos account is used."""

from __future__ import annotations

import json
import re
import sys
import threading
import unittest
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen


PROJECT_ROOT = Path(__file__).resolve().parents[1]
APP_ROOT = PROJECT_ROOT / "apps" / "guuu-media-center"
ASSETS_ROOT = APP_ROOT / "assets"
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from provision_apps import local_app_manifest, local_app_package_files  # noqa: E402
from serve_mock_peergos import AUDIO_NAME, GRANT_ID, SILENT_WAV, make_server  # noqa: E402


class ResourceReferenceParser(HTMLParser):
    RESOURCE_TAGS = {"audio", "img", "link", "script", "source", "video"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.references: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() not in self.RESOURCE_TAGS:
            return
        for name, value in attrs:
            if name.lower() in {"href", "src"} and value:
                self.references.append(value)


class MediaCenterPackageTests(unittest.TestCase):
    def test_manifest_and_package_match_local_provisioner_contract(self) -> None:
        props = json.loads((APP_ROOT / "peergos-app.json").read_text(encoding="utf-8"))
        self.assertEqual(props["schemaVersion"], 1)
        self.assertEqual(props["displayName"], "GUUU Media Center")
        self.assertEqual(props["version"], "0.1.0")
        self.assertIs(props["launchable"], True)
        self.assertEqual(local_app_manifest("guuu-media-center", APP_ROOT), ("guuumediacenter", "0.1.0"))

        permission_fields = [key for key in props if "permission" in key.lower()]
        self.assertEqual(permission_fields, [], "Lot A ne demande aucune permission manifeste additionnelle")

        packaged = [path.relative_to(APP_ROOT).as_posix() for path in local_app_package_files(APP_ROOT)]
        self.assertIn("peergos-app.json", packaged)
        self.assertIn("assets/index.html", packaged)
        self.assertTrue(any(path.startswith("assets/") for path in packaged))
        self.assertFalse(any(path == "data" or path.startswith("data/") for path in packaged))

    def test_assets_use_only_local_resource_references(self) -> None:
        asset_files = sorted(path for path in ASSETS_ROOT.rglob("*") if path.is_file())
        self.assertTrue(asset_files, "Le paquet doit fournir ses assets avant validation Lot A")

        text_assets: list[tuple[Path, str]] = []
        for asset in asset_files:
            try:
                text = asset.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            text_assets.append((asset, text))
            self.assertNotRegex(
                text,
                r"(?i)https?://",
                f"Ressource absolue externe interdite dans {asset.relative_to(APP_ROOT)}",
            )

        html_path = ASSETS_ROOT / "index.html"
        self.assertTrue(html_path.is_file())
        parser = ResourceReferenceParser()
        parser.feed(html_path.read_text(encoding="utf-8"))
        references = list(parser.references)

        css_url = re.compile(r"url\(\s*(['\"]?)(.*?)\1\s*\)", re.IGNORECASE)
        css_import = re.compile(r"@import\s+(?:url\()?\s*(['\"])(.*?)\1", re.IGNORECASE)
        for asset, text in text_assets:
            if asset.suffix.lower() == ".css":
                references.extend(match.group(2).strip() for match in css_url.finditer(text))
                references.extend(match.group(2).strip() for match in css_import.finditer(text))

        for reference in references:
            self.assertFalse(reference.startswith("//"), f"URL externe interdite : {reference}")
            self.assertFalse(re.match(r"(?i)^[a-z][a-z0-9+.-]*:", reference), f"Schéma distant interdit : {reference}")
            if reference.startswith(("#", "data:")):
                continue
            local_path = reference.split("?", 1)[0].split("#", 1)[0]
            if not local_path:
                continue
            target = (html_path.parent / local_path).resolve()
            self.assertTrue(target.is_relative_to(ASSETS_ROOT.resolve()), reference)
            self.assertTrue(target.is_file(), f"Ressource locale absente : {reference}")


class SyntheticPeergosPreviewTests(unittest.TestCase):
    def setUp(self) -> None:
        self.server = make_server(ASSETS_ROOT)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def get(self, path: str, *, headers: dict[str, str] | None = None):
        return urlopen(Request(self.base + path, headers=headers or {}), timeout=2)

    def test_preview_serves_local_entrypoint_and_synthetic_read_only_api(self) -> None:
        with self.get("/apps/guuu-media-center/assets/index.html") as response:
            self.assertEqual(response.status, 200)
            self.assertIn(b"Ma m\xc3\xa9diath\xc3\xa8que", response.read())

        with self.get("/peergos-api/v0/grants/") as response:
            grants = json.loads(response.read())
        self.assertEqual(grants["grants"][0]["grantId"], GRANT_ID)
        self.assertIs(grants["grants"][0]["persist"], True)
        self.assertIs(grants["grants"][0]["write"], False)

        with self.get(f"/peergos-api/v0/folder/{GRANT_ID}/") as response:
            listing = json.loads(response.read())
        self.assertEqual([entry["name"] for entry in listing["files"]], [AUDIO_NAME])
        self.assertEqual(listing["subFolders"], [])

        with self.get(f"/peergos-api/v0/folder/{GRANT_ID}/Sample%20Audio.wav") as response:
            self.assertEqual(response.headers.get_content_type(), "audio/wav")
            self.assertEqual(response.read(), SILENT_WAV)

    def test_preview_media_endpoint_supports_ranges_and_rejects_writes(self) -> None:
        with self.get(
            f"/peergos-api/v0/folder/{GRANT_ID}/Sample%20Audio.wav",
            headers={"Range": "bytes=0-43"},
        ) as response:
            self.assertEqual(response.status, 206)
            self.assertEqual(response.headers["Content-Range"], f"bytes 0-43/{len(SILENT_WAV)}")
            self.assertEqual(len(response.read()), 44)

        with self.assertRaises(HTTPError) as error:
            urlopen(Request(self.base + "/peergos-api/v0/data/anything", data=b"{}", method="POST"), timeout=2)
        self.assertEqual(error.exception.code, 405)
        self.assertEqual(error.exception.read(), b'{"error": "preview-is-read-only"}')


if __name__ == "__main__":
    unittest.main()
