/* Same-origin, read-only client for Peergos grants and granted-folder reads. */
(function installPeergosClient(global) {
  "use strict";

  const API = "/peergos-api/v0";
  const GRANTS_URL = `${API}/grants/`;
  const PERSISTENT_FOLDERS_URL = `${API}/folders/?persist=true`;
  const GRANT_ID_SEPARATORS = /[\\/\u0000-\u001f\u007f]/;
  const CONTROL_CHARACTERS = /[\u0000-\u001f\u007f]/;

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

  async function getJson(path) {
    let response;
    try {
      response = await global.fetch(path, {
        method: "GET",
        mode: "same-origin",
        credentials: "same-origin",
        redirect: "error",
        cache: "no-store",
        headers: { Accept: "application/json" },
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
    if (!response.ok) {
      const codeByStatus = {
        400: "invalid_request",
        401: "unauthorized",
        403: "forbidden",
        404: "not_found_or_stale",
      };
      throw clientError(codeByStatus[response.status] || "http_error", response.status);
    }

    try {
      return await response.json();
    } catch (_error) {
      throw clientError("invalid_response");
    }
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
    toUserMessage,
  });
})(window);
