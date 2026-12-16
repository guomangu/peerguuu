"""Lot A package and loopback preview checks; no Peergos account is used."""

from __future__ import annotations

import json
import re
import shutil
import sys
import subprocess
import threading
import unittest
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen


PROJECT_ROOT = Path(__file__).resolve().parents[1]
APP_ROOT = PROJECT_ROOT / "apps" / "guuu-media-center"
ASSETS_ROOT = APP_ROOT / "assets"
PEERGOS_CLIENT = ASSETS_ROOT / "peergos-client.js"
APP_UI = ASSETS_ROOT / "app-ui.js"
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from provision_apps import local_app_manifest, local_app_package_files  # noqa: E402
from serve_mock_peergos import (  # noqa: E402
    AUDIO_NAME,
    GRANT_ID,
    SILENT_WAV,
    TINY_PNG_BASE64,
    MockPeergosState,
    PreviewReply,
    make_server,
)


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
        self.assertRegex(props["version"], r"^\d+\.\d+\.\d+$")
        self.assertIs(props["launchable"], True)
        self.assertEqual(local_app_manifest("guuu-media-center", APP_ROOT), ("guuumediacenter", props["version"]))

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
        ui_source = (ASSETS_ROOT / "app-ui.js").read_text(encoding="utf-8")
        self.assertNotRegex(ui_source, r"\bfetch\s*\(", "l’UI ne télécharge pas les octets média")
        self.assertNotRegex(ui_source, r"\b(?:Blob|createObjectURL|XMLHttpRequest)\b")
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
        self.assertEqual(grants[0]["grantId"], GRANT_ID)
        self.assertIs(grants[0]["persist"], True)
        self.assertIs(grants[0]["write"], False)

        with self.get(f"/peergos-api/v0/folder/{GRANT_ID}/") as response:
            listing = json.loads(response.read())
        self.assertEqual(listing["files"], [AUDIO_NAME])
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
        error.exception.close()


class SyntheticPeergosTreeTests(unittest.TestCase):
    def start_server(self, state: MockPeergosState):
        server = make_server(ASSETS_ROOT, state)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        def stop_server() -> None:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)
        self.addCleanup(stop_server)
        return server, f"http://127.0.0.1:{server.server_port}"

    def test_configurable_tree_handles_mixed_empty_files_only_and_encoded_names(self) -> None:
        folder = "Médias #100%"
        image = "Café #100% & Été.png"
        state = MockPeergosState(
            directories={
                (): {"files": ["Root only.mp3"], "subFolders": ["Empty Folder", folder]},
                ("Empty Folder",): {"files": [], "subFolders": []},
                (folder,): {"files": [image], "subFolders": []},
            },
            files={
                ("Root only.mp3",): b"synthetic-root-media",
                (folder, image): b"synthetic-image-original",
            },
            file_types={
                ("Root only.mp3",): "audio/mpeg",
                (folder, image): "image/png",
            },
        )
        server, base = self.start_server(state)

        with urlopen(f"{base}/peergos-api/v0/folder/{state.grant_id}/", timeout=2) as response:
            root = json.loads(response.read())
        self.assertEqual(root, {"files": ["Root only.mp3"], "subFolders": ["Empty Folder", folder]})
        self.assertEqual(len(state.requests), 1, "le listing ne parcourt pas les sous-dossiers en arrière-plan")

        empty_path = quote("Empty Folder", safe="")
        with urlopen(f"{base}/peergos-api/v0/folder/{state.grant_id}/{empty_path}", timeout=2) as response:
            empty = json.loads(response.read())
        self.assertEqual(empty, {"files": [], "subFolders": []})

        special_path = "/".join(quote(segment, safe="") for segment in (folder, image))
        with urlopen(f"{base}/peergos-api/v0/folder/{state.grant_id}/{special_path}", timeout=2) as response:
            self.assertEqual(response.headers.get_content_type(), "image/png")
            self.assertEqual(response.read(), b"synthetic-image-original")
        self.assertEqual(state.requests[-1]["segments"], (folder, image))
        self.assertIn("%23", special_path)
        self.assertIn("%25", special_path)
        self.assertIn("%C3%A9", special_path)

    def test_synthetic_preview_success_absence_and_forbidden_error(self) -> None:
        success = ("Photos", "Été #100%.png")
        absent = ("Photos", "Absent.png")
        forbidden = ("Photos", "Denied.png")
        state = MockPeergosState(
            directories={
                (): {"files": [], "subFolders": ["Photos"]},
                ("Photos",): {"files": [success[-1], absent[-1], forbidden[-1]], "subFolders": []},
            },
            previews={
                success: PreviewReply(body=TINY_PNG_BASE64),
                absent: None,
                forbidden: PreviewReply(status=403, body="forbidden", content_type="application/json"),
            },
        )
        _server, base = self.start_server(state)
        success_url = "/".join(quote(segment, safe="") for segment in success)

        with urlopen(f"{base}/peergos-api/v0/folder/{state.grant_id}/{success_url}?preview=true", timeout=2) as response:
            self.assertEqual(response.read().decode("ascii"), TINY_PNG_BASE64)
            self.assertEqual(response.headers.get_content_type(), "text/plain")
        self.assertEqual(state.requests[-1]["segments"], success)
        self.assertEqual(state.requests[-1]["query"], {"preview": ["true"]})

        absent_url = "/".join(quote(segment, safe="") for segment in absent)
        with self.assertRaises(HTTPError) as missing:
            urlopen(f"{base}/peergos-api/v0/folder/{state.grant_id}/{absent_url}?preview=true", timeout=2)
        self.assertEqual(missing.exception.code, 404)
        missing.exception.close()

        forbidden_url = "/".join(quote(segment, safe="") for segment in forbidden)
        with self.assertRaises(HTTPError) as denied:
            urlopen(f"{base}/peergos-api/v0/folder/{state.grant_id}/{forbidden_url}?preview=true", timeout=2)
        self.assertEqual(denied.exception.code, 403)
        denied.exception.close()


@unittest.skipUnless(shutil.which("node"), "Node.js est requis pour tester le client Peergos réel")
class PeergosClientContractTests(unittest.TestCase):
    def test_real_client_routes_grants_segments_media_and_errors_in_vm(self) -> None:
        self.assertTrue(PEERGOS_CLIENT.is_file(), "peergos-client.js doit être synchronisé avant ce test")
        node_driver = r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const clientPath = process.argv[1];
const calls = [];
let responsePlan = { status: 200, body: [] };
const location = new URL("http://preview.local/apps/guuu-media-center/assets/index.html");
const window = {
  location,
  fetch: async (url, options) => {
    calls.push({ url, options });
    const planned = responsePlan;
    return {
      url: `${location.origin}${url}`,
      status: planned.status,
      ok: planned.status >= 200 && planned.status < 300,
      json: async () => planned.body,
    };
  },
};
vm.runInNewContext(fs.readFileSync(clientPath, "utf8"), { window, URL });
const client = window.GUUU.peergos;
const setResponse = (status, body) => { responsePlan = { status, body }; };

(async () => {
  setResponse(200, [
    { grantId: "active root", path: "/Private Library", persist: true, write: false, granted: 100, stale: false },
    { grantId: "revoked-root", persist: true, write: false, granted: 50, stale: true },
  ]);
  const grants = await client.getGrants();
  assert.equal(calls.at(-1).url, "/peergos-api/v0/grants/");
  assert.equal(calls.at(-1).options.method, "GET");
  assert.equal(calls.at(-1).options.mode, "same-origin");
  assert.equal(calls.at(-1).options.credentials, "same-origin");
  assert.equal(calls.at(-1).options.redirect, "error");
  assert.equal(grants.length, 2);
  assert.equal(grants[0].grantId, "active root");
  assert.equal(grants[0].persist, true);
  assert.equal(grants[0].write, false);
  assert.equal(grants[0].stale, false);
  assert.equal(grants[1].stale, true);
  assert.equal(Object.hasOwn(grants[1], "path"), false);

  setResponse(200, []);
  assert.deepEqual(await client.requestPersistentFolders(), []);
  const pickerCall = calls.at(-1);
  assert.equal(pickerCall.url, "/peergos-api/v0/folders/?persist=true");
  assert.equal(pickerCall.options.method, "GET");
  assert.equal(pickerCall.url.includes("write=true"), false);
  assert.equal(Object.hasOwn(pickerCall.options, "write"), false);

  setResponse(200, { files: ["Track one.wav", "Été.mp3"], subFolders: ["東京 Mix"] });
  const listing = await client.listFolder("active root", ["Albums", "東京 Mix", "already%20encoded"]);
  assert.deepEqual(JSON.parse(JSON.stringify(listing)), {
    files: ["Track one.wav", "Été.mp3"],
    subFolders: ["東京 Mix"],
  });
  const listingCall = calls.at(-1);
  assert.equal(
    listingCall.url,
    "/peergos-api/v0/folder/active%20root/Albums/%E6%9D%B1%E4%BA%AC%20Mix/already%2520encoded",
  );
  assert.equal(listingCall.options.method, "GET");
  assert.equal(listingCall.options.mode, "same-origin");

  const beforeMediaUrl = calls.length;
  const mediaUrl = client.mediaUrl("active root", ["Musique", "Café 100%.wav"]);
  assert.equal(mediaUrl, "/peergos-api/v0/folder/active%20root/Musique/Caf%C3%A9%20100%25.wav");
  assert.equal(calls.length, beforeMediaUrl, "mediaUrl doit produire un chemin direct sans fetch des octets média");
  assert.equal(mediaUrl.startsWith("/peergos-api/v0/folder/"), true);
  assert.equal(/^(blob:|data:)/i.test(mediaUrl), false);

  for (const [status, code, messageFragment] of [
    [404, "not_found_or_stale", "périmée"],
    [403, "forbidden", "refuse l’accès"],
  ]) {
    setResponse(status, {});
    let caught;
    try { await client.listFolder("active root", []); } catch (error) { caught = error; }
    assert.ok(caught, `HTTP ${status} doit être remonté`);
    assert.equal(caught.code, code);
    assert.equal(caught.status, status);
    assert.match(client.toUserMessage(caught), new RegExp(messageFragment, "i"));
    assert.equal(calls.at(-1).options.method, "GET");
  }

  assert.ok(calls.every(({ url, options }) => url.startsWith("/peergos-api/v0/")));
  assert.ok(calls.every(({ options }) => options.method === "GET"));
  assert.ok(calls.every(({ url }) => !url.includes("/data/")));
})().catch((error) => {
  console.error(error && error.stack ? error.stack : error);
  process.exitCode = 1;
});
"""
        result = subprocess.run(
            [shutil.which("node") or "node", "-e", node_driver, str(PEERGOS_CLIENT)],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, 0, f"Node VM failure:\n{result.stdout}\n{result.stderr}")

    def test_list_folder_propagates_abort_signal_and_types_abort_error(self) -> None:
        self.assertTrue(PEERGOS_CLIENT.is_file(), "peergos-client.js doit être synchronisé avant ce test")
        node_driver = r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const clientPath = process.argv[1];
const calls = [];
let jsonReadStarted = false;
let bodyCanceled = false;
const location = new URL("http://preview.local/app/index.html");
const window = {
  location,
  fetch: async (url, options) => {
    calls.push({ url, options });
    return {
      url: `${location.origin}${url}`,
      status: 200,
      ok: true,
      json: () => new Promise((_resolve, reject) => {
        jsonReadStarted = true;
        const signal = options.signal;
        if (!signal) return;
        signal.addEventListener("abort", () => {
          bodyCanceled = true;
          reject(new DOMException("Aborted", "AbortError"));
        }, { once: true });
      }),
    };
  },
};
vm.runInNewContext(fs.readFileSync(clientPath, "utf8"), { window, URL });
const client = window.GUUU.peergos;

(async () => {
  const controller = new AbortController();
  const pending = client.listFolder("root", ["Slow Folder"], controller.signal);
  for (let attempt = 0; attempt < 20 && !jsonReadStarted; attempt += 1) await new Promise((resolve) => setImmediate(resolve));
  assert.equal(jsonReadStarted, true);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, "/peergos-api/v0/folder/root/Slow%20Folder");
  assert.equal(calls[0].options.signal, controller.signal, "listFolder transmet l’AbortSignal au GET Peergos");
  controller.abort();
  let caught;
  try { await pending; } catch (error) { caught = error; }
  assert.equal(caught && caught.code, "aborted");
  assert.equal(bodyCanceled, true, "l’annulation pendant le parsing JSON interrompt le corps");
  assert.equal(calls[0].options.method, "GET");
})().catch((error) => {
  console.error(error && error.stack ? error.stack : error);
  process.exitCode = 1;
});
""";
        result = subprocess.run(
            [shutil.which("node") or "node", "-e", node_driver, str(PEERGOS_CLIENT)],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, 0, f"Node listFolder abort VM failure:\n{result.stdout}\n{result.stderr}")

    def test_preview_api_encodes_paths_validates_signatures_and_bounds_streaming(self) -> None:
        self.assertTrue(PEERGOS_CLIENT.is_file(), "peergos-client.js doit être synchronisé avant ce test")
        node_driver = r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const { TextDecoder, TextEncoder } = require("node:util");

const clientPath = process.argv[1];
const calls = [];
let plan = { status: 200, text: "" };
const location = new URL("http://preview.local/app/index.html");
let streamCancels = 0;
let bodyAbortEvents = 0;
let pendingReadStarted = false;
const window = {
  location,
  TextDecoder,
  atob,
  btoa,
};
const context = vm.createContext({ window, URL });
const VmUint8Array = vm.runInContext("Uint8Array", context);
window.fetch = async (url, options) => {
  calls.push({ url, options });
  const selected = plan;
  if (selected.transportError) throw new TypeError("synthetic network failure");
  let body = null;
  if (!selected.noBody) {
    const chunks = selected.chunks || [selected.text || ""];
    body = {
      getReader() {
        let index = 0;
        return {
          async read() {
            if (selected.pendingRead) {
              pendingReadStarted = true;
              return new Promise((_resolve, reject) => {
                const signal = options.signal;
                if (!signal) return;
                signal.addEventListener("abort", () => {
                  bodyAbortEvents += 1;
                  streamCancels += 1;
                  reject(new DOMException("Aborted", "AbortError"));
                }, { once: true });
              });
            }
            if (index >= chunks.length) return { done: true };
            const value = new VmUint8Array(new TextEncoder().encode(chunks[index]));
            index += 1;
            return { done: false, value };
          },
          async cancel() { streamCancels += 1; },
          releaseLock() {},
        };
      },
    };
  }
  return {
    url: `${location.origin}${url}`,
    status: selected.status,
    ok: selected.status >= 200 && selected.status < 300,
    headers: { get(name) { return name.toLowerCase() === "content-length" ? selected.contentLength ?? null : null; } },
    body,
  };
};
vm.runInContext(fs.readFileSync(clientPath, "utf8"), context);
const client = window.GUUU.peergos;
const encode = (bytes) => Buffer.from(bytes).toString("base64");
const png = Buffer.from("89504e470d0a1a0a0000000d494844520000000100000001", "hex");
const jpeg = Buffer.from([0xff, 0xd8, 0xff, 0x00, 0x01]);
const webp = Buffer.from([0x52, 0x49, 0x46, 0x46, 0x04, 0x00, 0x00, 0x00, 0x57, 0x45, 0x42, 0x50]);

(async () => {
  const nameSegments = ["été", "Rock #100% cover.png"];
  const pngBase64 = encode(png);
  plan = { status: 200, text: pngBase64 };
  assert.equal(await client.getPreview("root #%", nameSegments), `data:image/png;base64,${pngBase64}`);
  assert.equal(calls.at(-1).url, "/peergos-api/v0/folder/root%20%23%25/%C3%A9t%C3%A9/Rock%20%23100%25%20cover.png?preview=true");
  assert.equal(calls.at(-1).options.method, "GET");
  assert.equal(calls.at(-1).options.mode, "same-origin");
  assert.equal(calls.at(-1).options.credentials, "same-origin");
  assert.equal(calls.at(-1).options.headers.Accept, "text/plain");

  const jpegBase64 = encode(jpeg);
  plan = { status: 200, text: jpegBase64 };
  assert.equal(await client.getPreview("root", ["Cover.jpg"]), `data:image/jpeg;base64,${jpegBase64}`);
  const webpBase64 = encode(webp);
  plan = { status: 200, text: webpBase64 };
  assert.equal(await client.getPreview("root", ["Cover.webp"]), `data:image/webp;base64,${webpBase64}`);

  plan = { status: 404, text: "" };
  assert.equal(await client.getPreview("root", ["missing.png"]), null);
  plan = { status: 200, text: "not base64" };
  assert.equal(await client.getPreview("root", ["malformed.png"]), null);
  plan = { status: 200, text: encode(Buffer.from("not an image")) };
  assert.equal(await client.getPreview("root", ["wrong-signature.png"]), null);
  plan = { status: 200, noBody: true };
  assert.equal(await client.getPreview("root", ["body-unavailable.png"]), null);

  plan = { status: 200, text: "x", contentLength: String(1024 * 1024 + 129), noBody: true };
  assert.equal(await client.getPreview("root", ["declared-too-large.png"]), null);
  plan = { status: 200, chunks: ["A".repeat(800_000), "A".repeat(300_000)] };
  assert.equal(await client.getPreview("root", ["stream-too-large.png"]), null);
  assert.equal(streamCancels, 1, "un flux au-delà de la limite est annulé");

  plan = { status: 403, text: "" };
  let forbidden;
  try { await client.getPreview("root", ["private.png"]); } catch (error) { forbidden = error; }
  assert.equal(forbidden && forbidden.code, "forbidden");
  assert.equal(forbidden && forbidden.status, 403);
  plan = { status: 400, text: "" };
  let badRequest;
  try { await client.getPreview("root", ["bad-request.png"]); } catch (error) { badRequest = error; }
  assert.equal(badRequest && badRequest.code, "invalid_request");
  assert.equal(badRequest && badRequest.status, 400);
  plan = { status: 200, transportError: true };
  let networkError;
  try { await client.getPreview("root", ["transport-error.png"]); } catch (error) { networkError = error; }
  assert.equal(networkError && networkError.code, "network_error");

  const controller = new AbortController();
  pendingReadStarted = false;
  plan = { status: 200, pendingRead: true };
  const pendingPreview = client.getPreview("root", ["abort-during-body.png"], controller.signal);
  for (let attempt = 0; attempt < 20 && !pendingReadStarted; attempt += 1) await new Promise((resolve) => setImmediate(resolve));
  assert.equal(pendingReadStarted, true);
  assert.equal(calls.at(-1).options.signal, controller.signal, "AbortSignal atteint le fetch Peergos same-origin");
  controller.abort();
  let aborted;
  try { await pendingPreview; } catch (error) { aborted = error; }
  assert.equal(aborted && aborted.code, "aborted");
  assert.equal(bodyAbortEvents, 1, "un abort annule aussi le reader du corps déjà commencé");
  assert.equal(streamCancels, 2, "le corps trop volumineux et le corps annulé sont tous deux interrompus");
  assert.ok(calls.every(({ url, options }) => url.startsWith("/peergos-api/v0/folder/")));
  assert.ok(calls.every(({ options }) => options.method === "GET"));
})().catch((error) => {
  console.error(error && error.stack ? error.stack : error);
  process.exitCode = 1;
});
""";
        result = subprocess.run(
            [shutil.which("node") or "node", "-e", node_driver, str(PEERGOS_CLIENT)],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, 0, f"Node preview VM failure:\n{result.stdout}\n{result.stderr}")


@unittest.skipUnless(shutil.which("node"), "Node.js est requis pour tester l’UI dans une VM")
class PeergosUiRuntimeTests(unittest.TestCase):
    def run_ui_scenario(self, mode: str) -> None:
        self.assertTrue(PEERGOS_CLIENT.is_file())
        self.assertTrue(APP_UI.is_file(), "app-ui.js doit être synchronisé avant ce test")
        node_driver = r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const clientPath = process.argv[1];
const uiPath = process.argv[2];
const mode = process.argv[3];
const ids = [
  "root-list", "sidebar", "sidebar-note", "menu-toggle", "sidebar-scrim",
  "choose-root-sidebar", "choose-root-main", "choose-root-inline", "loading-panel",
  "welcome-panel", "error-panel", "library-panel", "global-status", "error-message",
  "back-button",
  "retry-button", "breadcrumb-list", "root-eyebrow", "listing-title", "directory-summary",
  "search-inline", "entry-list", "directory-empty", "directory-empty-title", "directory-empty-copy",
  "listing-status", "listing-status-message", "retry-listing", "view-gallery", "view-list",
  "player-dialog", "player-title", "player-kind-label", "close-player", "player-loading",
  "player-message", "player-message-text", "retry-media", "video-player", "audio-player", "image-player",
  "info-dialog", "info-title", "info-name", "info-type", "info-path", "close-info",
];

class FakeElement {
  constructor(tagName, ownerDocument) {
    this.tagName = tagName.toUpperCase();
    this.ownerDocument = ownerDocument;
    this.children = [];
    this.attributes = Object.create(null);
    this.listeners = new Map();
    this.className = "";
    this.value = "";
    this.hidden = false;
    this.disabled = false;
    this.open = false;
    this.textContent = "";
    this.isConnected = true;
    this.pauseCalls = 0;
    this.loadCalls = 0;
    this.srcAssignments = [];
    this.scrollLeft = 0;
    this.offsetLeft = 0;
    this.parentElement = null;
    this.dataset = new Proxy(Object.create(null), {
      get: (target, key) => target[key],
      set: (target, key, value) => { target[key] = String(value); return true; },
    });
    this.classList = {
      add: (...names) => names.forEach((name) => this.setClass(name, true)),
      remove: (...names) => names.forEach((name) => this.setClass(name, false)),
      contains: (name) => this.classTokens().includes(name),
      toggle: (name, force) => {
        const enabled = force === undefined ? !this.classList.contains(name) : Boolean(force);
        this.setClass(name, enabled);
        return enabled;
      },
    };
  }
  classTokens() { return this.className.split(/\s+/).filter(Boolean); }
  setClass(name, enabled) {
    const tokens = new Set(this.classTokens());
    if (enabled) tokens.add(name); else tokens.delete(name);
    this.className = [...tokens].join(" ");
  }
  append(...nodes) { nodes.forEach((node) => { node.parentElement = this; node.isConnected = this.isConnected; this.children.push(node); }); }
  appendChild(node) { this.append(node); return node; }
  replaceChildren(...nodes) {
    const disconnect = (node) => { node.isConnected = false; node.children.forEach(disconnect); };
    this.children.forEach((child) => { child.parentElement = null; disconnect(child); });
    this.children = [];
    this.append(...nodes);
  }
  setAttribute(name, value) { this.attributes[name] = String(value); }
  getAttribute(name) {
    if (Object.hasOwn(this.attributes, name)) return this.attributes[name];
    if (name.startsWith("data-")) {
      const key = name.slice(5).replace(/-([a-z])/g, (_match, letter) => letter.toUpperCase());
      return Object.hasOwn(this.dataset, key) ? this.dataset[key] : null;
    }
    return null;
  }
  removeAttribute(name) {
    delete this.attributes[name];
    if (name.startsWith("data-")) {
      const key = name.slice(5).replace(/-([a-z])/g, (_match, letter) => letter.toUpperCase());
      delete this.dataset[key];
    }
    if (name === "src") this._src = "";
  }
  toggleAttribute(name, force) {
    const enabled = force === undefined ? !this.hasAttribute(name) : Boolean(force);
    if (enabled) this.setAttribute(name, ""); else this.removeAttribute(name);
    return enabled;
  }
  hasAttribute(name) { return this.getAttribute(name) !== null; }
  addEventListener(type, callback, options) {
    const listeners = this.listeners.get(type) || [];
    listeners.push({ callback, once: Boolean(options && options.once) });
    this.listeners.set(type, listeners);
  }
  async dispatch(type, extra = {}) {
    const listeners = this.listeners.get(type) || [];
    const pending = [];
    for (const listener of [...listeners]) {
      const event = { target: this, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; }, ...extra };
      const result = listener.callback(event);
      if (result && typeof result.then === "function") pending.push(result);
      if (listener.once) this.listeners.set(type, (this.listeners.get(type) || []).filter((item) => item !== listener));
    }
    await Promise.all(pending);
  }
  querySelector(selector) { return this.querySelectorAll(selector)[0] || null; }
  querySelectorAll(selector) {
    const matchesOne = (node, part) => {
      if (part === "span:last-child") return node.tagName === "SPAN" && node.parentElement && node.parentElement.children.at(-1) === node;
      const tag = part.match(/^[a-z][a-z0-9-]*/i);
      if (tag && node.tagName !== tag[0].toUpperCase()) return false;
      for (const [, className] of part.matchAll(/\.([a-z0-9_-]+)/gi)) if (!node.classList.contains(className)) return false;
      for (const [, attr, expected] of part.matchAll(/\[([a-z0-9_-]+)(?:="([^"]*)")?\]/gi)) {
        const value = node.getAttribute(attr);
        if (value === null || (expected !== undefined && value !== expected)) return false;
      }
      if (/:not\(:disabled\)/.test(part) && node.disabled) return false;
      return true;
    };
    const result = [];
    const visit = (node) => {
      for (const child of node.children) {
        if (selector.split(",").some((part) => matchesOne(child, part.trim()))) result.push(child);
        visit(child);
      }
    };
    visit(this);
    return result;
  }
  focus() { this.ownerDocument.activeElement = this; }
  pause() { this.pauseCalls += 1; }
  load() { this.loadCalls += 1; }
  showModal() { this.open = true; }
  close() { this.open = false; void this.dispatch("close"); }
  set src(value) { this._src = String(value); this.attributes.src = this._src; this.srcAssignments.push(this._src); }
  get src() { return this._src || ""; }
  getBoundingClientRect() {
    const left = this.offsetLeft - (this.parentElement && this.parentElement.classList.contains("row-track") ? this.parentElement.scrollLeft : 0);
    return { left, right: left + 100, width: 100, top: 0, bottom: 100, height: 100 };
  }
  contains(node) { return node === this || this.children.some((child) => child.contains(node)); }
  closest(selector) {
    let node = this;
    while (node) {
      if (node.ownerDocument && node.ownerDocument.matches(node, selector)) return node;
      node = node.parentElement;
    }
    return null;
  }
}

const document = {
  readyState: "complete",
  hidden: false,
  activeElement: null,
  listeners: new Map(),
  elements: new Map(),
  matches(node, selector) {
    const tag = selector.match(/^[a-z][a-z0-9-]*/i);
    if (tag && node.tagName !== tag[0].toUpperCase()) return false;
    for (const [, className] of selector.matchAll(/\.([a-z0-9_-]+)/gi)) if (!node.classList.contains(className)) return false;
    for (const [, attr, expected] of selector.matchAll(/\[([a-z0-9_-]+)(?:="([^"]*)")?\]/gi)) {
      const value = node.getAttribute(attr);
      if (value === null || (expected !== undefined && value !== expected)) return false;
    }
    if (/:not\(:disabled\)/.test(selector) && node.disabled) return false;
    return true;
  },
  addEventListener(type, callback) {
    const listeners = this.listeners.get(type) || [];
    listeners.push(callback);
    this.listeners.set(type, listeners);
  },
  getElementById(id) { return this.elements.get(id) || null; },
  createElement(tagName) { return new FakeElement(tagName, this); },
  async dispatch(type, extra = {}) {
    const event = { target: this, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; }, ...extra };
    for (const callback of this.listeners.get(type) || []) await callback(event);
    return event;
  },
};
for (const id of ids) {
  const tag = id === "audio-player" ? "audio" : id === "video-player" ? "video" : id === "search-inline" ? "input" : "div";
  document.elements.set(id, new FakeElement(tag, document));
}
document.body = new FakeElement("body", document);
document.elements.get("library-panel").append(document.elements.get("entry-list"));
const brandLink = document.createElement("a");
brandLink.className = "brand";
document.elements.get("sidebar").append(brandLink);
document.elements.get("sidebar-note").append(document.createElement("span"), document.createElement("span"));

const calls = [];
let grantReads = 0;
const grantId = "preview-root";
const featureMode = mode.startsWith("lotb-");
const listingRevokeMode = mode === "lotb-listing-revoke";
let grantAvailable = true;
const listingCalls = [];
const listingSignals = [];
const pendingListingResolvers = [];
const rootFiles = mode === "lotb-cache"
  ? Array.from({ length: 9 }, (_value, index) => `Image-${String(index + 1).padStart(2, "0")}.png`)
  : mode === "lotb-rows"
    ? ["Root #100%.jpg", "Root Poster.png"]
    : mode === "lotb-revoke" ? ["Cached.png", "Pending.png"] : ["Sample Audio.wav"];
const featureTree = {
  "[]": { files: rootFiles, subFolders: listingRevokeMode ? ["00 Empty", "Mix", "Répertoire #%", "Slow Folder"] : mode === "lotb-rows" || mode === "lotb-revoke" ? ["00 Empty", "Mix", "Répertoire #%"] : [] },
  '["00 Empty"]': { files: [], subFolders: [] },
  '["Mix"]': { files: ["Crème 100%.mp3", "Couverture.png"], subFolders: ["Nested #%"] },
  '["Répertoire #%"]': { files: ["Audio #100%.flac", "Clip #%.mkv"], subFolders: [] },
  '["Nested #%"]': { files: ["Poster #2%.png"], subFolders: [] },
  '["Slow Folder"]': { files: ["Late Movie.wav"], subFolders: [] },
};
const ioObservers = [];
const intersectionTraces = [];
class FakeIntersectionObserver {
  constructor(callback, options) { this.callback = callback; this.options = options; this.targets = []; this.disconnected = false; ioObservers.push(this); }
  observe(target) { this.targets.push(target); }
  unobserve(target) { this.targets = this.targets.filter((item) => item !== target); }
  disconnect() { this.disconnected = true; this.targets = []; }
  intersect() {
    if (!this.disconnected && this.targets.length) this.callback(this.targets.map((target) => ({ target, isIntersecting: true })), this);
  }
}
const intersectVisible = () => ioObservers.forEach((observer) => observer.intersect());
const intersectPreviewName = (name) => ioObservers.forEach((observer) => {
  if (observer.disconnected) return;
  const targets = observer.targets.filter((image) => {
    try { return JSON.parse(image.dataset.previewPath || "[]").at(-1) === name; } catch (_ignored) { return false; }
  });
  intersectionTraces.push({ name, matches: targets.length, disconnected: observer.disconnected });
  if (targets.length) observer.callback(targets.map((target) => ({ target, isIntersecting: true })), observer);
});
const previewCalls = [];
const previewSignals = [];
const pendingPreviewReads = [];
let maxPreviewConcurrent = 0;
let previewActive = 0;
const largePngBytes = Buffer.alloc(786_000);
Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]).copy(largePngBytes);
Buffer.from("IHDR", "ascii").copy(largePngBytes, 12);
const largePngBase64 = largePngBytes.toString("base64");
const tinyPngBase64 = Buffer.from("89504e470d0a1a0a0000000d494844520000000100000001", "hex").toString("base64");
const location = new URL("http://preview.local/apps/guuu-media-center/assets/index.html");
function response(status, body, url) {
  return { status, ok: status >= 200 && status < 300, url, json: async () => body };
}
function previewResponse(text, url, signal, pending) {
  const bytes = new Uint8Array(Buffer.from(text, "utf8"));
  let readCount = 0;
  let released = false;
  const release = () => { if (!released) { released = true; previewActive -= 1; } };
  return {
    status: 200,
    ok: true,
    url,
    headers: { get(name) { return name.toLowerCase() === "content-length" ? String(bytes.length) : null; } },
    body: {
      getReader() {
        return {
          read() {
            if (pending && readCount === 0) {
              readCount += 1;
              return new Promise((resolve, reject) => {
                const onAbort = () => { release(); reject(new DOMException("Aborted", "AbortError")); };
                if (signal) signal.addEventListener("abort", onAbort, { once: true });
                pendingPreviewReads.push({ signal, resolve, reject, release });
              });
            }
            if (readCount++ === 0) return Promise.resolve({ done: false, value: bytes });
            release();
            return Promise.resolve({ done: true });
          },
          cancel() { release(); return Promise.resolve(); },
          releaseLock() {},
        };
      },
    },
  };
}
const window = {
  document,
  location,
  requestAnimationFrame(callback) { callback(); },
  matchMedia() { return { matches: false }; },
  addEventListener() {},
  scrollY: 0,
  scrollTo(_x, y) { this.scrollY = y; },
  IntersectionObserver: FakeIntersectionObserver,
  AbortController,
  TextDecoder,
  atob,
  btoa,
  fetch: async (url, options) => {
    calls.push({ url, options });
    if (url === "/peergos-api/v0/grants/") {
      grantReads += 1;
      const revoked = mode === "revoked" && grantReads > 1;
      if (featureMode && !grantAvailable) return response(200, [], `${location.origin}${url}`);
      const grant = revoked
        ? { grantId, persist: true, write: false, granted: 100, stale: true }
        : { grantId, path: "/Private Library", persist: true, write: false, granted: 100, stale: false };
      return response(200, [grant], `${location.origin}${url}`);
    }
    if (url.startsWith(`/peergos-api/v0/folder/${grantId}/`)) {
      const parsed = new URL(url, location.origin);
      const prefix = `/peergos-api/v0/folder/${grantId}/`;
      const segments = parsed.pathname.slice(prefix.length).split("/").filter(Boolean).map(decodeURIComponent);
      if (parsed.searchParams.get("preview") === "true") {
        previewCalls.push(segments.slice());
        previewSignals.push(options.signal);
        previewActive += 1;
        maxPreviewConcurrent = Math.max(maxPreviewConcurrent, previewActive);
        const name = segments.at(-1);
        const pending = mode === "lotb-revoke" && name === "Pending.png" && previewCalls.filter((path) => path.at(-1) === name).length === 1;
        const text = mode === "lotb-cache" ? largePngBase64 : tinyPngBase64;
        return previewResponse(text, `${location.origin}${url}`, options.signal, pending);
      }
      listingCalls.push(segments.slice());
      if (listingRevokeMode && JSON.stringify(segments) === '["Slow Folder"]') {
        listingSignals.push(options.signal);
        return new Promise((resolve) => pendingListingResolvers.push((lateBody) => resolve(lateBody)));
      }
      const listing = featureMode ? featureTree[JSON.stringify(segments)] : { files: ["Sample Audio.wav"], subFolders: [] };
      if (!listing) return response(404, { error: "not-found" }, `${location.origin}${url}`);
      return response(200, listing, `${location.origin}${url}`);
    }
    throw new Error(`Unexpected mock request: ${url}`);
  },
};
const context = { window, URL };
context.Uint8Array = Uint8Array;
vm.runInNewContext(fs.readFileSync(clientPath, "utf8"), context);
const uiSource = fs.readFileSync(uiPath, "utf8").replace(
  "  function initialize() {",
  "  global.__testApi = { state, ui, renderRows, loadDirectory, toggleRow, updateView, navigateTo, openInfo, openMedia, saveLocationSession, restoreLocationSession, purgeGrantData, requestPreview, handleGridNavigation };\n  function initialize() {",
);
vm.runInNewContext(uiSource, context);
const api = window.__testApi;
const byId = (id) => document.getElementById(id);
let waitNumber = 0;
const waitFor = async (predicate) => {
  const currentWait = ++waitNumber;
  for (let attempt = 0; attempt < 40; attempt += 1) {
    if (predicate()) return;
    await new Promise((resolve) => setImmediate(resolve));
  }
  const pendingJobs = [...(api.state.previewJobsByGrant.get(grantId) || [])].map((job) => ({ path: job.pathSegments, aborted: job.controller.signal.aborted }));
  assert.fail(`Timed out waiting for synthetic UI state #${currentWait}; listings=${JSON.stringify(listingCalls)} previews=${JSON.stringify(previewCalls.map((path) => path.at(-1)))} triggers=${JSON.stringify(intersectionTraces)} entryRows=${byId("entry-list").children.length} grantAvailable=${grantAvailable} active=${api.state.previewActive} cache=${JSON.stringify([...api.state.previewCache.entries()].map(([key, value]) => [key, typeof value, value?.length]))} inflight=${JSON.stringify([...api.state.previewInflight.keys()])} queue=${api.state.previewQueue.length} jobs=${JSON.stringify(pendingJobs)} observers=${JSON.stringify(api.state.previewObservers.map((observer) => ({ connected: !observer.disconnected, targets: observer.targets.map((image) => image.dataset.previewPath) })))} imgs=${JSON.stringify(byId("entry-list").querySelectorAll("img.preview-image").map((image) => ({ name: image.closest(".entry-card")?.dataset.cardName, path: image.dataset.previewPath, src: image.src.length, connected: image.isConnected })))}`);
};

(async () => {
  await waitFor(() => featureMode ? byId("entry-list").children.length > 0 : byId("entry-list").children.length === 1);
  if (featureMode) {
    const entries = byId("entry-list");
    const textOf = (node) => [node.textContent, ...node.children.map(textOf)].filter(Boolean).join(" ");
    const rowNamed = (name) => entries.querySelectorAll(".directory-row").find((row) => row.querySelector(".row-title-text")?.textContent === name);
    const rowFileCards = (row) => row.querySelectorAll(".entry-card").map((card) => card.dataset.cardName);
    const tick = () => new Promise((resolve) => setImmediate(resolve));
    const trigger = (name) => intersectPreviewName(name);

    if (mode === "lotb-rows") {
      await waitFor(() => listingCalls.some((path) => JSON.stringify(path) === '["Mix"]') && rowNamed("Mix")?.querySelector(".row-toggle")?.getAttribute("aria-expanded") === "true");
      assert.deepEqual(listingCalls, [[], ["00 Empty"], ["Mix"]], "le scan initial s’arrête au premier dossier non vide");
      assert.equal(calls.some((call) => call.url.includes("Nested")), false, "aucune exploration récursive automatique");
      assert.deepEqual(entries.querySelectorAll(".directory-row").map((row) => row.dataset.rowKey), [
        '["folder","00 Empty"]', '["folder","Mix"]', '["folder","Répertoire #%"]', '["files"]',
      ]);
      assert.equal(rowNamed("Mix").querySelector(".row-toggle").getAttribute("aria-expanded"), "true");
      assert.equal(rowNamed("00 Empty").querySelector(".row-toggle").getAttribute("aria-expanded"), "false");
      assert.deepEqual(new Set(rowFileCards(rowNamed("Mix"))), new Set(["Nested #%", "Crème 100%.mp3", "Couverture.png"]));

      await rowNamed("00 Empty").querySelector(".row-toggle").dispatch("click");
      assert.equal(rowNamed("00 Empty").querySelector(".row-toggle").getAttribute("aria-expanded"), "true");
      assert.equal(rowNamed("Mix").querySelector(".row-toggle").getAttribute("aria-expanded"), "true", "les accordéons gardent un état indépendant");
      assert.match(textOf(rowNamed("00 Empty")), /Ce dossier ne contient aucun élément visible/);
      await rowNamed("00 Empty").querySelector(".row-toggle").dispatch("click");

      const mixTrack = rowNamed("Mix").querySelector(".row-track");
      const galleryNames = rowFileCards(rowNamed("Mix"));
      await byId("view-list").dispatch("click");
      assert.equal(rowNamed("Mix").querySelector(".row-track").classList.contains("is-list"), true);
      assert.deepEqual(rowFileCards(rowNamed("Mix")), galleryNames, "Galerie et Liste gardent les mêmes entrées");
      await byId("view-gallery").dispatch("click");

      byId("search-inline").value = "crème";
      await byId("search-inline").dispatch("input");
      assert.deepEqual(entries.querySelectorAll(".entry-title").map((title) => title.textContent), ["Crème 100%.mp3"]);
      byId("search-inline").value = "";
      await byId("search-inline").dispatch("input");

      const strangeRow = rowNamed("Répertoire #%");
      const strangeOpen = strangeRow.querySelector(".row-action");
      entries.querySelectorAll(".directory-row").find((row) => row.dataset.rowKey === '["folder","Mix"]')
        .querySelector(".row-track").scrollLeft = 77;
      strangeOpen.focus();
      window.scrollY = 321;
      await strangeOpen.dispatch("click");
      await waitFor(() => byId("listing-title").textContent === "Répertoire #%"
        && entries.querySelectorAll(".entry-card").some((card) => card.dataset.cardName === "Audio #100%.flac"));
      const encodedRequest = calls.find((call) => call.url.includes("R%C3%A9pertoire%20%23%25"));
      assert.ok(encodedRequest, "les segments accents/espace/#/% sont encodés une seule fois dans le listing");
      assert.equal(encodedRequest.url.includes("%2523"), false);
      const audioCard = entries.querySelectorAll(".entry-card").find((card) => card.dataset.cardName === "Audio #100%.flac");
      assert.ok(audioCard, `carte fichier introuvable; listings=${JSON.stringify(listingCalls)} rows=${JSON.stringify(entries.querySelectorAll(".directory-row").map((row) => ({ key: row.dataset.rowKey, cards: row.querySelectorAll(".entry-card").map((card) => card.dataset.cardName) })))}`);
      await audioCard.querySelector(".entry-info").dispatch("click");
      assert.equal(byId("info-name").textContent, "Audio #100%.flac");
      assert.equal(byId("info-path").textContent, "Répertoire #% / Audio #100%.flac");
      await byId("back-button").dispatch("click");
      assert.equal(byId("info-dialog").open, false, "Retour ferme la fiche avant de remonter");
      assert.equal(byId("listing-title").textContent, "Répertoire #%");
      const callsBeforeMedia = calls.length;
      await audioCard.querySelector(".entry-open").dispatch("click");
      const expectedMedia = `${location.origin}/peergos-api/v0/folder/${grantId}/R%C3%A9pertoire%20%23%25/Audio%20%23100%25.flac`;
      assert.equal(byId("audio-player").src, expectedMedia, "lecture directe sur URL du grant, segments encodés une fois");
      assert.equal(calls.length, callsBeforeMedia, "ouvrir le média ne déclenche aucun fetch/blob du contenu");
      await byId("back-button").dispatch("click");
      assert.equal(byId("player-dialog").open, false, "Retour ferme le lecteur avant de remonter");
      assert.equal(byId("listing-title").textContent, "Répertoire #%");
      const videoCard = entries.querySelectorAll(".entry-card").find((card) => card.dataset.cardName === "Clip #%.mkv");
      assert.ok(videoCard, "les extensions vidéo courantes sont proposées à l’ouverture native");
      await videoCard.querySelector(".entry-open").dispatch("click");
      assert.equal(byId("video-player").src, `${location.origin}/peergos-api/v0/folder/${grantId}/R%C3%A9pertoire%20%23%25/Clip%20%23%25.mkv`);
      byId("video-player").error = { code: 4, message: "" };
      await byId("video-player").dispatch("error");
      await waitFor(() => byId("player-message-text").textContent.includes("MediaError 4"));
      assert.match(byId("player-message-text").textContent, /format non pris en charge/i);
      assert.equal(byId("retry-media").hidden, false, "l’échec de codec propose une reprise manuelle");
      await byId("back-button").dispatch("click");
      assert.equal(byId("player-dialog").open, false, "Retour ferme le lecteur en erreur");
      await byId("back-button").dispatch("click");
      await waitFor(() => byId("listing-title").textContent === "Private Library");
      assert.equal(window.scrollY, 321, "le retour restaure le défilement de page");
      const restoredMixTrack = rowNamed("Mix").querySelector(".row-track");
      assert.equal(restoredMixTrack.scrollLeft, 77, "le retour restaure l’ancre horizontale de rangée");
      assert.equal(document.activeElement.dataset.focusKey, strangeOpen.dataset.focusKey, "le focus revient à l’action d’ouverture");

      const rootFilesRow = entries.querySelectorAll(".directory-row").find((row) => row.dataset.rowKey === '["files"]');
      if (rootFilesRow.querySelector(".row-toggle").getAttribute("aria-expanded") !== "true") {
        await rootFilesRow.querySelector(".row-toggle").dispatch("click");
      }
      const posterCard = entries.querySelectorAll(".entry-card").find((card) => card.dataset.cardName === "Root Poster.png");
      assert.ok(posterCard);
      const cardPreview = posterCard.querySelector("img.preview-image");
      assert.equal(cardPreview.src.startsWith("http"), false, "une vignette ne reçoit jamais l’URL complète du média");
      const callsBeforeImageOpen = calls.length;
      await posterCard.querySelector(".entry-open").dispatch("click");
      assert.equal(byId("image-player").src, `${location.origin}/peergos-api/v0/folder/${grantId}/Root%20Poster.png`, "l’original image est affecté au lecteur uniquement après clic");
      assert.equal(calls.length, callsBeforeImageOpen, "l’ouverture plein format reste une URL directe, sans fetch applicatif");
      await byId("close-player").dispatch("click");

      const mixCards = rowNamed("Mix").querySelectorAll(".entry-card");
      const firstAction = mixCards[0].querySelector(".entry-open") || mixCards[0].querySelector(".entry-info");
      const secondAction = mixCards[1].querySelector(".entry-open") || mixCards[1].querySelector(".entry-info");
      firstAction.focus();
      const arrow = await document.dispatch("keydown", { target: firstAction, key: "ArrowRight" });
      assert.equal(arrow.defaultPrevented, true);
      assert.equal(document.activeElement, secondAction, "flèche droite déplace le focus à la carte voisine");
      const beforeInputFocus = document.activeElement;
      const inputArrow = await document.dispatch("keydown", { target: byId("search-inline"), key: "ArrowRight" });
      assert.equal(inputArrow.defaultPrevented, false, "les flèches dans la recherche ne sont pas interceptées");
      assert.equal(document.activeElement, beforeInputFocus);

      const listingCount = listingCalls.length;
      assert.equal(listingCalls.some((path) => path.length > 1), false, "aucun listing récursif au-delà du dossier explicitement ouvert");
      assert.ok(listingCount >= 4);
      return;
    }

    if (mode === "lotb-cache") {
      await waitFor(() => entries.querySelectorAll(".directory-row").some((row) => row.dataset.rowKey === '["files"]'));
      const fileRow = entries.querySelectorAll(".directory-row").find((row) => row.dataset.rowKey === '["files"]');
      assert.ok(fileRow, "les fichiers seuls ont une rangée virtuelle directe");
      assert.equal(fileRow.querySelector(".row-title-text").textContent, "Private Library", "une racine fichiers-seuls porte le nom de la racine");
      const images = () => entries.querySelectorAll("img.preview-image");
      assert.equal(images().length, 9);
      assert.ok(images().every((image) => image.src === ""), "les vignettes ne chargent rien avant visibilité");
      assert.equal(previewCalls.length, 0);
      for (const name of rootFiles.slice(0, 8)) trigger(name);
      await waitFor(() => previewCalls.length === 8 && images().filter((image) => image.src.startsWith("data:image/png;base64,")).length === 8);
      assert.ok(images().every((image) => image.src === "" || image.src.startsWith("data:image/")), "aucune image de carte ne reçoit l’URL originale");
      assert.ok(maxPreviewConcurrent <= 2, "la concurrence des miniatures est plafonnée à deux");

      api.renderRows();
      trigger(rootFiles[0]); // cache hit: promotion LRU
      trigger(rootFiles[8]); // dépasse le budget: l’entrée la moins récente est évincée
      await waitFor(() => previewCalls.length === 9 && api.state.previewActive === 0);
      assert.equal(images().filter((image) => image.src.startsWith("data:image/png;base64,")).length, 2,
        "seules les vignettes visibles déclenchées sont hydratées; les autres restent paresseuses");
      assert.ok(api.state.previewCacheSize <= 8 * 1024 * 1024, "le cache URI global reste sous 8 MiB");
      api.renderRows();
      trigger(rootFiles[0]);
      trigger(rootFiles[1]);
      await waitFor(() => previewCalls.length === 10);
      assert.equal(previewCalls.filter((path) => path.at(-1) === rootFiles[0]).length, 1, "le hit a promu l’entrée la plus ancienne");
      assert.equal(previewCalls.filter((path) => path.at(-1) === rootFiles[1]).length, 2, "la LRU a évincé la deuxième entrée au-delà des 8 MiB");
      return;
    }

    if (mode === "lotb-revoke") {
      await waitFor(() => listingCalls.some((path) => JSON.stringify(path) === '["Mix"]'));
      const fileRow = entries.querySelectorAll(".directory-row").find((row) => row.dataset.rowKey === '["files"]');
      assert.ok(fileRow, `rangée fichiers introuvable; rows=${JSON.stringify(entries.querySelectorAll(".directory-row").map((row) => ({ key: row.dataset.rowKey, title: row.querySelector(".row-title-text")?.textContent })))}`);
      assert.deepEqual(api.state.listing.files, ["Cached.png", "Pending.png"]);
      assert.deepEqual(api.state.listing.subFolders, ["00 Empty", "Mix", "Répertoire #%"]);
      assert.deepEqual(entries.querySelectorAll(".directory-row").map((row) => row.dataset.rowKey), ['["folder","00 Empty"]', '["folder","Mix"]', '["folder","Répertoire #%"]', '["files"]']);
      await fileRow.querySelector(".row-toggle").dispatch("click");
      await waitFor(() => entries.querySelectorAll("img.preview-image").some((image) => image.dataset.previewPath && JSON.parse(image.dataset.previewPath).at(-1) === "Pending.png"));
      trigger("Cached.png");
      await waitFor(() => previewCalls.filter((path) => path.at(-1) === "Cached.png").length === 1 && entries.querySelectorAll("img.preview-image").some((image) => image.dataset.grantId === grantId && image.src.startsWith("data:image/")));
      trigger("Pending.png");
      await waitFor(() => pendingPreviewReads.length === 1);
      const oldImages = entries.querySelectorAll("img.preview-image");
      const cachedImage = oldImages.find((image) => image.closest(".entry-card")?.dataset.cardName === "Cached.png");
      const pendingImage = oldImages.find((image) => image.closest(".entry-card")?.dataset.cardName === "Pending.png");
      assert.ok(cachedImage.src.startsWith("data:image/"));
      assert.equal(pendingImage.src, "");

      grantAvailable = false;
      await document.dispatch("visibilitychange");
      await waitFor(() => byId("welcome-panel").hidden === false);
      assert.equal(previewSignals.find((signal, index) => previewCalls[index].at(-1) === "Pending.png").aborted, true, "la révocation annule le GET preview déjà engagé");
      assert.equal(cachedImage.src, "", "la révocation retire la vignette déjà chargée");
      assert.equal(pendingImage.src, "", "aucune vignette en vol n’est appliquée après révocation");
      assert.equal(entries.querySelectorAll("img.preview-image").length, 0, "le DOM dérivé du grant est purgé");
      assert.equal(api.state.previewCacheSize, 0, "la révocation libère le budget des aperçus");

      await waitFor(() => api.state.previewActive === 0);
      assert.equal(pendingImage.src, "", "la résolution tardive reste invalidée");
      grantAvailable = true; // même ID réautorisé
      await document.dispatch("visibilitychange");
      await waitFor(() => entries.querySelectorAll(".directory-row").some((row) => row.dataset.rowKey === '["files"]')
        && api.state.expandedRows.has('["folder","Mix"]'));
      const currentFileRow = () => entries.querySelectorAll(".directory-row").find((row) => row.dataset.rowKey === '["files"]');
      if (currentFileRow().querySelector(".row-toggle").getAttribute("aria-expanded") !== "true") {
        await currentFileRow().querySelector(".row-toggle").dispatch("click");
      }
      await waitFor(() => currentFileRow().querySelectorAll("img.preview-image").length === 2);
      assert.equal(api.state.previewCache.size, 0, "aucune entrée du précédent grant ne subsiste");
      const observedNames = ioObservers.filter((observer) => !observer.disconnected)
        .flatMap((observer) => observer.targets.map((image) => JSON.parse(image.dataset.previewPath || "[]").at(-1)));
      assert.ok(observedNames.includes("Cached.png") && observedNames.includes("Pending.png"),
        `les nouvelles vignettes doivent attendre leur visibilité; observed=${JSON.stringify(observedNames)}`);
      trigger("Cached.png");
      trigger("Pending.png");
      await waitFor(() => previewCalls.length >= 4 && api.state.previewActive === 0);
      assert.equal(previewCalls.filter((path) => path.at(-1) === "Cached.png").length, 2, "un grant réactivé refait les aperçus purgés");
      assert.equal(previewCalls.filter((path) => path.at(-1) === "Pending.png").length, 2);
      assert.ok(currentFileRow().querySelectorAll("img.preview-image").every((image) => image.src.startsWith("data:image/")));
      return;
    }

    if (mode === "lotb-listing-revoke") {
      await waitFor(() => listingCalls.some((path) => JSON.stringify(path) === '["Mix"]')
        && api.state.expandedRows.has('["folder","Mix"]'));
      assert.equal(listingCalls.some((path) => JSON.stringify(path) === '["Slow Folder"]'), false,
        "le dossier lent n’est pas exploré avant ouverture explicite");
      await rowNamed("Slow Folder").querySelector(".row-action").dispatch("click");
      await waitFor(() => pendingListingResolvers.length === 1);
      const listingSignal = listingSignals.at(-1);
      assert.ok(listingSignal, "le listing direct reçoit un AbortSignal");
      assert.equal(listingSignal.aborted, false);
      assert.equal(JSON.stringify(api.state.segments), '["Slow Folder"]');
      assert.equal(byId("listing-title").textContent, "Slow Folder");

      grantAvailable = false;
      await document.dispatch("visibilitychange");
      await waitFor(() => byId("welcome-panel").hidden === false);
      assert.equal(listingSignal.aborted, true, "la révocation annule le listing en vol du grant");
      assert.equal(api.state.currentGrant, null);
      assert.equal(api.state.folderCache.size, 0, "les listings du grant révoqué sont purgés");
      assert.equal(entries.children.length, 0);

      pendingListingResolvers.shift()(response(200, { files: ["Late Movie.wav"], subFolders: [] },
        `${location.origin}/peergos-api/v0/folder/${grantId}/Slow%20Folder`));
      await tick();
      await tick();
      assert.equal(api.state.folderCache.size, 0, "une réponse réussie tardive ne repeuple pas le cache");
      assert.equal(api.state.folderInflight.size, 0);
      assert.equal(entries.children.length, 0, "aucune entrée tardive n’est rendue après révocation");
      assert.equal(byId("listing-title").textContent, "Dossier");
      assert.equal(byId("welcome-panel").hidden, false);
      return;
    }
  }
  assert.equal(grantReads, 1, "le démarrage doit lire les grants une fois");
  assert.deepEqual(calls.map((call) => call.url), [
    "/peergos-api/v0/grants/",
    `/peergos-api/v0/folder/${grantId}/`,
  ]);
  assert.ok(calls.every((call) => call.options.method === "GET"));

  await byId("entry-list").querySelector(".entry-open").dispatch("click");
  const audio = byId("audio-player");
  const expectedMediaUrl = `${location.origin}/peergos-api/v0/folder/${grantId}/Sample%20Audio.wav`;
  assert.equal(audio.src, expectedMediaUrl, "le lecteur natif reçoit directement l’URL du grant");
  assert.deepEqual(audio.srcAssignments, [expectedMediaUrl]);
  assert.equal(byId("player-dialog").open, true);
  assert.equal(calls.length, 2, "la construction de l’URL média ne télécharge pas le média");

  await audio.dispatch("error");
  await waitFor(() => grantReads === 2);

  if (mode === "revoked") {
    await waitFor(() => byId("welcome-panel").hidden === false);
    assert.equal(grantReads, 2, "une seule relecture des grants après erreur média");
    assert.equal(byId("player-dialog").open, false, "le lecteur est fermé après révocation");
    assert.equal(audio.hidden, true);
    assert.equal(audio.src, "", "la source média est retirée");
    assert.ok(audio.pauseCalls > 0);
    assert.ok(audio.loadCalls >= 3, "la ressource du lecteur est invalidée après révocation");
    assert.equal(byId("entry-list").children.length, 0, "les entrées dérivées sont effacées");
    assert.equal(byId("breadcrumb-list").children.length, 0);
    assert.equal(byId("listing-title").textContent, "Dossier");
    assert.equal(byId("search-inline").value, "");
    assert.equal(byId("retry-media").hidden, true);
    assert.match(byId("global-status").textContent, /autorisation n’est plus active/i);
  } else {
    assert.equal(mode, "active");
    await waitFor(() => byId("retry-media").hidden === false);
    assert.equal(grantReads, 2, "un seul contrôle de grant après erreur média");
    assert.equal(byId("player-dialog").open, true, "le lecteur reste ouvert si le grant est actif");
    assert.equal(audio.src, "", "aucune nouvelle lecture n’est lancée automatiquement");
    assert.equal(audio.hidden, true);
    assert.match(byId("player-message-text").textContent, /absent ou le média est incompatible/i);
    assert.equal(calls.length, 3, "aucune requête média ou retry automatique");

    await byId("retry-media").dispatch("click");
    await waitFor(() => audio.src === expectedMediaUrl && audio.srcAssignments.length === 2);
    assert.equal(grantReads, 2);
    assert.equal(calls.length, 3, "la reprise manuelle réutilise l’URL native sans fetch/blob");
  }

  assert.ok(calls.every((call) => call.url.startsWith("/peergos-api/v0/")));
  assert.ok(calls.every((call) => call.options.method === "GET"));
})().catch((error) => {
  console.error(error && error.stack ? error.stack : error);
  process.exitCode = 1;
});
""";
        result = subprocess.run(
            [shutil.which("node") or "node", "-e", node_driver, str(PEERGOS_CLIENT), str(APP_UI), mode],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, 0, f"Node UI VM ({mode}) failure:\n{result.stdout}\n{result.stderr}")

    def test_revoked_grant_closes_player_and_discards_derived_listing(self) -> None:
        self.run_ui_scenario("revoked")

    def test_active_grant_offers_only_a_manual_media_retry(self) -> None:
        self.run_ui_scenario("active")

    def test_lot_b_directory_rows_navigation_and_focus_contracts(self) -> None:
        self.run_ui_scenario("lotb-rows")

    def test_lot_b_preview_cache_budget_and_lru_eviction(self) -> None:
        self.run_ui_scenario("lotb-cache")

    def test_lot_b_revocation_purges_cached_and_inflight_previews(self) -> None:
        self.run_ui_scenario("lotb-revoke")

    def test_lot_b_revocation_aborts_pending_folder_listing(self) -> None:
        self.run_ui_scenario("lotb-listing-revoke")


if __name__ == "__main__":
    unittest.main()
