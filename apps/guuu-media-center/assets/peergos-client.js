/* Same-origin, read-only client for Peergos grants and granted-folder reads. */
(function installPeergosClient(global) {
  "use strict";

  const API = "/peergos-api/v0";
  const GRANTS_URL = `${API}/grants/`;
  const PERSISTENT_FOLDERS_URL = `${API}/folders/?persist=true`;
  const GRANT_ID_SEPARATORS = /[\\/\u0000-\u001f\u007f]/;
  const CONTROL_CHARACTERS = /[\u0000-\u001f\u007f]/;
  const MAX_PREVIEW_BASE64_LENGTH = 1024 * 1024;
  const MAX_PREVIEW_RESPONSE_BYTES = MAX_PREVIEW_BASE64_LENGTH + 128;
  const STRICT_BASE64 = /^(?:[A-Za-z0-9+/]{4})*(?:[A-Za-z0-9+/]{2}==|[A-Za-z0-9+/]{3}=)?$/;
  const DATA_URI_PREVIEW = /^data:(image\/(?:png|jpeg|webp));base64,([A-Za-z0-9+/=]+)$/;

  function clientError(code, status) {
    const error = new Error(code);
    error.name = "PeergosClientError";
    error.code = code;
    error.status = status || 0;
    return error;
  }

  function isRecord(value) {
    return value !== null && typeof value === "object" && !Array.isArray(value);
  }

  function validateGrantId(grantId) {
    if (
      typeof grantId !== "string" ||
      grantId.length === 0 ||
      grantId === "." ||
      grantId === ".." ||
      GRANT_ID_SEPARATORS.test(grantId)
    ) {
      throw clientError("invalid_request");
    }
    return grantId;
  }

  function encodeSegment(segment) {
    try {
      return encodeURIComponent(segment);
    } catch (_error) {
      throw clientError("invalid_request");
    }
  }

  function validatePathSegments(pathSegments, requireFile) {
    if (!Array.isArray(pathSegments) || (requireFile && pathSegments.length === 0)) {
      throw clientError("invalid_request");
    }
    return pathSegments.map((segment) => {
      if (
        typeof segment !== "string" ||
        segment.length === 0 ||
        segment === "." ||
        segment === ".." ||
        segment.startsWith(".") ||
        segment.includes("/") ||
        segment.includes("\\") ||
        CONTROL_CHARACTERS.test(segment)
      ) {
        throw clientError("invalid_request");
      }
      return encodeSegment(segment);
    });
  }

  function folderUrl(grantId, pathSegments, requireFile) {
    const encodedGrantId = encodeSegment(validateGrantId(grantId));
    const encodedSegments = validatePathSegments(pathSegments, requireFile);
    return `${API}/folder/${encodedGrantId}/${encodedSegments.join("/")}`;
  }

  async function getGetResponse(path, accept) {
    let response;
    try {
      response = await global.fetch(path, {
        method: "GET",
        mode: "same-origin",
        credentials: "same-origin",
        redirect: "error",
        cache: "no-store",
        headers: { Accept: accept || "application/json" },
      });
    } catch (error) {
      if (error && error.name === "AbortError") {
        throw clientError("aborted");
      }
      throw clientError("network_error");
    }

    if (response && typeof response.url === "string" && response.url !== "") {
      try {
        if (new URL(response.url, global.location.href).origin !== global.location.origin) {
          throw clientError("cross_origin");
        }
      } catch (error) {
        if (error && error.name === "PeergosClientError") throw error;
        throw clientError("invalid_response");
      }
    }

    if (!response || !Number.isInteger(response.status) || typeof response.ok !== "boolean") {
      throw clientError("invalid_response");
    }
    return response;
  }

  function throwHttpError(response) {
    const codeByStatus = {
      400: "invalid_request",
      401: "unauthorized",
      403: "forbidden",
      404: "not_found_or_stale",
    };
    throw clientError(codeByStatus[response.status] || "http_error", response.status);
  }

  async function getJson(path) {
    const response = await getGetResponse(path, "application/json");
    if (!response.ok) {
      throwHttpError(response);
    }

    try {
      return await response.json();
    } catch (_error) {
      throw clientError("invalid_response");
    }
  }

  async function readBoundedText(response) {
    const lengthHeader = response.headers && typeof response.headers.get === "function"
      ? response.headers.get("Content-Length")
      : null;
    if (lengthHeader !== null && lengthHeader !== undefined && lengthHeader !== "") {
      if (!/^\d+$/.test(lengthHeader) || Number(lengthHeader) > MAX_PREVIEW_RESPONSE_BYTES) {
        return null;
      }
    }
    if (!response.body || typeof response.body.getReader !== "function") return null;

    const reader = response.body.getReader();
    const chunks = [];
    let total = 0;
    try {
      while (true) {
        const result = await reader.read();
        if (result.done) break;
        if (!(result.value instanceof Uint8Array)) {
          try {
            await reader.cancel();
          } catch (_error) {
            // The body is already being rejected; cancellation is best effort.
          }
          return null;
        }
        total += result.value.byteLength;
        if (total > MAX_PREVIEW_RESPONSE_BYTES) {
          try {
            await reader.cancel();
          } catch (_error) {
            // The body is already being rejected; cancellation is best effort.
          }
          return null;
        }
        chunks.push(result.value);
      }
    } catch (_error) {
      throw clientError("network_error");
    } finally {
      try {
        reader.releaseLock();
      } catch (_error) {
        // Some stream implementations release the lock when the stream closes.
      }
    }

    if (typeof global.TextDecoder !== "function") return null;
    const bytes = new Uint8Array(total);
    let offset = 0;
    for (const chunk of chunks) {
      bytes.set(chunk, offset);
      offset += chunk.byteLength;
    }
    try {
      return new global.TextDecoder("utf-8", { fatal: true }).decode(bytes);
    } catch (_error) {
      return null;
    }
  }

  function canonicalBase64(value) {
    if (
      typeof value !== "string" ||
      value.length === 0 ||
      value.length > MAX_PREVIEW_BASE64_LENGTH ||
      value.length % 4 !== 0 ||
      !STRICT_BASE64.test(value)
    ) {
      return null;
    }
    try {
      const binary = global.atob(value);
      if (global.btoa(binary) !== value) return null;
      return binary;
    } catch (_error) {
      return null;
    }
  }

  function imageMimeFromSignature(binary) {
    const byte = (index) => binary.charCodeAt(index);
    if (
      binary.length >= 24 &&
      byte(0) === 0x89 && byte(1) === 0x50 && byte(2) === 0x4e && byte(3) === 0x47 &&
      byte(4) === 0x0d && byte(5) === 0x0a && byte(6) === 0x1a && byte(7) === 0x0a &&
      byte(12) === 0x49 && byte(13) === 0x48 && byte(14) === 0x44 && byte(15) === 0x52
    ) {
      return "image/png";
    }
    if (binary.length >= 4 && byte(0) === 0xff && byte(1) === 0xd8 && byte(2) === 0xff) {
      return "image/jpeg";
    }
    if (
      binary.length >= 12 &&
      byte(0) === 0x52 && byte(1) === 0x49 && byte(2) === 0x46 && byte(3) === 0x46 &&
      byte(8) === 0x57 && byte(9) === 0x45 && byte(10) === 0x42 && byte(11) === 0x50
    ) {
      const riffSize = byte(4) + (byte(5) << 8) + (byte(6) << 16) + (byte(7) << 24);
      if ((riffSize >>> 0) === binary.length - 8) return "image/webp";
    }
    return null;
  }

  function safePreviewDataUri(value) {
    if (typeof value !== "string") return null;
    let base64 = value;
    let declaredMime = null;
    if (value.startsWith("data:")) {
      const match = DATA_URI_PREVIEW.exec(value);
      if (!match) return null;
      declaredMime = match[1];
      base64 = match[2];
    }
    const binary = canonicalBase64(base64);
    if (!binary) return null;
    const mime = imageMimeFromSignature(binary);
    if (!mime || (declaredMime && declaredMime !== mime)) return null;
    return `data:${mime};base64,${base64}`;
  }

  function parsePreviewText(text) {
    let value = text;
    if (text.startsWith('"')) {
      try {
        value = JSON.parse(text);
      } catch (_error) {
        return null;
      }
      if (typeof value !== "string") return null;
    }
    return safePreviewDataUri(value);
  }

  function normalizeGrants(value) {
    if (!Array.isArray(value)) throw clientError("invalid_response");
    const seen = new Set();
    return value.map((grant) => {
      if (
        !isRecord(grant) ||
        typeof grant.grantId !== "string" ||
        typeof grant.write !== "boolean" ||
        typeof grant.persist !== "boolean" ||
        typeof grant.stale !== "boolean" ||
        typeof grant.granted !== "number" ||
        !Number.isFinite(grant.granted)
      ) {
        throw clientError("invalid_response");
      }
      let grantId;
      try {
        grantId = validateGrantId(grant.grantId);
      } catch (_error) {
        throw clientError("invalid_response");
      }
      if (seen.has(grantId)) throw clientError("invalid_response");
      seen.add(grantId);
      if (!grant.stale && (typeof grant.path !== "string" || grant.path.length === 0)) {
        throw clientError("invalid_response");
      }
      if (
        grant.path !== undefined &&
        (typeof grant.path !== "string" || grant.path.length === 0 || CONTROL_CHARACTERS.test(grant.path))
      ) {
        throw clientError("invalid_response");
      }

      const normalized = {
        grantId,
        write: grant.write,
        persist: grant.persist,
        granted: grant.granted,
        stale: grant.stale,
      };
      if (typeof grant.path === "string") normalized.path = grant.path;
      return normalized;
    });
  }

  function normalizeNameList(value) {
    if (!Array.isArray(value)) throw clientError("invalid_response");
    const seen = new Set();
    return value.map((name) => {
      if (
        typeof name !== "string" ||
        name.length === 0 ||
        name === "." ||
        name === ".." ||
        name.startsWith(".") ||
        name.includes("/") ||
        name.includes("\\") ||
        CONTROL_CHARACTERS.test(name) ||
        seen.has(name)
      ) {
        throw clientError("invalid_response");
      }
      seen.add(name);
      return name;
    });
  }

  async function getGrants() {
    return normalizeGrants(await getJson(GRANTS_URL));
  }

  async function requestPersistentFolders() {
    return normalizeGrants(await getJson(PERSISTENT_FOLDERS_URL));
  }

  async function listFolder(grantId, pathSegments) {
    const listing = await getJson(folderUrl(grantId, pathSegments, false));
    if (!isRecord(listing)) throw clientError("invalid_response");
    const files = normalizeNameList(listing.files);
    const subFolders = normalizeNameList(listing.subFolders);
    const allNames = new Set(files);
    if (subFolders.some((name) => allNames.has(name))) throw clientError("invalid_response");
    return { files, subFolders };
  }

  async function getPreview(grantId, pathSegments) {
    const path = `${folderUrl(grantId, pathSegments, true)}?preview=true`;
    const response = await getGetResponse(path, "text/plain, application/json;q=0.9");
    if (response.status === 404) return null;
    if (!response.ok) throwHttpError(response);
    const text = await readBoundedText(response);
    if (text === null) return null;
    return parsePreviewText(text);
  }

  function mediaUrl(grantId, pathSegments) {
    return folderUrl(grantId, pathSegments, true);
  }

  function toUserMessage(error) {
    const code = error && typeof error.code === "string" ? error.code : "";
    switch (code) {
      case "aborted":
        return "La demande a été annulée.";
      case "invalid_request":
        return "Le chemin du dossier est invalide. Choisissez de nouveau le dossier.";
      case "unauthorized":
        return "La session Peergos doit être reconnectée.";
      case "forbidden":
        return "Peergos refuse l’accès à ce dossier. Vérifiez son autorisation de lecture.";
      case "not_found_or_stale":
        return "Le dossier est introuvable ou son autorisation est périmée. Actualisez les autorisations ou choisissez de nouveau le dossier.";
      case "invalid_response":
        return "Peergos a renvoyé une réponse invalide. Actualisez le module.";
      case "cross_origin":
        return "Peergos a tenté de rediriger la demande hors de son origine.";
      case "network_error":
        return "Peergos est temporairement inaccessible. Réessayez plus tard.";
      case "http_error":
        return "Peergos n’a pas pu terminer cette demande.";
      default:
        return "Une erreur est survenue pendant l’accès à la bibliothèque Peergos.";
    }
  }

  if (!global.GUUU || typeof global.GUUU !== "object") global.GUUU = {};
  global.GUUU.peergos = Object.freeze({
    getGrants,
    requestPersistentFolders,
    listFolder,
    mediaUrl,
    getPreview,
    toUserMessage,
  });
})(window);
