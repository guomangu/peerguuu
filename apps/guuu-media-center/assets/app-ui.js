(function startGuuuMediaCenter(global) {
  "use strict";

  const document = global.document;
  const peergos = global.GUUU && global.GUUU.peergos;
  const byId = (id) => document.getElementById(id);
  const ui = {
    rootList: byId("root-list"),
    sidebar: byId("sidebar"),
    sidebarNote: byId("sidebar-note"),
    menuToggle: byId("menu-toggle"),
    scrim: byId("sidebar-scrim"),
    chooseButtons: [byId("choose-root-sidebar"), byId("choose-root-main"), byId("choose-root-inline")],
    statePanels: [byId("loading-panel"), byId("welcome-panel"), byId("error-panel")],
    library: byId("library-panel"),
    globalStatus: byId("global-status"),
    errorMessage: byId("error-message"),
    retry: byId("retry-button"),
    breadcrumbs: byId("breadcrumb-list"),
    rootEyebrow: byId("root-eyebrow"),
    title: byId("listing-title"),
    summary: byId("directory-summary"),
    search: byId("search-inline"),
    entries: byId("entry-list"),
    empty: byId("directory-empty"),
    emptyTitle: byId("directory-empty-title"),
    emptyCopy: byId("directory-empty-copy"),
    listingStatus: byId("listing-status"),
    listingStatusMessage: byId("listing-status-message"),
    retryListing: byId("retry-listing"),
    gallery: byId("view-gallery"),
    list: byId("view-list"),
    dialog: byId("player-dialog"),
    playerTitle: byId("player-title"),
    playerKind: byId("player-kind-label"),
    closePlayer: byId("close-player"),
    playerLoading: byId("player-loading"),
    playerMessage: byId("player-message"),
    playerMessageText: byId("player-message-text"),
    retryMedia: byId("retry-media"),
    video: byId("video-player"),
    audio: byId("audio-player"),
    image: byId("image-player"),
  };

  const mediaKinds = {
    video: new Set(["mp4", "m4v", "webm", "ogv"]),
    audio: new Set(["mp3", "m4a", "aac", "ogg", "oga", "wav", "flac"]),
    image: new Set(["jpg", "jpeg", "png", "gif", "webp", "avif"]),
  };

  const state = {
    grants: [],
    roots: [],
    currentGrant: null,
    segments: [],
    listing: null,
    view: "gallery",
    listRequest: 0,
    grantRequest: 0,
    playerRequest: 0,
    currentMedia: null,
    returnFocus: null,
  };

  function announce(message) {
    ui.globalStatus.textContent = "";
    global.requestAnimationFrame(() => { ui.globalStatus.textContent = message; });
  }

  function userMessage(error) {
    if (peergos && typeof peergos.toUserMessage === "function") {
      try { return peergos.toUserMessage(error); } catch (_ignored) { /* use safe fallback */ }
    }
    return "Peergos n’a pas pu ouvrir ce dossier. Actualisez les autorisations et réessayez.";
  }

  function showState(panel) {
    ui.statePanels.forEach((element) => { element.hidden = element !== panel; });
    ui.library.hidden = true;
  }

  function showLibrary() {
    ui.statePanels.forEach((element) => { element.hidden = true; });
    ui.library.hidden = false;
  }

  function rootLabel(grant) {
    const path = typeof grant.path === "string" ? grant.path : "";
    const pieces = path.split(/[\\/]+/).filter(Boolean);
    return pieces.length ? pieces[pieces.length - 1] : "Ma bibliothèque";
  }

  function clearListing() {
    state.listing = null;
    state.segments = [];
    ui.entries.replaceChildren();
    ui.breadcrumbs.replaceChildren();
    ui.search.value = "";
    ui.listingStatus.hidden = true;
    ui.retryListing.hidden = true;
    ui.empty.hidden = true;
    ui.library.setAttribute("aria-busy", "false");
    ui.summary.textContent = "Contenu du dossier autorisé";
    ui.title.textContent = "Dossier";
    ui.title.removeAttribute("aria-label");
    ui.rootEyebrow.textContent = "BIBLIOTHÈQUE";
    ui.listingStatusMessage.textContent = "";
  }

  function renderRoots() {
    ui.rootList.replaceChildren();
    state.roots.forEach((grant) => {
      const item = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      button.className = "root-item-button";
      button.setAttribute("aria-current", state.currentGrant && state.currentGrant.grantId === grant.grantId ? "true" : "false");
      button.setAttribute("aria-label", `Ouvrir la bibliothèque ${rootLabel(grant)}`);

      const icon = document.createElement("span");
      icon.className = "root-item-icon";
      icon.setAttribute("aria-hidden", "true");
      icon.textContent = "▱";
      const label = document.createElement("span");
      label.className = "root-item-label";
      label.textContent = rootLabel(grant);
      button.append(icon, label);
      button.addEventListener("click", () => {
        closeSidebar(true);
        selectRoot(grant, true);
      });
      item.append(button);
      ui.rootList.append(item);
    });

    const stale = state.grants.filter((grant) => grant.stale === true);
    stale.forEach((grant) => {
      const item = document.createElement("li");
      const label = document.createElement("div");
      label.className = "root-item-button root-item-stale";
      label.setAttribute("aria-disabled", "true");
      const icon = document.createElement("span");
      icon.className = "root-item-icon";
      icon.setAttribute("aria-hidden", "true");
      icon.textContent = "!";
      const name = document.createElement("span");
      name.className = "root-item-label";
      name.textContent = grant.path ? `${rootLabel(grant)} · accès à renouveler` : "Accès à renouveler";
      label.append(icon, name);
      item.append(label);
      ui.rootList.append(item);
    });

    if (stale.length) {
      ui.sidebarNote.querySelector("span:last-child").textContent =
        "Certains accès doivent être renouvelés dans Peergos";
    } else {
      ui.sidebarNote.querySelector("span:last-child").textContent =
        "Vos fichiers restent dans Peergos";
    }
  }

  function selectRoot(grant, focusHeading) {
    if (!grant || !state.roots.some((item) => item.grantId === grant.grantId)) return;
    const changed = !state.currentGrant || state.currentGrant.grantId !== grant.grantId;
    state.currentGrant = grant;
    if (changed) state.segments = [];
    renderRoots();
    showLibrary();
    ui.rootEyebrow.textContent = "BIBLIOTHÈQUE";
    if (changed || !state.listing) loadFolder(focusHeading);
    else {
      renderBreadcrumbs();
      if (focusHeading) ui.title.focus();
    }
  }

  function setEmpty(title, copy) {
    ui.emptyTitle.textContent = title;
    ui.emptyCopy.textContent = copy;
    ui.empty.hidden = false;
  }

  function renderBreadcrumbs() {
    ui.breadcrumbs.replaceChildren();
    if (!state.currentGrant) return;
    const crumbs = [{ label: rootLabel(state.currentGrant), depth: 0 }];
    state.segments.forEach((segment, index) => crumbs.push({ label: segment, depth: index + 1 }));
    crumbs.forEach((crumb, index) => {
      const item = document.createElement("li");
      if (index === crumbs.length - 1) {
        const current = document.createElement("span");
        current.textContent = crumb.label;
        current.setAttribute("aria-current", "page");
        item.append(current);
      } else {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = crumb.label;
        button.setAttribute("aria-label", `Revenir à ${crumb.label}`);
        button.addEventListener("click", () => {
          state.segments = state.segments.slice(0, crumb.depth);
          loadFolder(true);
        });
        item.append(button);
      }
      ui.breadcrumbs.append(item);
    });
    const currentName = state.segments.length
      ? state.segments[state.segments.length - 1]
      : rootLabel(state.currentGrant);
    ui.title.textContent = currentName;
    ui.title.setAttribute("aria-label", `Contenu de ${currentName}`);
  }

  function sortNames(names) {
    return names.slice().sort((left, right) => left.localeCompare(right, "fr", { sensitivity: "base", numeric: true }));
  }

  function classifyFile(name) {
    const dot = name.lastIndexOf(".");
    const extension = dot > 0 ? name.slice(dot + 1).toLowerCase() : "";
    for (const [kind, extensions] of Object.entries(mediaKinds)) {
      if (extensions.has(extension)) return { kind, extension };
    }
    return { kind: "unsupported", extension };
  }

  function makeArt(icon, className) {
    const art = document.createElement("span");
    art.className = "entry-art";
    art.setAttribute("aria-hidden", "true");
    const artIcon = document.createElement("span");
    artIcon.className = "entry-art-icon";
    artIcon.textContent = icon;
    if (className) art.classList.add(className);
    art.append(artIcon);
    return art;
  }

  function makeDetails(name, kindLabel) {
    const details = document.createElement("span");
    details.className = "entry-details";
    const title = document.createElement("span");
    title.className = "entry-title";
    title.textContent = name;
    const type = document.createElement("span");
    type.className = "entry-kind";
    type.textContent = kindLabel;
    details.append(title, type);
    return details;
  }

  function makeFolderEntry(name) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "entry-card entry-card--folder";
    button.setAttribute("aria-label", `Ouvrir le dossier ${name}`);
    const content = document.createElement("span");
    content.className = "folder-card-content";
    const icon = document.createElement("span");
    icon.className = "folder-card-icon";
    icon.setAttribute("aria-hidden", "true");
    icon.textContent = "▱";
    const text = document.createElement("span");
    text.className = "folder-card-text";
    const title = document.createElement("span");
    title.className = "folder-card-title";
    title.textContent = name;
    const hint = document.createElement("span");
    hint.className = "folder-card-hint";
    hint.textContent = "Dossier";
    text.append(title, hint);
    content.append(icon, text);
    const action = document.createElement("span");
    action.className = "folder-open-label";
    action.setAttribute("aria-hidden", "true");
    action.textContent = "Ouvrir ›";
    button.append(content, action);
    button.addEventListener("click", () => {
      state.segments = [...state.segments, name];
      loadFolder(true);
    });
    return button;
  }

  function makeFileEntry(name) {
    const media = classifyFile(name);
    const supported = media.kind !== "unsupported";
    const element = document.createElement(supported ? "button" : "div");
    if (supported) element.type = "button";
    element.className = `entry-card entry-card--file${supported ? "" : " entry-card--unsupported"}`;
    if (supported) {
      const description = media.kind === "video" ? "vidéo" : media.kind === "audio" ? "audio" : "image";
      element.setAttribute("aria-label", `Ouvrir ${description} ${name}`);
    }
    const icon = media.kind === "video" ? "▶" : media.kind === "audio" ? "♫" : media.kind === "image" ? "▧" : "·";
    element.append(makeArt(icon));
    const kindLabel = supported
      ? `${media.kind === "video" ? "Vidéo" : media.kind === "audio" ? "Audio" : "Image"}${media.extension ? ` · ${media.extension.toUpperCase()}` : ""}`
      : media.extension ? `Fichier · ${media.extension.toUpperCase()} · aperçu indisponible` : "Fichier · aperçu indisponible";
    element.append(makeDetails(name, kindLabel));
    if (supported) {
      element.addEventListener("click", () => openMedia(name, media.kind));
    }
    return element;
  }

  function renderEntries() {
    ui.entries.replaceChildren();
    ui.empty.hidden = true;
    if (!state.listing) return;
    const query = ui.search.value.trim().toLocaleLowerCase("fr");
    const folders = sortNames(state.listing.subFolders).filter((name) => name.toLocaleLowerCase("fr").includes(query));
    const files = sortNames(state.listing.files).filter((name) => name.toLocaleLowerCase("fr").includes(query));
    folders.forEach((name) => ui.entries.append(makeFolderEntry(name)));
    files.forEach((name) => ui.entries.append(makeFileEntry(name)));
    ui.entries.classList.toggle("is-list", state.view === "list");

    if (!folders.length && !files.length) {
      if (query) setEmpty("Aucun résultat", "Aucun nom de fichier ou de dossier ne correspond à cette recherche.");
      else setEmpty("Ce dossier est vide", "Les dossiers et médias autorisés apparaîtront ici.");
    }
  }

  function updateView(view) {
    state.view = view;
    const gallerySelected = view === "gallery";
    ui.gallery.classList.toggle("is-selected", gallerySelected);
    ui.gallery.setAttribute("aria-pressed", String(gallerySelected));
    ui.list.classList.toggle("is-selected", !gallerySelected);
    ui.list.setAttribute("aria-pressed", String(!gallerySelected));
    ui.entries.classList.toggle("is-list", !gallerySelected);
  }

  async function loadFolder(focusHeading) {
    if (!state.currentGrant || !peergos || typeof peergos.listFolder !== "function") return;
    const requestId = ++state.listRequest;
    const grant = state.currentGrant;
    const segments = state.segments.slice();
    ui.entries.replaceChildren();
    ui.empty.hidden = true;
    ui.listingStatus.hidden = true;
    ui.retryListing.hidden = true;
    ui.summary.textContent = "Chargement du dossier…";
    ui.library.setAttribute("aria-busy", "true");
    renderBreadcrumbs();
    try {
      const listing = await peergos.listFolder(grant.grantId, segments);
      if (requestId !== state.listRequest || !state.currentGrant || state.currentGrant.grantId !== grant.grantId) return;
      state.listing = listing;
      ui.summary.textContent = `${listing.subFolders.length} ${listing.subFolders.length === 1 ? "dossier" : "dossiers"} · ${listing.files.length} ${listing.files.length === 1 ? "fichier" : "fichiers"}`;
      renderEntries();
      ui.library.setAttribute("aria-busy", "false");
      if (focusHeading) ui.title.focus();
    } catch (error) {
      if (requestId !== state.listRequest) return;
      state.listing = null;
      ui.entries.replaceChildren();
      ui.summary.textContent = "Contenu indisponible";
      let message = userMessage(error);
      if (isNotFound(error)) {
        const status = await recheckGrant(grant.grantId);
        if (requestId !== state.listRequest) return;
        if (status === "revoked") return;
        message = status === "active"
          ? "Ce dossier est introuvable ou son contenu a changé. Vérifiez le chemin puis réessayez."
          : "Impossible de vérifier l’autorisation. Réessayez lorsque Peergos sera disponible.";
      }
      ui.listingStatusMessage.textContent = message;
      ui.listingStatus.hidden = false;
      ui.retryListing.hidden = false;
      setEmpty("Impossible d’ouvrir ce dossier", "Le dossier peut avoir été déplacé ou son autorisation peut avoir changé.");
      ui.library.setAttribute("aria-busy", "false");
      announce(message);
    }
  }

  function isNotFound(error) {
    return Boolean(error && (error.status === 404 || error.code === "not_found_or_stale"));
  }

  async function recheckGrant(grantId) {
    if (!peergos || typeof peergos.getGrants !== "function") return "unknown";
    const requestId = ++state.grantRequest;
    let grants;
    try {
      grants = await peergos.getGrants();
    } catch (_error) {
      return "unknown";
    }
    if (requestId !== state.grantRequest) return "unknown";
    if (!Array.isArray(grants)) return "unknown";
    state.grants = grants;
    state.roots = grants.filter((grant) => grant.persist === true && grant.stale !== true);
    const active = state.roots.find((grant) => grant.grantId === grantId);
    renderRoots();
    if (active) {
      state.currentGrant = active;
      return "active";
    }
    stopPlayerForRevocation();
    state.currentGrant = null;
    state.listRequest += 1;
    clearListing();
    renderRoots();
    showState(byId("welcome-panel"));
    announce("Cette autorisation n’est plus active. Choisissez de nouveau un dossier Peergos.");
    return "revoked";
  }

  async function refreshGrants(options) {
    const settings = options || {};
    if (!peergos || typeof peergos.getGrants !== "function") {
      ui.errorMessage.textContent = "Le client Peergos n’est pas disponible dans cette application.";
      showState(byId("error-panel"));
      return false;
    }
    const requestId = ++state.grantRequest;
    try {
      const grants = await peergos.getGrants();
      if (requestId !== state.grantRequest) return false;
      state.grants = Array.isArray(grants) ? grants : [];
      state.roots = state.grants.filter((grant) => grant.persist === true && grant.stale !== true);
      const currentId = state.currentGrant && state.currentGrant.grantId;
      const preferred = settings.preferredGrantId;
      const current = state.roots.find((grant) => grant.grantId === currentId);
      if (currentId && !current) {
        stopPlayerForRevocation();
        state.currentGrant = null;
        state.listRequest += 1;
        clearListing();
        renderRoots();
        showState(byId("welcome-panel"));
        announce("Cette autorisation n’est plus active. Choisissez de nouveau un dossier Peergos.");
        return true;
      }
      const selected = state.roots.find((grant) => grant.grantId === preferred)
        || current
        || (!currentId && state.roots[0])
        || null;
      const selectionChanged = Boolean(selected && (!state.currentGrant || selected.grantId !== currentId));
      if (!selected) {
        stopPlayerForRevocation();
        state.currentGrant = null;
        clearListing();
      } else {
        state.currentGrant = selected;
      }
      renderRoots();
      if (state.currentGrant) {
        showLibrary();
        if (selectionChanged || settings.reloadCurrent) {
          if (selectionChanged) state.segments = [];
          loadFolder(Boolean(settings.focusHeading));
        } else {
          renderBreadcrumbs();
        }
      } else {
        state.currentGrant = null;
        showState(byId("welcome-panel"));
      }
      return true;
    } catch (error) {
      if (requestId !== state.grantRequest) return false;
      if (!state.currentGrant) {
        ui.errorMessage.textContent = userMessage(error);
        showState(byId("error-panel"));
      } else {
        announce(userMessage(error));
      }
      return false;
    }
  }

  async function chooseRoot() {
    if (!peergos || typeof peergos.requestPersistentFolders !== "function") {
      announce("Le sélecteur de dossiers Peergos n’est pas disponible.");
      return;
    }
    if (document.body.classList.contains("sidebar-open")) closeSidebar(true);
    const before = new Set(state.roots.map((grant) => grant.grantId));
    ui.chooseButtons.forEach((button) => { button.disabled = true; });
    announce("Choisissez un dossier et accordez un accès persistant dans Peergos.");
    try {
      const selected = await peergos.requestPersistentFolders();
      const returned = Array.isArray(selected) ? selected : [];
      const refreshed = await refreshGrants({ reloadCurrent: false });
      if (!refreshed) {
        announce("L’autorisation a été demandée, mais Peergos n’a pas pu la confirmer. Réessayez.");
        return;
      }
      const newlyAvailable = state.roots.find((grant) => !before.has(grant.grantId));
      const returnedPersistent = returned.find((grant) => grant.persist === true && grant.stale !== true);
      if (newlyAvailable) {
        selectRoot(newlyAvailable, true);
        announce(`Bibliothèque ${rootLabel(newlyAvailable)} ajoutée.`);
      } else if (returnedPersistent && state.roots.some((grant) => grant.grantId === returnedPersistent.grantId)) {
        selectRoot(returnedPersistent, true);
        announce(`Bibliothèque ${rootLabel(returnedPersistent)} disponible.`);
      } else if (returned.some((grant) => grant.persist === false)) {
        announce("L’autorisation persistante n’a pas été accordée. Vous pouvez choisir un dossier à nouveau.");
      } else if (returned.length === 0) {
        announce("Aucun accès persistant n’a été ajouté. Vous pouvez réessayer depuis Peergos.");
      } else {
        announce("Aucune nouvelle bibliothèque persistante n’a été ajoutée.");
      }
    } catch (error) {
      announce(userMessage(error));
    } finally {
      ui.chooseButtons.forEach((button) => { button.disabled = false; });
    }
  }

  function hidePlayerMedia() {
    [ui.video, ui.audio].forEach((media) => {
      media.pause();
      media.removeAttribute("src");
      media.load();
      media.hidden = true;
    });
    ui.image.removeAttribute("src");
    ui.image.hidden = true;
  }

  function stopPlayerForRevocation() {
    state.playerRequest += 1;
    hidePlayerMedia();
    state.currentMedia = null;
    ui.playerLoading.hidden = true;
    ui.playerMessage.hidden = true;
    ui.retryMedia.hidden = true;
    if (ui.dialog.open) ui.dialog.close();
  }

  function setPlayerMessage(message) {
    ui.playerLoading.hidden = true;
    ui.playerMessageText.textContent = message;
    ui.playerMessage.hidden = false;
  }

  function validMediaUrl(value) {
    let url;
    try { url = new URL(value, global.location.href); } catch (_error) { return null; }
    if (url.origin !== global.location.origin || !["http:", "https:"].includes(url.protocol)) return null;
    if (!url.pathname.startsWith("/peergos-api/v0/folder/")) return null;
    return url.href;
  }

  async function openMedia(name, kind) {
    if (!state.currentGrant || !peergos || typeof peergos.mediaUrl !== "function") return;
    state.returnFocus = document.activeElement;
    ui.playerTitle.textContent = name;
    ui.playerKind.textContent = kind === "video" ? "LECTURE VIDÉO" : kind === "audio" ? "LECTURE AUDIO" : "APERÇU IMAGE";
    state.currentMedia = {
      grantId: state.currentGrant.grantId,
      pathSegments: [...state.segments, name],
      name,
      kind,
    };
    if (!ui.dialog.open) ui.dialog.showModal();
    await loadCurrentMedia();
  }

  async function loadCurrentMedia() {
    if (!state.currentMedia || !peergos || typeof peergos.mediaUrl !== "function") return;
    const requestId = ++state.playerRequest;
    const mediaInfo = { ...state.currentMedia, pathSegments: state.currentMedia.pathSegments.slice() };
    hidePlayerMedia();
    ui.playerTitle.textContent = mediaInfo.name;
    ui.playerKind.textContent = mediaInfo.kind === "video" ? "LECTURE VIDÉO" : mediaInfo.kind === "audio" ? "LECTURE AUDIO" : "APERÇU IMAGE";
    ui.playerMessageText.textContent = "";
    ui.playerMessage.hidden = true;
    ui.retryMedia.hidden = true;
    ui.playerLoading.hidden = false;
    try {
      const resolved = validMediaUrl(await peergos.mediaUrl(mediaInfo.grantId, mediaInfo.pathSegments));
      if (requestId !== state.playerRequest || !ui.dialog.open) return;
      if (!resolved) {
        setPlayerMessage("L’adresse du média n’est pas valide pour cette bibliothèque.");
        return;
      }
      if (mediaInfo.kind === "video" || mediaInfo.kind === "audio") {
        const media = mediaInfo.kind === "video" ? ui.video : ui.audio;
        media.hidden = false;
        media.addEventListener("error", () => {
          void handlePlayerMediaError(requestId, mediaInfo);
        }, { once: true });
        media.addEventListener("canplay", () => {
          if (requestId === state.playerRequest) ui.playerLoading.hidden = true;
        }, { once: true });
        media.src = resolved;
        media.load();
      } else {
        ui.image.alt = mediaInfo.name;
        ui.image.hidden = false;
        ui.image.addEventListener("load", () => {
          if (requestId === state.playerRequest) ui.playerLoading.hidden = true;
        }, { once: true });
        ui.image.addEventListener("error", () => {
          void handlePlayerMediaError(requestId, mediaInfo);
        }, { once: true });
        ui.image.src = resolved;
      }
    } catch (error) {
      if (requestId !== state.playerRequest || !ui.dialog.open) return;
      if (isNotFound(error)) {
        await handlePlayerMediaError(requestId, mediaInfo);
      } else {
        setPlayerMessage(userMessage(error));
      }
    }
  }

  async function handlePlayerMediaError(requestId, mediaInfo) {
    if (requestId !== state.playerRequest || !ui.dialog.open) return;
    const status = await recheckGrant(mediaInfo.grantId);
    if (requestId !== state.playerRequest || !ui.dialog.open || status === "revoked") return;
    if (status === "active") {
      hidePlayerMedia();
      setPlayerMessage("Fichier absent ou format incompatible avec le lecteur de cet appareil.");
    } else {
      hidePlayerMedia();
      setPlayerMessage("Impossible de vérifier l’autorisation. Réessayez lorsque Peergos sera disponible.");
    }
    ui.retryMedia.hidden = false;
  }

  function openSidebar() {
    if (!global.matchMedia("(max-width: 760px)").matches) return;
    document.body.classList.add("sidebar-open");
    syncSidebarMode();
    const first = ui.sidebar.querySelector("button:not(:disabled)");
    if (first) first.focus();
  }

  function closeSidebar(returnFocus) {
    document.body.classList.remove("sidebar-open");
    syncSidebarMode();
    if (returnFocus && global.matchMedia("(max-width: 760px)").matches) ui.menuToggle.focus();
  }

  function syncSidebarMode() {
    const mobile = global.matchMedia("(max-width: 760px)").matches;
    if (!mobile) {
      document.body.classList.remove("sidebar-open");
      ui.sidebar.inert = false;
      ui.sidebar.removeAttribute("inert");
      ui.sidebar.removeAttribute("aria-hidden");
      ui.scrim.hidden = true;
      ui.menuToggle.setAttribute("aria-expanded", "false");
      return;
    }

    const open = document.body.classList.contains("sidebar-open");
    ui.sidebar.inert = !open;
    ui.sidebar.toggleAttribute("inert", !open);
    if (open) ui.sidebar.removeAttribute("aria-hidden");
    else ui.sidebar.setAttribute("aria-hidden", "true");
    ui.scrim.hidden = !open;
    ui.menuToggle.setAttribute("aria-expanded", String(open));
    if (!open && ui.sidebar.contains(document.activeElement)) ui.menuToggle.focus();
  }

  function handleSidebarKeydown(event) {
    if (event.key === "Escape" && document.body.classList.contains("sidebar-open")) {
      closeSidebar(true);
      return;
    }
    if (event.key !== "Tab" || !document.body.classList.contains("sidebar-open")) return;
    const focusable = Array.from(ui.sidebar.querySelectorAll("button:not(:disabled), a[href], input:not(:disabled), [tabindex]:not([tabindex='-1'])"));
    if (!focusable.length) return;
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  }

  function bindEvents() {
    ui.chooseButtons.forEach((button) => button.addEventListener("click", chooseRoot));
    ui.retry.addEventListener("click", () => refreshGrants({ reloadCurrent: true }));
    ui.retryListing.addEventListener("click", () => loadFolder(false));
    ui.retryMedia.addEventListener("click", () => { void loadCurrentMedia(); });
    ui.search.addEventListener("input", renderEntries);
    ui.gallery.addEventListener("click", () => updateView("gallery"));
    ui.list.addEventListener("click", () => updateView("list"));
    ui.menuToggle.addEventListener("click", openSidebar);
    ui.scrim.addEventListener("click", () => closeSidebar(true));
    ui.sidebar.querySelector(".brand").addEventListener("click", () => closeSidebar(true));
    document.addEventListener("keydown", handleSidebarKeydown);
    global.addEventListener("resize", syncSidebarMode);
    ui.closePlayer.addEventListener("click", () => ui.dialog.close());
    ui.dialog.addEventListener("click", (event) => {
      if (event.target === ui.dialog) ui.dialog.close();
    });
    ui.dialog.addEventListener("close", () => {
      state.playerRequest += 1;
      hidePlayerMedia();
      state.currentMedia = null;
      ui.playerLoading.hidden = true;
      ui.playerMessage.hidden = true;
      ui.retryMedia.hidden = true;
      const focusTarget = state.returnFocus;
      state.returnFocus = null;
      if (focusTarget && focusTarget.isConnected) focusTarget.focus();
    });
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) {
        ui.video.pause();
        ui.audio.pause();
      } else {
        refreshGrants({ reloadCurrent: true });
      }
    });
  }

  function initialize() {
    bindEvents();
    syncSidebarMode();
    updateView("gallery");
    if (!peergos || typeof peergos.getGrants !== "function") {
      ui.errorMessage.textContent = "Le client Peergos n’est pas disponible dans cette application.";
      showState(byId("error-panel"));
      return;
    }
    refreshGrants({ reloadCurrent: true });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initialize, { once: true });
  } else {
    initialize();
  }
})(window);
