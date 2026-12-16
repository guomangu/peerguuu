"""Build a Peergos custom-app archive from the owned GUUU package."""

from __future__ import annotations

import argparse
import os
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from peerguuu import ROOT
from provision_apps import local_app_manifest, local_app_package_files


APP_FOLDER = "guuu-media-center"
APP_SOURCE = ROOT / "apps" / APP_FOLDER


def build_app_zip(source: Path, destination: Path) -> tuple[str, str, list[str]]:
    """Write manifest and assets at ZIP root; exclude app data and repo files."""
    app_id, version = local_app_manifest(APP_FOLDER, source)
    files = local_app_package_files(source)
    names = [path.relative_to(source).as_posix() for path in files]

    destination = destination.expanduser().resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent
    )
    os.close(fd)
    temporary = Path(temporary_name)
    try:
        with ZipFile(temporary, "w", compression=ZIP_DEFLATED, compresslevel=9) as archive:
            for path, name in zip(files, names, strict=True):
                info = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                info.compress_type = ZIP_DEFLATED
                archive.writestr(
                    info,
                    path.read_bytes(),
                    compress_type=ZIP_DEFLATED,
                    compresslevel=9,
                )
        with ZipFile(temporary) as archive:
            if archive.testzip() is not None:
                raise OSError("L’archive ZIP générée est invalide.")
            if archive.namelist() != names:
                raise OSError("Le contenu de l’archive ZIP ne correspond pas au paquet.")
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)

    return app_id, version, names


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "output",
        type=Path,
        help="chemin du ZIP à remettre à l’interface Peergos d’application personnalisée",
    )
    args = parser.parse_args()
    app_id, version, files = build_app_zip(APP_SOURCE, args.output)
    print(f"Paquet prêt : {args.output.expanduser().resolve()}")
    print(f"{app_id} v{version} — {len(files)} fichiers : {', '.join(files)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
