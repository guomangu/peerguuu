from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from build_custom_app_zip import build_app_zip  # noqa: E402


class BuildCustomAppZipTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = self.root / "guuu-media-center"
        (self.source / "assets").mkdir(parents=True)
        (self.source / "data").mkdir()
        (self.source / "peergos-app.json").write_text(
            json.dumps(
                {
                    "schemaVersion": 1,
                    "displayName": "GUUU Media Center",
                    "version": "0.2.0",
                    "description": "Explorez vos dossiers Peergos.",
                    "author": "GUUU",
                    "launchable": True,
                }
            ),
            encoding="utf-8",
        )
        (self.source / "assets" / "index.html").write_text("<main>GUUU</main>", encoding="utf-8")
        (self.source / "assets" / "app.js").write_text("void 0;", encoding="utf-8")
        (self.source / "data" / "private.json").write_text("secret", encoding="utf-8")
        (self.source / ".env").write_text("secret", encoding="utf-8")
        self.output = self.root / "GUUU_Media_Center-0.2.0.zip"

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_archive_has_manifest_and_assets_at_root_and_excludes_private_data(self) -> None:
        app_id, version, files = build_app_zip(self.source, self.output)

        self.assertEqual((app_id, version), ("guuumediacenter", "0.2.0"))
        self.assertEqual(
            files,
            ["assets/app.js", "assets/index.html", "peergos-app.json"],
        )
        with ZipFile(self.output) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(archive.namelist(), files)
            self.assertNotIn("data/private.json", archive.namelist())
            self.assertNotIn(".env", archive.namelist())
            self.assertEqual(archive.read("assets/index.html"), b"<main>GUUU</main>")

    def test_archive_is_reproducible(self) -> None:
        first = self.root / "first.zip"
        second = self.root / "second.zip"
        build_app_zip(self.source, first)
        build_app_zip(self.source, second)

        self.assertEqual(first.read_bytes(), second.read_bytes())


if __name__ == "__main__":
    unittest.main()
