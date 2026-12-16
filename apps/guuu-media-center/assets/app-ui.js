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
    back: byId("back-button"),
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
    infoDialog: byId("info-dialog"),
    infoTitle: byId("info-title"),
    infoName: byId("info-name"),
    infoType: byId("info-type"),
    infoPath: byId("info-path"),
    closeInfo: byId("close-info"),
  };

  const mediaKinds = {
    video: new Set(["avi", "mkv", "mov", "mp4", "m4v", "webm", "ogv", "mpg", "mpeg", "m2v", "ts", "mts", "m2ts", "3gp", "3g2", "wmv", "flv", "vob", "asf", "divx"]),
    audio: new Set(["flac", "m4b", "opus", "mp3", "m4a", "aac", "ogg", "oga", "wav", "wave", "aiff", "aif", "aifc", "alac", "wma", "ape", "amr", "ac3", "dts", "mka", "mid", "midi", "mpa", "mpga", "pcm", "caf", "3ga"]),
    image: new Set(["jpg", "jpeg", "png", "gif", "webp", "avif"]),
  };

  const MAX_FOLDER_CACHE = 200;
  const MAX_LOCATION_CACHE = 120;
  const MAX_PREVIEW_CACHE = 120;
  const MAX_PREVIEW_BYTES = 1_500_000;
  const MAX_PREVIEW_CACHE_BYTES = 8 * 1024 * 1024;
  const MAX_PREVIEW_REQUESTS = 2;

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
    grantGenerations: new Map(),
    probeRequest: 0,
    currentMedia: null,
    returnFocus: null,
    infoReturnFocus: null,
    folderCache: new Map(),
    folderInflight: new Map(),
    folderJobsByGrant: new Map(),
    locationCache: new Map(),
    rootViews: new Map(),
    expandedRows: new Set(),
    rowNodes: new Map(),
    rowLoads: new Set(),
    rowErrors: new Map(),
    keyboardRows: [],
    previewCache: new Map(),
    previewCacheSize: 0,
    previewInflight: new Map(),
    previewJobsByGrant: new Map(),
    previewQueue: [],
    previewActive: 0,
    previewObservers: [],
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

  function locationKey(grantId, pathSegments) {
    return JSON.stringify([grantId, pathSegments]);
  }

  function cacheKeyParts(key) {
    try { return JSON.parse(key); } catch (_error) { return null; }
  }

  function grantGeneration(grantId) {
    return state.grantGenerations.get(grantId) || 0;
  }

  function advanceGrantGeneration(grantId) {
    state.grantGenerations.set(grantId, grantGeneration(grantId) + 1);
  }

  function putBounded(map, key, value, maxEntries) {
    map.delete(key);
    map.set(key, value);
    while (map.size > maxEntries) map.delete(map.keys().next().value);
  }

  function deletePreviewCache(key) {
    const value = state.previewCache.get(key);
    if (typeof value === "string") state.previewCacheSize -= value.length;
    state.previewCache.delete(key);
  }

  function putPreviewBounded(key, value) {
    deletePreviewCache(key);
    if (typeof value === "string" && value.length > MAX_PREVIEW_CACHE_BYTES) return;
    state.previewCache.set(key, value);
    if (typeof value === "string") state.previewCacheSize += value.length;
    while (state.previewCache.size > MAX_PREVIEW_CACHE || state.previewCacheSize > MAX_PREVIEW_CACHE_BYTES) {
      deletePreviewCache(state.previewCache.keys().next().value);
    }
  }

  function rowKeyForFolder(name) {
    return JSON.stringify(["folder", name]);
  }

  const FILES_ROW_KEY = JSON.stringify(["files"]);

  function currentLocationKey() {
    return state.currentGrant ? locationKey(state.currentGrant.grantId, state.segments) : null;
  }

  function isMediaKind(kind) {
    return kind === "video" || kind === "audio" || kind === "image";
  }

  function fileTypeLabel(name) {
    const media = classifyFile(name);
    if (media.kind === "unsupported") return media.extension ? `Fichier · ${media.extension.toUpperCase()}` : "Fichier";
    const labels = { video: "Vidéo", audio: "Audio", image: "Image" };
    return `${labels[media.kind]}${media.extension ? ` · ${media.extension.toUpperCase()}` : ""}`;
  }

  function cacheFolderListing(grantId, pathSegments, listing, generation) {
    if (generation !== grantGeneration(grantId)) return;
    putBounded(state.folderCache, locationKey(grantId, pathSegments), listing, MAX_FOLDER_CACHE);
  }

  async function getFolderListing(grantId, pathSegments) {
    const key = locationKey(grantId, pathSegments);
    if (state.folderCache.has(key)) {
      const listing = state.folderCache.get(key);
      state.folderCache.delete(key);
      state.folderCache.set(key, listing);
      return listing;
    }
    if (state.folderInflight.has(key)) return state.folderInflight.get(key).promise;
    const generation = grantGeneration(grantId);
    const job = {
      key,
      grantId,
      pathSegments: pathSegments.slice(),
      generation,
      controller: new global.AbortController(),
      promise: null,
    };
    if (!state.folderJobsByGrant.has(grantId)) state.folderJobsByGrant.set(grantId, new Set());
    state.folderJobsByGrant.get(grantId).add(job);
    const request = Promise.resolve().then(() => peergos.listFolder(grantId, pathSegments.slice(), job.controller.signal)).then((listing) => {
      if (job.controller.signal.aborted || generation !== grantGeneration(grantId)) {
        const error = new Error("Folder listing was invalidated.");
        error.name = "AbortError";
        error.code = "aborted";
        throw error;
      }
      cacheFolderListing(grantId, pathSegments, listing, generation);
      return listing;
    }).finally(() => {
      const jobs = state.folderJobsByGrant.get(grantId);
      if (jobs) {
        jobs.delete(job);
        if (!jobs.size) state.folderJobsByGrant.delete(grantId);
      }
      if (state.folderInflight.get(key) === job) state.folderInflight.delete(key);
    });
    job.promise = request;
    state.folderInflight.set(key, job);
    return request;
  }

  function saveLocationSession() {
    if (!state.currentGrant || !state.listing) return;
    const anchors = captureTrackAnchors();
    const key = currentLocationKey();
    const previous = state.locationCache.get(key) || {};
    const viewAnchors = { ...(previous.viewAnchors || {}), [state.view]: anchors };
    const focus = document.activeElement && document.activeElement.dataset
      ? document.activeElement.dataset.focusKey || null
      : null;
    const value = {
      expandedRows: Array.from(state.expandedRows),
      filter: ui.search.value,
      view: state.view,
      pageScrollY: global.scrollY || 0,
      anchors,
      viewAnchors,
      focus,
    };
    putBounded(state.locationCache, key, value, MAX_LOCATION_CACHE);
    state.rootViews.set(state.currentGrant.grantId, state.view);
  }

  function captureTrackAnchors() {
    const anchors = {};
    state.rowNodes.forEach((row, key) => {
      const track = row.querySelector(".row-track");
      if (!track) return;
      const trackRect = track.getBoundingClientRect();
      const cards = Array.from(track.querySelectorAll(".entry-card"));
      const firstVisible = cards.find((card) => card.getBoundingClientRect().right > trackRect.left);
      if (!firstVisible) return;
      anchors[key] = {
        name: firstVisible.dataset.cardName || "",
        index: Number(firstVisible.dataset.cardIndex || 0),
        offset: firstVisible.getBoundingClientRect().left - trackRect.left,
        scrollLeft: track.scrollLeft,
      };
    });
    return anchors;
  }

  function restoreTrackAnchors(anchors) {
    Object.entries(anchors || {}).forEach(([key, anchor]) => {
      const row = state.rowNodes.get(key);
      const track = row && row.querySelector(".row-track");
      if (!track) return;
      const cards = Array.from(track.querySelectorAll(".entry-card"));
      const card = cards.find((item) => item.dataset.cardName === anchor.name)
        || cards[Math.min(anchor.index, Math.max(cards.length - 1, 0))];
      if (card) {
        const cardRect = card.getBoundingClientRect();
        const trackRect = track.getBoundingClientRect();
        track.scrollLeft = Math.max(0, track.scrollLeft + cardRect.left - trackRect.left - anchor.offset);
      }
    });
  }

  function restoreLocationSession(saved, shouldFocusHeading) {
    if (!saved) {
      if (shouldFocusHeading) ui.title.focus();
      return;
    }
    global.requestAnimationFrame(() => {
      if (saved.pageScrollY !== undefined) global.scrollTo(0, saved.pageScrollY);
      restoreTrackAnchors(saved.viewAnchors ? saved.viewAnchors[state.view] : saved.anchors);
      if (saved.focus) {
        const containers = [ui.library, ui.breadcrumbs, ui.entries];
        const target = containers.flatMap((container) => Array.from(container.querySelectorAll("[data-focus-key]")))
          .find((element) => element.dataset.focusKey === saved.focus);
        if (target) {
          target.focus();
          return;
        }
      }
      if (shouldFocusHeading) ui.title.focus();
    });
  }

  function purgeGrantData(grantId) {
    advanceGrantGeneration(grantId);
    const folderJobs = state.folderJobsByGrant.get(grantId);
    if (folderJobs) {
      folderJobs.forEach((job) => job.controller.abort());
      state.folderJobsByGrant.delete(grantId);
    }
    const previewJobs = state.previewJobsByGrant.get(grantId);
    if (previewJobs) {
      previewJobs.forEach((job) => job.controller.abort());
      state.previewJobsByGrant.delete(grantId);
    }
    closeInfoForRevocation();
    [state.folderCache, state.folderInflight, state.locationCache].forEach((map) => {
      Array.from(map.keys()).forEach((key) => {
        const parts = cacheKeyParts(key);
        if (parts && parts[0] === grantId) map.delete(key);
      });
    });
    Array.from(state.previewCache.keys()).forEach((key) => {
      const parts = cacheKeyParts(key);
      if (parts && parts[0] === grantId) deletePreviewCache(key);
    });
    Array.from(ui.entries.querySelectorAll("img.preview-image")).forEach((image) => {
      if (image.dataset.grantId !== grantId) return;
      image.removeAttribute("src");
      image.hidden = true;
    });
    Array.from(state.previewInflight.keys()).forEach((key) => {
      const parts = cacheKeyParts(key);
      if (parts && parts[0] === grantId) state.previewInflight.delete(key);
    });
    state.previewQueue = state.previewQueue.filter((job) => job.grantId !== grantId);
    state.rootViews.delete(grantId);
    state.expandedRows.clear();
    state.rowErrors.clear();
    state.rowLoads.clear();
    state.probeRequest += 1;
    disconnectPreviewObservers();
  }

  function closeInfoForRevocation() {
    if (!ui.infoDialog.open) return;
    state.infoReturnFocus = null;
    ui.infoName.textContent = "";
    ui.infoType.textContent = "";
    ui.infoPath.textContent = "";
    ui.infoTitle.textContent = "Informations sur l’élément";
    ui.infoDialog.close();
  }

  function clearListing() {
    state.listing = null;
    state.segments = [];
    state.expandedRows.clear();
    state.rowNodes.clear();
    state.rowLoads.clear();
    state.rowErrors.clear();
    state.keyboardRows = [];
    disconnectPreviewObservers();
    ui.entries.replaceChildren();
    ui.breadcrumbs.replaceChildren();
    ui.back.hidden = true;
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
    if (state.currentGrant && state.listing) saveLocationSession();
    const changed = !state.currentGrant || state.currentGrant.grantId !== grant.grantId;
    state.currentGrant = grant;
    state.segments = [];
    if (changed) {
      state.view = state.rootViews.get(grant.grantId) || "gallery";
      updateViewControls();
    }
    renderRoots();
    showLibrary();
    ui.rootEyebrow.textContent = "BIBLIOTHÈQUE";
    void loadDirectory([], { focusHeading, restore: true });
  }

  function setEmpty(title, copy) {
    ui.emptyTitle.textContent = title;
    ui.emptyCopy.textContent = copy;
    ui.empty.hidden = false;
  }

  function renderBreadcrumbs() {
    ui.breadcrumbs.replaceChildren();
    ui.back.hidden = !state.currentGrant || state.segments.length === 0;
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
        button.dataset.focusKey = `breadcrumb:${crumb.depth}`;
        button.addEventListener("click", () => {
          navigateTo(state.segments.slice(0, crumb.depth), { focusHeading: true });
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

  function navigateTo(pathSegments, options) {
    if (!state.currentGrant) return;
    saveLocationSession();
    const settings = options || {};
    state.segments = pathSegments.slice();
    void loadDirectory(state.segments, { focusHeading: settings.focusHeading !== false, restore: true });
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

  function disconnectPreviewObservers() {
    state.previewObservers.forEach((observer) => observer.disconnect());
    state.previewObservers = [];
  }

  function validPreviewData(value) {
    return typeof value === "string"
      && value.length <= MAX_PREVIEW_BYTES
      && /^data:image\/(?:jpeg|png|webp|gif|avif);base64,[A-Za-z0-9+/]+={0,2}$/.test(value);
  }

  function registerPreviewJob(job) {
    if (!state.previewJobsByGrant.has(job.grantId)) state.previewJobsByGrant.set(job.grantId, new Set());
    state.previewJobsByGrant.get(job.grantId).add(job);
  }

  function finishPreviewJob(job) {
    const jobs = state.previewJobsByGrant.get(job.grantId);
    if (jobs) {
      jobs.delete(job);
      if (!jobs.size) state.previewJobsByGrant.delete(job.grantId);
    }
    if (state.previewInflight.get(job.key) === job) state.previewInflight.delete(job.key);
  }

  function applyPreview(image, value) {
    if (!value || !image.isConnected) return;
    image.src = value;
    image.hidden = false;
    const art = image.closest(".entry-art");
    if (art) art.classList.add("has-preview");
  }

  function pumpPreviewQueue() {
    if (!peergos || typeof peergos.getPreview !== "function") return;
    while (state.previewActive < MAX_PREVIEW_REQUESTS && state.previewQueue.length) {
      const job = state.previewQueue.shift();
      if (job.generation !== grantGeneration(job.grantId)) {
        finishPreviewJob(job);
        continue;
      }
      state.previewActive += 1;
      Promise.resolve().then(() => peergos.getPreview(job.grantId, job.pathSegments.slice(), job.controller.signal)).then((value) => {
        if (job.generation !== grantGeneration(job.grantId)) return;
        const preview = validPreviewData(value) ? value : null;
        putPreviewBounded(job.key, preview);
        job.targets.forEach((target) => applyPreview(target, preview));
      }).catch(() => {
        if (job.generation === grantGeneration(job.grantId)) putPreviewBounded(job.key, null);
      }).finally(() => {
        finishPreviewJob(job);
        state.previewActive = Math.max(0, state.previewActive - 1);
        pumpPreviewQueue();
      });
    }
  }

  function requestPreview(grantId, pathSegments, image) {
    if (!peergos || typeof peergos.getPreview !== "function" || !image.isConnected) return;
    const key = locationKey(grantId, pathSegments);
    if (state.previewCache.has(key)) {
      const cached = state.previewCache.get(key);
      state.previewCache.delete(key);
      state.previewCache.set(key, cached);
      applyPreview(image, cached);
      return;
    }
    const pending = state.previewInflight.get(key);
    if (pending) {
      pending.targets.push(image);
      return;
    }
    const job = {
      key,
      grantId,
      pathSegments: pathSegments.slice(),
      targets: [image],
      generation: grantGeneration(grantId),
      controller: new global.AbortController(),
    };
    state.previewInflight.set(key, job);
    registerPreviewJob(job);
    state.previewQueue.push(job);
    pumpPreviewQueue();
  }

  function watchPreviews(container, root) {
    const candidates = Array.from(container.querySelectorAll("img.preview-image[data-preview-path]"));
    if (!candidates.length) return;
    const start = (image) => {
      const segments = JSON.parse(image.dataset.previewPath);
      image.removeAttribute("data-preview-path");
      requestPreview(image.dataset.grantId, segments, image);
    };
    if (typeof global.IntersectionObserver !== "function") {
      candidates.slice(0, 8).forEach(start);
      return;
    }
    const observer = new global.IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (!entry.isIntersecting) return;
        observer.unobserve(entry.target);
        start(entry.target);
      });
    }, { root: root || null, rootMargin: root ? "0px 180px" : "0px 0px 180px 0px", threshold: 0.01 });
    state.previewObservers.push(observer);
    candidates.forEach((image) => observer.observe(image));
  }

  function makeArt(icon, previewPath) {
    const art = document.createElement("span");
    art.className = "entry-art";
    art.setAttribute("aria-hidden", "true");
    const artIcon = document.createElement("span");
    artIcon.className = "entry-art-icon";
    artIcon.textContent = icon;
    art.append(artIcon);
    if (previewPath && state.currentGrant) {
      const image = document.createElement("img");
      image.className = "preview-image";
      image.alt = "";
      image.hidden = true;
      image.dataset.grantId = state.currentGrant.grantId;
      image.dataset.previewPath = JSON.stringify(previewPath);
      art.append(image);
    }
    return art;
  }

  function focusKey(kind, pathSegments) {
    return JSON.stringify([kind, pathSegments]);
  }

  function makeCardInfo(name, type, pathSegments, focus, rowKey, index) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "entry-info";
    button.setAttribute("aria-label", `Informations sur ${name}`);
    button.dataset.focusKey = focusKey("info", pathSegments);
    button.dataset.navRow = rowKey;
    button.dataset.navIndex = String(index);
    button.textContent = "i";
    button.addEventListener("click", () => openInfo({ name, type, pathSegments }));
    return button;
  }

  function makeFolderEntry(name, pathSegments, rowKey, index) {
    const card = document.createElement("article");
    card.className = "entry-card entry-card--folder";
    card.setAttribute("role", "listitem");
    card.dataset.cardName = name;
    card.dataset.cardIndex = String(index);
    const art = makeArt("▱", null);
    card.append(art);
    const details = document.createElement("div");
    details.className = "entry-details";
    const copy = document.createElement("div");
    copy.className = "entry-copy";
    const title = document.createElement("span");
    title.className = "entry-title";
    title.textContent = name;
    const type = document.createElement("span");
    type.className = "entry-kind";
    type.textContent = "Dossier";
    copy.append(title, type);
    const actions = document.createElement("div");
    actions.className = "entry-actions";
    const open = document.createElement("button");
    open.type = "button";
    open.className = "entry-open";
    open.textContent = "Ouvrir";
    open.setAttribute("aria-label", `Ouvrir le dossier ${name}`);
    open.dataset.focusKey = focusKey("open-folder", pathSegments);
    open.dataset.navRow = rowKey;
    open.dataset.navIndex = String(index);
    open.addEventListener("click", () => navigateTo(pathSegments, { focusHeading: true }));
    actions.append(open, makeCardInfo(name, "Dossier", pathSegments, "info", rowKey, index));
    details.append(copy, actions);
    card.append(details);
    return card;
  }

  function makeFileEntry(name, pathSegments, rowKey, index) {
    const media = classifyFile(name);
    const supported = isMediaKind(media.kind);
    const card = document.createElement("article");
    card.className = `entry-card entry-card--file${supported ? "" : " entry-card--unsupported"}`;
    card.setAttribute("role", "listitem");
    card.dataset.cardName = name;
    card.dataset.cardIndex = String(index);
    const icon = media.kind === "video" ? "▶" : media.kind === "audio" ? "♫" : media.kind === "image" ? "▧" : "·";
    card.append(makeArt(icon, supported ? pathSegments : null));
    const details = document.createElement("div");
    details.className = "entry-details";
    const copy = document.createElement("div");
    copy.className = "entry-copy";
    const title = document.createElement("span");
    title.className = "entry-title";
    title.textContent = name;
    const type = document.createElement("span");
    type.className = "entry-kind";
    type.textContent = supported ? fileTypeLabel(name) : `${fileTypeLabel(name)} · aperçu indisponible`;
    copy.append(title, type);
    const actions = document.createElement("div");
    actions.className = "entry-actions";
    if (supported) {
      const open = document.createElement("button");
      open.type = "button";
      open.className = "entry-open";
      open.textContent = "Ouvrir";
      open.setAttribute("aria-label", `Ouvrir ${media.kind === "video" ? "la vidéo" : media.kind === "audio" ? "l’audio" : "l’image"} ${name}`);
      open.dataset.focusKey = focusKey("open-file", pathSegments);
      open.dataset.navRow = rowKey;
      open.dataset.navIndex = String(index);
      open.addEventListener("click", () => openMedia(name, media.kind, pathSegments));
      actions.append(open);
    }
    actions.append(makeCardInfo(name, fileTypeLabel(name), pathSegments, "info", rowKey, index));
    details.append(copy, actions);
    card.append(details);
    return card;
  }

  function folderCounts(listing) {
    return `${listing.subFolders.length} ${listing.subFolders.length === 1 ? "dossier" : "dossiers"} · ${listing.files.length} ${listing.files.length === 1 ? "fichier" : "fichiers"}`;
  }

  function openInfo(item) {
    state.infoReturnFocus = document.activeElement;
    ui.infoTitle.textContent = `Informations sur ${item.name}`;
    ui.infoName.textContent = item.name;
    ui.infoType.textContent = item.type;
    ui.infoPath.textContent = item.pathSegments.length ? item.pathSegments.join(" / ") : "Racine autorisée";
    if (!ui.infoDialog.open) ui.infoDialog.showModal();
  }

  function matchesQuery(name, query) {
    return !query || name.toLocaleLowerCase("fr").includes(query);
  }

  function listingHasMatch(listing, query) {
    return Boolean(listing && [...listing.subFolders, ...listing.files].some((name) => matchesQuery(name, query)));
  }

  function renderRowItems(track, listing, basePath, rowKey, onlyFiles) {
    let items = onlyFiles
      ? listing.files.map((name) => ({ name, kind: "file" }))
      : [
        ...listing.subFolders.map((name) => ({ name, kind: "folder" })),
        ...listing.files.map((name) => ({ name, kind: "file" })),
      ];
    const query = ui.search.value.trim().toLocaleLowerCase("fr");
    items = sortNames(items.map((item) => item.name))
      .filter((name) => matchesQuery(name, query))
      .map((name) => ({ name, kind: listing.subFolders.includes(name) ? "folder" : "file" }));
    const cards = [];
    items.forEach((item, index) => {
      const childPath = [...basePath, item.name];
      const card = item.kind === "folder"
        ? makeFolderEntry(item.name, childPath, rowKey, index)
        : makeFileEntry(item.name, childPath, rowKey, index);
      track.append(card);
      cards.push(card);
    });
    if (cards.length) state.keyboardRows.push({ key: rowKey, track, cards });
  }

  function renderDirectoryRow(rowInfo, rowIndex) {
    const { key, name, pathSegments, listing, isFilesRow } = rowInfo;
    const expanded = state.expandedRows.has(key);
    const row = document.createElement("section");
    row.className = `directory-row${isFilesRow ? " directory-row--files" : ""}`;
    row.setAttribute("role", "listitem");
    row.dataset.rowKey = key;
    const header = document.createElement("div");
    header.className = "directory-row-header";
    const heading = document.createElement("h3");
    heading.className = "directory-row-title";
    const toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "row-toggle";
    toggle.setAttribute("aria-expanded", String(expanded));
    const panelId = `directory-row-panel-${rowIndex}`;
    toggle.setAttribute("aria-controls", panelId);
    toggle.setAttribute("aria-label", `${expanded ? "Replier" : "Déplier"} ${name}`);
    toggle.dataset.focusKey = focusKey("toggle-row", pathSegments);
    const chevron = document.createElement("span");
    chevron.className = "row-chevron";
    chevron.setAttribute("aria-hidden", "true");
    chevron.textContent = "⌄";
    const title = document.createElement("span");
    title.className = "row-title-text";
    title.textContent = name;
    toggle.append(chevron, title);
    toggle.addEventListener("click", () => toggleRow(key, name, isFilesRow));
    heading.append(toggle);

    const cachedChild = isFilesRow ? listing : state.folderCache.get(locationKey(state.currentGrant.grantId, pathSegments));
    const bannerFile = !isFilesRow && cachedChild
      ? sortNames(cachedChild.files).find((file) => isMediaKind(classifyFile(file).kind))
      : null;
    if (bannerFile) {
      const cover = makeArt("▱", [...pathSegments, bannerFile]);
      cover.classList.add("directory-row-cover");
      header.append(cover);
    }
    const copy = document.createElement("div");
    copy.className = "directory-row-copy";
    copy.append(heading);
    const summary = document.createElement("p");
    summary.className = "directory-row-summary";
    summary.textContent = isFilesRow ? `${listing.files.length} ${listing.files.length === 1 ? "fichier" : "fichiers"}` : cachedChild ? folderCounts(cachedChild) : "Contenu direct";
    copy.append(summary);
    header.append(copy);

    if (!isFilesRow) {
      const actions = document.createElement("div");
      actions.className = "directory-row-actions";
      const open = document.createElement("button");
      open.type = "button";
      open.className = "secondary-button compact-button row-action";
      open.textContent = "Ouvrir";
      open.setAttribute("aria-label", `Ouvrir le dossier ${name}`);
      open.dataset.focusKey = focusKey("row-open", pathSegments);
      open.addEventListener("click", () => navigateTo(pathSegments, { focusHeading: true }));
      const info = document.createElement("button");
      info.type = "button";
      info.className = "secondary-button compact-button row-action";
      info.textContent = "Informations";
      info.dataset.focusKey = focusKey("row-info", pathSegments);
      info.addEventListener("click", () => openInfo({ name, type: "Dossier", pathSegments }));
      actions.append(open, info);
      header.append(actions);
    }

    const panel = document.createElement("div");
    panel.className = "directory-row-panel";
    panel.id = panelId;
    panel.hidden = !expanded;
    if (expanded) {
      if (!isFilesRow && state.rowErrors.has(key)) {
        const error = document.createElement("p");
        error.className = "row-load-message";
        error.setAttribute("role", "status");
        error.textContent = state.rowErrors.get(key);
        const retry = document.createElement("button");
        retry.type = "button";
        retry.className = "secondary-button compact-button row-retry";
        retry.textContent = "Réessayer";
        retry.dataset.focusKey = focusKey("retry-row", pathSegments);
        retry.addEventListener("click", () => { void loadExpandedRow(key, name); });
        panel.append(error, retry);
      } else if (!isFilesRow && !cachedChild) {
        const loading = document.createElement("p");
        loading.className = "row-load-message";
        loading.setAttribute("role", "status");
        loading.textContent = "Chargement du contenu direct…";
        panel.append(loading);
      } else {
        const contents = isFilesRow ? listing : cachedChild;
        const hasContent = isFilesRow
          ? listing.files.some((file) => matchesQuery(file, ui.search.value.trim().toLocaleLowerCase("fr")))
          : contents.files.length > 0 || contents.subFolders.length > 0;
        if (!hasContent) {
          const empty = document.createElement("p");
          empty.className = "row-load-message";
          empty.textContent = isFilesRow ? "Aucun fichier ne correspond à cette recherche." : contents.files.length || contents.subFolders.length
            ? "Aucun élément ne correspond à cette recherche."
            : "Ce dossier ne contient aucun élément visible.";
          panel.append(empty);
        } else {
          const track = document.createElement("div");
          track.className = `row-track${state.view === "list" ? " is-list" : ""}`;
          track.setAttribute("role", "list");
          track.setAttribute("aria-label", `Éléments dans ${name}`);
          renderRowItems(track, contents, pathSegments, key, isFilesRow);
          if (track.children.length) panel.append(track);
          else {
            const empty = document.createElement("p");
            empty.className = "row-load-message";
            empty.textContent = "Aucun élément ne correspond à cette recherche.";
            panel.append(empty);
          }
        }
      }
    }
    row.append(header, panel);
    state.rowNodes.set(key, row);
    return row;
  }

  function renderRows(options) {
    const settings = options || {};
    const anchors = settings.preserveAnchors === false ? null : captureTrackAnchors();
    const focusedKey = document.activeElement && document.activeElement.dataset
      ? document.activeElement.dataset.focusKey || null
      : null;
    disconnectPreviewObservers();
    state.rowNodes.clear();
    state.keyboardRows = [];
    ui.entries.replaceChildren();
    ui.empty.hidden = true;
    if (!state.listing || !state.currentGrant) return;
    const query = ui.search.value.trim().toLocaleLowerCase("fr");
    const folders = sortNames(state.listing.subFolders).filter((name) => {
      if (matchesQuery(name, query)) return true;
      const key = rowKeyForFolder(name);
      if (!state.expandedRows.has(key)) return false;
      const child = state.folderCache.get(locationKey(state.currentGrant.grantId, [...state.segments, name]));
      return listingHasMatch(child, query);
    });
    let rowIndex = 0;
    folders.forEach((name) => {
      const pathSegments = [...state.segments, name];
      const key = rowKeyForFolder(name);
      const row = renderDirectoryRow({ key, name, pathSegments, listing: state.listing, isFilesRow: false }, rowIndex++);
      ui.entries.append(row);
      const cover = row.querySelector(".directory-row-cover");
      if (cover) watchPreviews(cover, null);
      Array.from(row.querySelectorAll(".row-track")).forEach((track) => watchPreviews(track, state.view === "list" ? null : track));
    });
    const filteredFiles = state.listing.files.filter((name) => matchesQuery(name, query));
    if (filteredFiles.length || (!query && state.listing.files.length)) {
      const rootFilesOnly = state.segments.length === 0 && state.listing.subFolders.length === 0;
      const rowName = rootFilesOnly ? rootLabel(state.currentGrant) : "Fichiers de ce dossier";
      const row = renderDirectoryRow({ key: FILES_ROW_KEY, name: rowName, pathSegments: state.segments.slice(), listing: state.listing, isFilesRow: true }, rowIndex++);
      ui.entries.append(row);
      Array.from(row.querySelectorAll(".row-track")).forEach((track) => watchPreviews(track, state.view === "list" ? null : track));
    }
    if (!ui.entries.children.length) {
      if (query) setEmpty("Aucun résultat", "Aucun nom direct ne correspond à cette recherche.");
      else setEmpty("Ce dossier est vide", "Les dossiers et médias autorisés apparaîtront ici.");
    }
    if (settings.restoreFocus && focusedKey) {
      const target = Array.from(ui.entries.querySelectorAll("[data-focus-key]")).find((item) => item.dataset.focusKey === focusedKey);
      if (target) target.focus();
    }
    if (anchors) global.requestAnimationFrame(() => restoreTrackAnchors(anchors));
  }

  function updateView(view) {
    let saved = null;
    if (state.currentGrant && state.listing) {
      saveLocationSession();
      saved = state.locationCache.get(currentLocationKey()) || null;
    }
    state.view = view;
    updateViewControls();
    if (state.currentGrant) state.rootViews.set(state.currentGrant.grantId, view);
    if (state.listing) {
      renderRows({ restoreFocus: true, preserveAnchors: false });
      global.requestAnimationFrame(() => {
        restoreTrackAnchors(saved && saved.viewAnchors && saved.viewAnchors[view]);
        saveLocationSession();
      });
    }
  }

  function updateViewControls() {
    const gallerySelected = state.view === "gallery";
    ui.gallery.classList.toggle("is-selected", gallerySelected);
    ui.gallery.setAttribute("aria-pressed", String(gallerySelected));
    ui.list.classList.toggle("is-selected", !gallerySelected);
    ui.list.setAttribute("aria-pressed", String(!gallerySelected));
  }

  async function loadDirectory(pathSegments, options) {
    if (!state.currentGrant || !peergos || typeof peergos.listFolder !== "function") return;
    const settings = options || {};
    const requestId = ++state.listRequest;
    const grant = state.currentGrant;
    const segments = pathSegments.slice();
    state.probeRequest += 1;
    state.segments = segments;
    const key = locationKey(grant.grantId, segments);
    const saved = state.locationCache.get(key) || null;
    if (saved) {
      state.locationCache.delete(key);
      state.locationCache.set(key, saved);
      state.expandedRows = new Set(saved.expandedRows || []);
      ui.search.value = saved.filter || "";
      state.view = saved.view || state.rootViews.get(grant.grantId) || "gallery";
    } else {
      state.expandedRows = new Set();
      state.rowErrors.clear();
      ui.search.value = "";
      state.view = state.rootViews.get(grant.grantId) || "gallery";
    }
    updateViewControls();
    state.listing = null;
    state.rowLoads.clear();
    state.rowErrors.clear();
    state.rowNodes.clear();
    state.keyboardRows = [];
    disconnectPreviewObservers();
    ui.entries.replaceChildren();
    ui.empty.hidden = true;
    ui.listingStatus.hidden = true;
    ui.retryListing.hidden = true;
    ui.summary.textContent = "Chargement du dossier…";
    ui.library.setAttribute("aria-busy", "true");
    renderBreadcrumbs();
    try {
      const listing = await getFolderListing(grant.grantId, segments);
      if (requestId !== state.listRequest || !state.currentGrant || state.currentGrant.grantId !== grant.grantId) return;
      state.listing = listing;
      ui.summary.textContent = folderCounts(listing);
      renderRows();
      ui.library.setAttribute("aria-busy", "false");
      if (saved) {
        state.expandedRows.forEach((rowKey) => {
          if (rowKey === FILES_ROW_KEY || state.folderCache.has(locationKey(grant.grantId, [...segments, folderNameFromRowKey(rowKey)]))) return;
          const name = folderNameFromRowKey(rowKey);
          if (listing.subFolders.includes(name)) {
            state.rowLoads.add(rowKey);
            global.requestAnimationFrame(() => { void loadExpandedRow(rowKey, name, true); });
          }
        });
        restoreLocationSession(saved, Boolean(settings.focusHeading));
      } else {
        void probeFirstNonEmptyRow(requestId, grant, segments, listing);
        if (settings.focusHeading) ui.title.focus();
      }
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

  function folderNameFromRowKey(rowKey) {
    try {
      const parts = JSON.parse(rowKey);
      return parts[0] === "folder" ? parts[1] : "";
    } catch (_error) {
      return "";
    }
  }

  async function loadExpandedRow(rowKey, name, alreadyLoading) {
    if (!state.currentGrant || !state.listing || !state.expandedRows.has(rowKey)) return;
    const grant = state.currentGrant;
    const parentPath = state.segments.slice();
    const parentKey = locationKey(grant.grantId, parentPath);
    if (alreadyLoading !== true) {
      state.rowErrors.delete(rowKey);
      state.rowLoads.add(rowKey);
      renderRows({ restoreFocus: true });
    }
    try {
      await getFolderListing(grant.grantId, [...parentPath, name]);
      if (!state.currentGrant || state.currentGrant.grantId !== grant.grantId || currentLocationKey() !== parentKey || !state.expandedRows.has(rowKey)) return;
      state.rowLoads.delete(rowKey);
      state.rowErrors.delete(rowKey);
      renderRows({ restoreFocus: true });
      saveLocationSession();
    } catch (error) {
      if (!state.currentGrant || state.currentGrant.grantId !== grant.grantId || currentLocationKey() !== parentKey) return;
      state.rowLoads.delete(rowKey);
      let message = userMessage(error);
      if (isNotFound(error)) {
        const status = await recheckGrant(grant.grantId);
        if (!state.currentGrant || state.currentGrant.grantId !== grant.grantId) return;
        message = status === "active"
          ? "Ce dossier est introuvable ou son contenu direct n’est plus disponible."
          : "Impossible de vérifier l’autorisation. Réessayez plus tard.";
      }
      state.rowErrors.set(rowKey, message);
      renderRows({ restoreFocus: true });
      saveLocationSession();
    }
  }

  function toggleRow(rowKey, name, isFilesRow) {
    if (!state.currentGrant || !state.listing) return;
    state.probeRequest += 1;
    if (state.expandedRows.has(rowKey)) {
      saveLocationSession();
      state.expandedRows.delete(rowKey);
      state.rowLoads.delete(rowKey);
      renderRows({ restoreFocus: true });
      saveLocationSession();
      return;
    }
    state.expandedRows.add(rowKey);
    state.rowErrors.delete(rowKey);
    if (!isFilesRow && !state.folderCache.has(locationKey(state.currentGrant.grantId, [...state.segments, name]))) {
      state.rowLoads.add(rowKey);
    }
    renderRows({ restoreFocus: true });
    saveLocationSession();
    if (!isFilesRow && state.rowLoads.has(rowKey)) void loadExpandedRow(rowKey, name, true);
  }

  async function probeFirstNonEmptyRow(requestId, grant, segments, listing) {
    const probeId = ++state.probeRequest;
    const parentKey = locationKey(grant.grantId, segments);
    for (const name of sortNames(listing.subFolders)) {
      if (probeId !== state.probeRequest || requestId !== state.listRequest || currentLocationKey() !== parentKey) return;
      const rowKey = rowKeyForFolder(name);
      const row = state.rowNodes.get(rowKey);
      const summary = row && row.querySelector(".directory-row-summary");
      if (summary) summary.textContent = "Vérification du contenu direct…";
      try {
        const child = await getFolderListing(grant.grantId, [...segments, name]);
        if (probeId !== state.probeRequest || requestId !== state.listRequest || currentLocationKey() !== parentKey) return;
        if (summary && summary.isConnected) summary.textContent = folderCounts(child);
        if (child.files.length || child.subFolders.length) {
          state.expandedRows.add(rowKey);
          renderRows();
          saveLocationSession();
          return;
        }
      } catch (error) {
        if (probeId !== state.probeRequest || requestId !== state.listRequest) return;
        let message = userMessage(error);
        if (isNotFound(error)) {
          const status = await recheckGrant(grant.grantId);
          if (status === "revoked" || !state.currentGrant) return;
          message = status === "active"
            ? "Ce dossier est introuvable; vous pourrez réessayer en le dépliant."
            : "Impossible de vérifier l’autorisation.";
        }
        state.rowErrors.set(rowKey, message);
      }
    }
    if (probeId !== state.probeRequest || requestId !== state.listRequest || currentLocationKey() !== parentKey) return;
    if (listing.files.length) state.expandedRows.add(FILES_ROW_KEY);
    renderRows();
    saveLocationSession();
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
    purgeGrantData(grantId);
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
        purgeGrantData(currentId);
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
          void loadDirectory(state.segments, { focusHeading: Boolean(settings.focusHeading), restore: true });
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

  async function openMedia(name, kind, pathSegments) {
    if (!state.currentGrant || !peergos || typeof peergos.mediaUrl !== "function") return;
    saveLocationSession();
    state.returnFocus = document.activeElement;
    ui.playerTitle.textContent = name;
    ui.playerKind.textContent = kind === "video" ? "LECTURE VIDÉO" : kind === "audio" ? "LECTURE AUDIO" : "APERÇU IMAGE";
    state.currentMedia = {
      grantId: state.currentGrant.grantId,
      pathSegments: pathSegments ? pathSegments.slice() : [...state.segments, name],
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
        await handlePlayerMediaError(requestId, mediaInfo, "not-found");
      } else {
        setPlayerMessage(userMessage(error));
        ui.retryMedia.hidden = false;
      }
    }
  }

  async function handlePlayerMediaError(requestId, mediaInfo, sourceFailure) {
    if (requestId !== state.playerRequest || !ui.dialog.open) return;
    const nativeMessage = sourceFailure === "not-found"
      ? "Le fichier est absent ou le navigateur ne peut pas lire ce média."
      : nativeMediaErrorMessage(mediaInfo.kind);
    const status = await recheckGrant(mediaInfo.grantId);
    if (requestId !== state.playerRequest || !ui.dialog.open || status === "revoked") return;
    if (status === "active") {
      hidePlayerMedia();
      setPlayerMessage(nativeMessage);
    } else {
      hidePlayerMedia();
      setPlayerMessage("Impossible de vérifier l’autorisation. Réessayez lorsque Peergos sera disponible.");
    }
    ui.retryMedia.hidden = false;
  }

  function nativeMediaErrorMessage(kind) {
    if (kind === "image") return "L’image est absente ou ne peut pas être affichée par le navigateur.";
    const media = kind === "video" ? ui.video : ui.audio;
    const error = media.error;
    const code = error && Number.isInteger(error.code) ? error.code : 0;
    const labels = {
      1: "Lecture interrompue",
      2: "Erreur réseau pendant la lecture",
      3: "Erreur de décodage du média",
      4: "Source ou format non pris en charge par ce navigateur",
    };
    const label = labels[code] || "Le fichier est absent ou le média est incompatible avec ce navigateur";
    const nativeMessage = error && typeof error.message === "string" ? error.message : "";
    if (nativeMessage.trim()) return nativeMessage;
    return code ? `${label} (MediaError ${code}).` : `${label}.`;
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

  function handleGridNavigation(event) {
    if (["input", "textarea", "select", "video", "audio"].includes(event.target.tagName.toLowerCase())
      || event.target.isContentEditable) return;
    const action = event.target.closest && event.target.closest("[data-nav-row][data-nav-index]");
    if (!action || !["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(event.key)) return;
    const rowIndex = state.keyboardRows.findIndex((row) => row.key === action.dataset.navRow);
    if (rowIndex < 0) return;
    const row = state.keyboardRows[rowIndex];
    const cardIndex = Number(action.dataset.navIndex);
    const listMode = state.view === "list";
    const horizontal = event.key === "ArrowLeft" || event.key === "ArrowRight";
    const direction = event.key === "ArrowLeft" || event.key === "ArrowUp" ? -1 : 1;

    if (listMode) {
      if (horizontal) return;
      const card = row.cards[cardIndex + direction];
      if (card) {
        const target = primaryCardAction(card);
        if (target) { event.preventDefault(); target.focus(); }
        return;
      }
      const adjacentRow = state.keyboardRows[rowIndex + direction];
      const edgeCard = adjacentRow && adjacentRow.cards[direction < 0 ? adjacentRow.cards.length - 1 : 0];
      const edgeTarget = edgeCard && primaryCardAction(edgeCard);
      if (edgeTarget) { event.preventDefault(); edgeTarget.focus(); }
      return;
    }

    if (horizontal) {
      const card = row.cards[cardIndex + direction];
      if (card) {
        const target = primaryCardAction(card);
        if (target) { event.preventDefault(); target.focus(); }
      }
      return;
    }

    const adjacentRow = state.keyboardRows[rowIndex + direction];
    if (!adjacentRow || !adjacentRow.cards.length) return;
    const currentCard = row.cards[cardIndex];
    const currentRect = currentCard.getBoundingClientRect();
    const center = currentRect.left + currentRect.width / 2;
    const nearest = adjacentRow.cards.reduce((best, candidate) => {
      const rect = candidate.getBoundingClientRect();
      const distance = Math.abs(rect.left + rect.width / 2 - center);
      return !best || distance < best.distance ? { card: candidate, distance } : best;
    }, null);
    const target = nearest && primaryCardAction(nearest.card);
    if (target) { event.preventDefault(); target.focus(); }
  }

  function primaryCardAction(card) {
    return card.querySelector(".entry-open") || card.querySelector(".entry-info");
  }

  function scheduleSessionSave() {
    if (!state.currentGrant || !state.listing || state.saveScheduled) return;
    state.saveScheduled = true;
    global.requestAnimationFrame(() => {
      state.saveScheduled = false;
      saveLocationSession();
    });
  }

  function bindEvents() {
    ui.chooseButtons.forEach((button) => button.addEventListener("click", chooseRoot));
    ui.retry.addEventListener("click", () => refreshGrants({ reloadCurrent: true }));
    ui.retryListing.addEventListener("click", () => { void loadDirectory(state.segments, { focusHeading: false, restore: true }); });
    ui.retryMedia.addEventListener("click", () => { void loadCurrentMedia(); });
    ui.search.addEventListener("input", () => {
      state.probeRequest += 1;
      if (state.currentGrant && state.listing) saveLocationSession();
      renderRows();
      if (state.currentGrant && state.listing) saveLocationSession();
    });
    ui.back.addEventListener("click", () => {
      if (ui.infoDialog.open) {
        ui.infoDialog.close();
        return;
      }
      if (ui.dialog.open) {
        ui.dialog.close();
        return;
      }
      navigateTo(state.segments.slice(0, -1), { focusHeading: true });
    });
    ui.gallery.addEventListener("click", () => updateView("gallery"));
    ui.list.addEventListener("click", () => updateView("list"));
    ui.menuToggle.addEventListener("click", openSidebar);
    ui.scrim.addEventListener("click", () => closeSidebar(true));
    ui.sidebar.querySelector(".brand").addEventListener("click", () => closeSidebar(true));
    document.addEventListener("keydown", handleSidebarKeydown);
    document.addEventListener("keydown", handleGridNavigation);
    ui.entries.addEventListener("scroll", scheduleSessionSave, true);
    global.addEventListener("scroll", scheduleSessionSave, { passive: true });
    ui.library.addEventListener("focusin", scheduleSessionSave);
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
    ui.closeInfo.addEventListener("click", () => ui.infoDialog.close());
    ui.infoDialog.addEventListener("click", (event) => {
      if (event.target === ui.infoDialog) ui.infoDialog.close();
    });
    ui.infoDialog.addEventListener("close", () => {
      const focusTarget = state.infoReturnFocus;
      state.infoReturnFocus = null;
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
