/* ============================================================
   HEW2026 Ver0.5 — キャンバス描画
   純粋な Vanilla JS。ライブラリ・CDN は使わない。

   - 1,024×1,024px 固定、最大 10 レイヤー
   - 元に戻す・やり直すは直近 50 操作（レイヤー操作を含む）
   - ペンを離した時点とレイヤー操作完了時に IndexedDB へ一時保存
   - 期限・完成で固定し、60 秒の保存猶予だけ再試行できる
   ============================================================ */
(() => {
  "use strict";

  const root = document.getElementById("drawing-app");
  if (!root) return;

  const SIZE = Number(root.dataset.canvasSize) || 1024;
  const MAX_LAYERS = Number(root.dataset.maxLayers) || 10;
  const HISTORY_LIMIT = 50;
  const DB_NAME = "hew2026-drawing";
  const DB_STORE = "documents";
  const artworkId = root.dataset.artworkId;
  const storageKey = `artwork:${artworkId}`;

  const config = {
    artworkId,
    deadline: root.dataset.deadline || "",
    serverNow: root.dataset.serverNow || "",
    graceUntil: root.dataset.graceUntil || "",
    graceSeconds: Number(root.dataset.graceSeconds) || 60,
    canvasSize: SIZE,
    maxLayers: MAX_LAYERS,
    finishUrl: root.dataset.finishUrl,
    saveUrl: root.dataset.saveUrl,
    draftUrl: root.dataset.draftUrl,
    csrfToken:
      root.dataset.csrfToken ||
      (document.querySelector('meta[name="csrf-token"]') || {}).content ||
      "",
  };

  const dom = {
    canvas: document.getElementById("drawing-canvas"),
    timer: document.getElementById("drawing-timer"),
    status: document.getElementById("drawing-status"),
    finish: document.getElementById("finish-button"),
    layerList: document.getElementById("layer-list"),
    addLayer: document.getElementById("add-layer"),
    tools: Array.from(document.querySelectorAll(".tool-button")),
    brushSize: document.getElementById("brush-size"),
    brushSizeValue: document.getElementById("brush-size-value"),
    brushColor: document.getElementById("brush-color"),
    swatches: Array.from(document.querySelectorAll(".color-swatch")),
    undo: document.getElementById("undo-button"),
    redo: document.getElementById("redo-button"),
    historyCount: document.getElementById("history-count"),
    savePanel: document.getElementById("save-panel"),
    saveButton: document.getElementById("save-button"),
    saveStatus: document.getElementById("save-status"),
    downloadButton: document.getElementById("download-button"),
  };

  if (!dom.canvas) return;
  const displayCtx = dom.canvas.getContext("2d");

  const deadlineMs = config.deadline ? Date.parse(config.deadline) : Infinity;
  const serverOffset = config.serverNow
    ? Date.parse(config.serverNow) - Date.now()
    : 0;

  const state = {
    canDraw: root.dataset.canDraw === "true",
    canSave: root.dataset.canSave === "true",
    saved: root.dataset.saved === "true",
    status: root.dataset.status || "",
    finished:
      root.dataset.saved === "true" ||
      root.dataset.status === "finished" ||
      root.dataset.status === "expired",
    finishing: false,
    saving: false,
    tool: "pen",
    color: "#17161b",
    size: 6,
    graceUntilMs: config.graceUntil
      ? Date.parse(config.graceUntil)
      : 0,
  };

  let layers = [];
  let activeLayerId = null;
  let undoStack = [];
  let redoStack = [];
  let stroke = null;
  let compositePending = false;
  let graceTimer = null;
  let idbPromise = null;

  function nowMs() {
    return Date.now() + serverOffset;
  }

  function newId() {
    if (window.crypto && typeof window.crypto.randomUUID === "function") {
      return window.crypto.randomUUID();
    }
    return `layer-${Date.now()}-${Math.random().toString(16).slice(2)}`;
  }

  function createLayer(name, data, id) {
    const canvas = document.createElement("canvas");
    canvas.width = SIZE;
    canvas.height = SIZE;
    return {
      id: id || newId(),
      name: name || "レイヤー",
      visible: true,
      opacity: 1,
      data: data || "",
      canvas,
    };
  }

  function layerById(id) {
    return layers.find((layer) => layer.id === id) || null;
  }

  function activeLayer() {
    return layerById(activeLayerId) || layers[layers.length - 1] || null;
  }

  function canEdit() {
    return (
      state.canDraw &&
      !state.finished &&
      !state.saved &&
      nowMs() < deadlineMs
    );
  }

  function setStatus(message) {
    if (dom.status) dom.status.textContent = message;
  }

  function setSaveStatus(message) {
    if (dom.saveStatus) dom.saveStatus.textContent = message;
  }

  /* ---------- IndexedDB ---------- */

  function openDb() {
    if (!("indexedDB" in window)) return Promise.resolve(null);
    if (idbPromise) return idbPromise;
    idbPromise = new Promise((resolve) => {
      const request = window.indexedDB.open(DB_NAME, 1);
      request.onupgradeneeded = () => {
        const db = request.result;
        if (!db.objectStoreNames.contains(DB_STORE)) {
          db.createObjectStore(DB_STORE);
        }
      };
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => resolve(null);
    });
    return idbPromise;
  }

  async function idbGet(key) {
    const db = await openDb();
    if (!db) return null;
    return new Promise((resolve) => {
      try {
        const request = db
          .transaction(DB_STORE, "readonly")
          .objectStore(DB_STORE)
          .get(key);
        request.onsuccess = () => resolve(request.result || null);
        request.onerror = () => resolve(null);
      } catch (error) {
        resolve(null);
      }
    });
  }

  async function idbPut(key, value) {
    const db = await openDb();
    if (!db) return false;
    return new Promise((resolve) => {
      try {
        const request = db
          .transaction(DB_STORE, "readwrite")
          .objectStore(DB_STORE)
          .put(value, key);
        request.onsuccess = () => resolve(true);
        request.onerror = () => resolve(false);
      } catch (error) {
        resolve(false);
      }
    });
  }

  async function idbDelete(key) {
    const db = await openDb();
    if (!db) return;
    try {
      db.transaction(DB_STORE, "readwrite")
        .objectStore(DB_STORE)
        .delete(key);
    } catch (error) {
      /* 削除できなくても保存自体は完了している */
    }
  }

  function snapshot(layer) {
    return {
      id: layer.id,
      name: layer.name,
      visible: layer.visible,
      opacity: layer.opacity,
      data: layer.data || "",
    };
  }

  async function persist() {
    if (state.saved) return;
    const record = {
      version: 1,
      artworkId,
      deadline: config.deadline,
      updatedAt: Date.now(),
      activeLayerId,
      layers: layers.map(snapshot),
      undo: undoStack,
      redo: redoStack,
    };
    await idbPut(storageKey, record);
  }

  /* ---------- 描画 ---------- */

  function composite() {
    displayCtx.clearRect(0, 0, SIZE, SIZE);
    displayCtx.fillStyle = "#ffffff";
    displayCtx.fillRect(0, 0, SIZE, SIZE);
    for (const layer of layers) {
      if (!layer.visible) continue;
      displayCtx.globalAlpha = layer.opacity;
      displayCtx.drawImage(layer.canvas, 0, 0);
    }
    displayCtx.globalAlpha = 1;
  }

  function scheduleComposite() {
    if (compositePending) return;
    compositePending = true;
    window.requestAnimationFrame(() => {
      compositePending = false;
      composite();
    });
  }

  function toPoint(event) {
    const rect = dom.canvas.getBoundingClientRect();
    const scaleX = SIZE / rect.width;
    const scaleY = SIZE / rect.height;
    return {
      x: Math.max(0, Math.min(SIZE, (event.clientX - rect.left) * scaleX)),
      y: Math.max(0, Math.min(SIZE, (event.clientY - rect.top) * scaleY)),
    };
  }

  function hexToRgb(hex) {
    const normalized = (hex || "#000000").replace("#", "");
    const value =
      normalized.length === 3
        ? normalized
            .split("")
            .map((part) => part + part)
            .join("")
        : normalized;
    const number = parseInt(value, 16);
    return {
      r: (number >> 16) & 255,
      g: (number >> 8) & 255,
      b: number & 255,
    };
  }

  function brushSettings(tool, size) {
    if (tool === "marker") {
      return { width: size * 1.5, alpha: 0.32, blur: 0, erase: false };
    }
    if (tool === "soft") {
      return { width: size * 2, alpha: 0.1, blur: size * 0.8, erase: false };
    }
    if (tool === "eraser") {
      return { width: size, alpha: 1, blur: 0, erase: true };
    }
    return { width: size, alpha: 1, blur: 0, erase: false };
  }

  function applyBrush(ctx, tool, color, size) {
    const settings = brushSettings(tool, size);
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    ctx.lineWidth = settings.width;
    if (settings.erase) {
      ctx.globalCompositeOperation = "destination-out";
      ctx.strokeStyle = "rgba(0, 0, 0, 1)";
      ctx.fillStyle = "rgba(0, 0, 0, 1)";
    } else {
      ctx.globalCompositeOperation = "source-over";
      const rgb = hexToRgb(color);
      const style = `rgba(${rgb.r}, ${rgb.g}, ${rgb.b}, ${settings.alpha})`;
      ctx.strokeStyle = style;
      ctx.fillStyle = style;
      if (settings.blur && "filter" in ctx) {
        ctx.filter = `blur(${settings.blur}px)`;
      }
    }
    return settings;
  }

  function drawDot(layer, point, tool, color, size) {
    const ctx = layer.canvas.getContext("2d");
    ctx.save();
    const settings = applyBrush(ctx, tool, color, size);
    ctx.beginPath();
    ctx.arc(point.x, point.y, Math.max(settings.width / 2, 0.5), 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }

  function drawSegment(layer, from, to, tool, color, size) {
    const ctx = layer.canvas.getContext("2d");
    ctx.save();
    applyBrush(ctx, tool, color, size);
    ctx.beginPath();
    ctx.moveTo(from.x, from.y);
    ctx.lineTo(to.x, to.y);
    ctx.stroke();
    ctx.restore();
  }

  function pointerDown(event) {
    if (!canEdit() || event.button > 0) return;
    const layer = activeLayer();
    if (!layer) return;
    if (!layer.visible) {
      setStatus("非表示のレイヤーには描けません。表示に切り替えてください。");
      return;
    }
    event.preventDefault();
    if (dom.canvas.setPointerCapture) {
      try {
        dom.canvas.setPointerCapture(event.pointerId);
      } catch (error) {
        /* 取得できなくても描画は続けられる */
      }
    }
    const point = toPoint(event);
    stroke = {
      layer,
      before: layer.data,
      last: point,
      tool: state.tool,
      color: state.color,
      size: state.size,
    };
    drawDot(layer, point, state.tool, state.color, state.size);
    scheduleComposite();
  }

  function pointerMove(event) {
    if (!stroke) return;
    event.preventDefault();
    const point = toPoint(event);
    drawSegment(
      stroke.layer,
      stroke.last,
      point,
      stroke.tool,
      stroke.color,
      stroke.size
    );
    stroke.last = point;
    scheduleComposite();
  }

  function pointerUp(event) {
    if (!stroke) return;
    if (event && event.pointerId !== undefined) {
      try {
        dom.canvas.releasePointerCapture(event.pointerId);
      } catch (error) {
        /* 解放できなくても問題ない */
      }
    }
    const layer = stroke.layer;
    if (!canEdit()) {
      // 期限・完成で固定された場合は、進行中のストロークを取り消す。
      layer.data = stroke.before || "";
      stroke = null;
      paintLayerData(layer, layer.data).then(composite);
      return;
    }
    layer.data = layer.canvas.toDataURL("image/png");
    pushHistory({
      kind: "stroke",
      layerId: layer.id,
      before: stroke.before,
      after: layer.data,
    });
    stroke = null;
    composite();
    persist();
  }

  /* ---------- 履歴（直近 50 操作） ---------- */

  function pushHistory(entry) {
    undoStack.push(entry);
    if (undoStack.length > HISTORY_LIMIT) undoStack.shift();
    redoStack = [];
    updateHistoryUi();
  }

  function updateHistoryUi() {
    const editable = canEdit();
    if (dom.undo) dom.undo.disabled = !editable || undoStack.length === 0;
    if (dom.redo) dom.redo.disabled = !editable || redoStack.length === 0;
    if (dom.historyCount) {
      dom.historyCount.textContent = `履歴 ${undoStack.length} / ${HISTORY_LIMIT}`;
    }
  }

  function paintLayerData(layer, dataUrl) {
    return new Promise((resolve) => {
      const ctx = layer.canvas.getContext("2d");
      ctx.clearRect(0, 0, SIZE, SIZE);
      if (!dataUrl) {
        resolve();
        return;
      }
      const image = new Image();
      image.onload = () => {
        ctx.drawImage(image, 0, 0, SIZE, SIZE);
        resolve();
      };
      image.onerror = () => resolve();
      image.src = dataUrl;
    });
  }

  function insertLayerSilently(layer, index) {
    const position = Math.max(0, Math.min(index, layers.length));
    layers.splice(position, 0, layer);
    activeLayerId = layer.id;
  }

  function removeLayerSilently(layerId) {
    const index = layers.findIndex((layer) => layer.id === layerId);
    if (index < 0) return;
    layers.splice(index, 1);
    if (!layers.some((layer) => layer.id === activeLayerId)) {
      activeLayerId = layers.length ? layers[layers.length - 1].id : null;
    }
  }

  function moveLayerSilently(from, to) {
    if (from < 0 || to < 0 || from >= layers.length || to >= layers.length) {
      return;
    }
    const [layer] = layers.splice(from, 1);
    layers.splice(to, 0, layer);
  }

  async function layerFromSnapshot(snap) {
    const layer = createLayer(snap.name, snap.data, snap.id);
    layer.visible = !!snap.visible;
    layer.opacity = Number(snap.opacity);
    await paintLayerData(layer, snap.data || "");
    return layer;
  }

  async function applyHistory(entry, direction) {
    const undo = direction === "undo";
    if (entry.kind === "stroke") {
      const layer = layerById(entry.layerId);
      if (!layer) return;
      layer.data = undo ? entry.before || "" : entry.after || "";
      await paintLayerData(layer, layer.data);
    } else if (entry.kind === "add") {
      if (undo) {
        removeLayerSilently(entry.layer.id);
      } else {
        insertLayerSilently(await layerFromSnapshot(entry.layer), entry.index);
      }
    } else if (entry.kind === "remove") {
      if (undo) {
        insertLayerSilently(await layerFromSnapshot(entry.layer), entry.index);
      } else {
        removeLayerSilently(entry.layer.id);
      }
    } else if (entry.kind === "move") {
      moveLayerSilently(undo ? entry.to : entry.from, undo ? entry.from : entry.to);
    } else if (entry.kind === "visibility") {
      const layer = layerById(entry.layerId);
      if (layer) layer.visible = undo ? entry.from : entry.to;
    } else if (entry.kind === "opacity") {
      const layer = layerById(entry.layerId);
      if (layer) layer.opacity = undo ? entry.from : entry.to;
    }
    composite();
    renderLayerList();
    updateHistoryUi();
  }

  async function undo() {
    if (!canEdit() || undoStack.length === 0) return;
    const entry = undoStack.pop();
    await applyHistory(entry, "undo");
    redoStack.push(entry);
    updateHistoryUi();
    persist();
  }

  async function redo() {
    if (!canEdit() || redoStack.length === 0) return;
    const entry = redoStack.pop();
    await applyHistory(entry, "redo");
    undoStack.push(entry);
    updateHistoryUi();
    persist();
  }

  /* ---------- レイヤー操作 ---------- */

  function addLayer() {
    if (!canEdit()) return;
    if (layers.length >= MAX_LAYERS) {
      setStatus(`レイヤーは最大 ${MAX_LAYERS} 枚です。`);
      return;
    }
    const layer = createLayer(`レイヤー${layers.length + 1}`);
    layers.push(layer);
    activeLayerId = layer.id;
    pushHistory({ kind: "add", index: layers.length - 1, layer: snapshot(layer) });
    renderLayerList();
    composite();
    persist();
  }

  function deleteLayer(layerId) {
    if (!canEdit()) return;
    if (layers.length <= 1) {
      setStatus("レイヤーは最低 1 枚必要です。");
      return;
    }
    const index = layers.findIndex((layer) => layer.id === layerId);
    if (index < 0) return;
    const layer = layers[index];
    pushHistory({ kind: "remove", index, layer: snapshot(layer) });
    removeLayerSilently(layerId);
    renderLayerList();
    composite();
    persist();
  }

  function moveLayer(layerId, delta) {
    if (!canEdit()) return;
    const from = layers.findIndex((layer) => layer.id === layerId);
    const to = from + delta;
    if (from < 0 || to < 0 || to >= layers.length) return;
    moveLayerSilently(from, to);
    pushHistory({ kind: "move", from, to });
    renderLayerList();
    composite();
    persist();
  }

  function toggleVisibility(layerId) {
    if (!canEdit()) return;
    const layer = layerById(layerId);
    if (!layer) return;
    const before = layer.visible;
    layer.visible = !before;
    pushHistory({
      kind: "visibility",
      layerId,
      from: before,
      to: layer.visible,
    });
    renderLayerList();
    composite();
    persist();
  }

  function changeOpacity(layer, value, previous) {
    if (!canEdit()) return;
    const from = Number(previous);
    const to = Number(value);
    if (Math.abs(from - to) < 0.0001) return;
    pushHistory({ kind: "opacity", layerId: layer.id, from, to });
    persist();
  }

  function renderLayerList() {
    if (!dom.layerList) return;
    dom.layerList.textContent = "";
    const editable = canEdit();

    for (let index = layers.length - 1; index >= 0; index -= 1) {
      const layer = layers[index];
      const item = document.createElement("li");
      item.className = "layer-row";
      if (layer.id === activeLayerId) item.classList.add("is-active");
      item.addEventListener("click", () => {
        activeLayerId = layer.id;
        renderLayerList();
      });

      const head = document.createElement("div");
      head.className = "layer-row-head";

      const visibility = document.createElement("button");
      visibility.type = "button";
      visibility.className = "layer-chip";
      visibility.textContent = layer.visible ? "表示" : "非表示";
      visibility.setAttribute("aria-pressed", String(layer.visible));
      visibility.setAttribute(
        "aria-label",
        `${layer.name} を${layer.visible ? "非表示" : "表示"}にする`
      );
      visibility.disabled = !editable;
      visibility.addEventListener("click", (event) => {
        event.stopPropagation();
        toggleVisibility(layer.id);
      });

      const name = document.createElement("span");
      name.className = "layer-name";
      name.textContent = layer.name;

      const up = document.createElement("button");
      up.type = "button";
      up.className = "layer-chip";
      up.textContent = "↑";
      up.setAttribute("aria-label", `${layer.name} を上へ`);
      up.disabled = !editable || index === layers.length - 1;
      up.addEventListener("click", (event) => {
        event.stopPropagation();
        moveLayer(layer.id, 1);
      });

      const down = document.createElement("button");
      down.type = "button";
      down.className = "layer-chip";
      down.textContent = "↓";
      down.setAttribute("aria-label", `${layer.name} を下へ`);
      down.disabled = !editable || index === 0;
      down.addEventListener("click", (event) => {
        event.stopPropagation();
        moveLayer(layer.id, -1);
      });

      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "layer-chip layer-chip-danger";
      remove.textContent = "削除";
      remove.setAttribute("aria-label", `${layer.name} を削除`);
      remove.disabled = !editable || layers.length <= 1;
      remove.addEventListener("click", (event) => {
        event.stopPropagation();
        deleteLayer(layer.id);
      });

      head.append(visibility, name, up, down, remove);
      item.appendChild(head);

      const opacityLabel = document.createElement("label");
      opacityLabel.className = "layer-opacity";
      const opacityText = document.createElement("span");
      opacityText.textContent = "不透明度";
      const slider = document.createElement("input");
      slider.type = "range";
      slider.min = "0";
      slider.max = "100";
      slider.value = String(Math.round(layer.opacity * 100));
      slider.disabled = !editable;
      slider.setAttribute(
        "aria-label",
        `${layer.name} の不透明度 ${Math.round(layer.opacity * 100)}%`
      );
      const opacityValue = document.createElement("span");
      opacityValue.className = "layer-opacity-value";
      opacityValue.textContent = `${Math.round(layer.opacity * 100)}%`;

      let opacityStart = layer.opacity;
      slider.addEventListener("pointerdown", (event) => {
        event.stopPropagation();
        opacityStart = layer.opacity;
      });
      slider.addEventListener("focus", () => {
        opacityStart = layer.opacity;
      });
      slider.addEventListener("input", () => {
        layer.opacity = Number(slider.value) / 100;
        opacityValue.textContent = `${slider.value}%`;
        scheduleComposite();
      });
      slider.addEventListener("change", () => {
        changeOpacity(layer, layer.opacity, opacityStart);
      });

      opacityLabel.append(opacityText, slider, opacityValue);
      item.appendChild(opacityLabel);
      dom.layerList.appendChild(item);
    }
  }

  /* ---------- タイマー・固定・保存 ---------- */

  function formatSeconds(totalSeconds) {
    const safe = Math.max(0, Math.ceil(totalSeconds));
    const minutes = Math.floor(safe / 60);
    const seconds = safe % 60;
    return `${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;
  }

  function freezeCanvas() {
    state.canDraw = false;
    state.finished = true;
    dom.canvas.classList.add("is-frozen");
    if (dom.finish) dom.finish.disabled = true;
    if (dom.undo) dom.undo.disabled = true;
    if (dom.redo) dom.redo.disabled = true;
    if (dom.addLayer) dom.addLayer.disabled = true;
    dom.tools.forEach((button) => {
      button.disabled = true;
    });
    if (dom.brushSize) dom.brushSize.disabled = true;
    if (dom.brushColor) dom.brushColor.disabled = true;
    dom.swatches.forEach((button) => {
      button.disabled = true;
    });
    renderLayerList();
  }

  function showSavePanel() {
    if (dom.savePanel) dom.savePanel.hidden = false;
    if (dom.saveButton) dom.saveButton.disabled = !state.canSave;
    if (dom.downloadButton) {
      dom.downloadButton.hidden = state.canSave || state.saved;
    }
  }

  function updateGrace() {
    if (!state.graceUntilMs) return;
    const remaining = state.graceUntilMs - nowMs();
    if (remaining > 0) {
      setSaveStatus(`保存猶予 残り ${Math.ceil(remaining / 1000)} 秒`);
      if (dom.saveButton) {
        dom.saveButton.disabled = !state.canSave || state.saving;
      }
      return;
    }
    state.canSave = false;
    if (graceTimer) {
      window.clearInterval(graceTimer);
      graceTimer = null;
    }
    if (dom.saveButton) dom.saveButton.disabled = true;
    if (dom.downloadButton) dom.downloadButton.hidden = false;
    setSaveStatus(
      "保存猶予が切れました。この作品は出品できません。合成 PNG を端末へ保存してください。"
    );
  }

  function startGraceCountdown() {
    if (graceTimer) window.clearInterval(graceTimer);
    updateGrace();
    graceTimer = window.setInterval(updateGrace, 250);
  }

  function updateTimer() {
    if (!dom.timer) return;
    const remaining = (deadlineMs - nowMs()) / 1000;
    dom.timer.textContent = formatSeconds(remaining);
    if (remaining > 0) return;
    if (!state.finished && !state.saved) {
      freezeCanvas();
      setStatus("制限時間が終了しました。描画を固定して保存の準備をします。");
      finishSession();
    }
  }

  async function postForm(url, fields) {
    const body = new FormData();
    body.append("csrf_token", config.csrfToken);
    Object.entries(fields || {}).forEach(([key, value]) => {
      body.append(key, value);
    });
    return fetch(url, {
      method: "POST",
      body,
      credentials: "same-origin",
      headers: { Accept: "application/json" },
    });
  }

  async function finishSession() {
    if (state.finishing || state.saved) return;
    state.finishing = true;
    setStatus("描画を固定しています...");
    try {
      const response = await postForm(config.finishUrl, {});
      const data = await response.json().catch(() => ({}));
      if (!response.ok || !data.ok) {
        throw new Error(data.message || "描画の固定に失敗しました。");
      }
      state.canSave = !!data.can_save;
      if (data.save_grace_until) {
        state.graceUntilMs = Date.parse(data.save_grace_until);
      }
      showSavePanel();
      startGraceCountdown();
      if (state.canSave) {
        setStatus("描画を固定しました。60秒以内に正式保存してください。");
      } else {
        setStatus("保存猶予が切れています。端末への保存だけ利用できます。");
      }
      persist();
    } catch (error) {
      setStatus(`${error.message} 3秒後に再試行します。`);
      window.setTimeout(finishSession, 3000);
    } finally {
      state.finishing = false;
    }
  }

  function exportComposite() {
    const canvas = document.createElement("canvas");
    canvas.width = SIZE;
    canvas.height = SIZE;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, SIZE, SIZE);
    for (const layer of layers) {
      if (!layer.visible) continue;
      ctx.globalAlpha = layer.opacity;
      ctx.drawImage(layer.canvas, 0, 0);
    }
    ctx.globalAlpha = 1;
    return canvas;
  }

  function canvasToBlob(canvas) {
    return new Promise((resolve, reject) => {
      canvas.toBlob((blob) => {
        if (blob) resolve(blob);
        else reject(new Error("PNG を作成できませんでした。"));
      }, "image/png");
    });
  }

  function dataUrlToBlob(dataUrl) {
    const [header, payload] = dataUrl.split(",");
    const mimeMatch = /data:(.*?);base64/.exec(header || "");
    const mime = mimeMatch ? mimeMatch[1] : "image/png";
    const binary = window.atob(payload || "");
    const bytes = new Uint8Array(binary.length);
    for (let index = 0; index < binary.length; index += 1) {
      bytes[index] = binary.charCodeAt(index);
    }
    return new Blob([bytes], { type: mime });
  }

  async function saveOfficial() {
    if (!state.canSave || state.saving) return;
    state.saving = true;
    if (dom.saveButton) dom.saveButton.disabled = true;
    setSaveStatus("正式保存しています...");
    try {
      const form = new FormData();
      form.append("csrf_token", config.csrfToken);
      const compositeBlob = await canvasToBlob(exportComposite());
      form.append("png", compositeBlob, "composite.png");

      const manifest = {
        version: 1,
        width: SIZE,
        height: SIZE,
        layers: [],
      };
      for (let index = 0; index < layers.length; index += 1) {
        const layer = layers[index];
        if (!layer.data) {
          layer.data = layer.canvas.toDataURL("image/png");
        }
        form.append(
          "layers",
          dataUrlToBlob(layer.data),
          `layer-${index + 1}.png`
        );
        manifest.layers.push({
          name: layer.name,
          order: index + 1,
          visible: layer.visible,
          opacity: Math.round(layer.opacity * 1000) / 1000,
        });
      }
      form.append("manifest", JSON.stringify(manifest));

      const response = await fetch(config.saveUrl, {
        method: "POST",
        body: form,
        credentials: "same-origin",
        headers: { Accept: "application/json" },
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok || !data.ok) {
        if (data.code === "grace_expired") {
          state.canSave = false;
          if (dom.saveButton) dom.saveButton.disabled = true;
          if (dom.downloadButton) dom.downloadButton.hidden = false;
          setSaveStatus(
            data.message ||
              "保存猶予が切れました。合成 PNG を端末へ保存してください。"
          );
        } else {
          setSaveStatus(
            `${data.message || "保存に失敗しました。"} もう一度お試しください。`
          );
          if (dom.saveButton) dom.saveButton.disabled = false;
        }
        return;
      }

      state.saved = true;
      state.canSave = false;
      state.finished = true;
      await idbDelete(storageKey);
      setSaveStatus("正式保存しました。下書き画面へ移動します。");
      if (dom.downloadButton) dom.downloadButton.hidden = true;
      window.setTimeout(() => {
        window.location.href = data.draft_url || config.draftUrl;
      }, 900);
    } catch (error) {
      setSaveStatus(
        "通信に失敗しました。保存猶予内にもう一度お試しください。"
      );
      if (dom.saveButton) dom.saveButton.disabled = false;
    } finally {
      state.saving = false;
    }
  }

  async function downloadComposite() {
    try {
      const blob = await canvasToBlob(exportComposite());
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `hew2026-artwork-${artworkId}.png`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (error) {
      setSaveStatus("端末保存用の PNG を作成できませんでした。");
    }
  }

  /* ---------- 復元・初期化 ---------- */

  async function restore() {
    const record = await idbGet(storageKey);
    if (!record || record.version !== 1) return false;
    if (record.deadline !== config.deadline) return false;
    if (!Array.isArray(record.layers) || record.layers.length === 0) {
      return false;
    }

    const restored = [];
    for (const snap of record.layers.slice(0, MAX_LAYERS)) {
      const layer = createLayer(snap.name, snap.data || "", snap.id);
      layer.visible = !!snap.visible;
      layer.opacity = Number(snap.opacity);
      await paintLayerData(layer, layer.data);
      restored.push(layer);
    }
    layers = restored;
    activeLayerId = layers.some((layer) => layer.id === record.activeLayerId)
      ? record.activeLayerId
      : layers[layers.length - 1].id;
    undoStack = Array.isArray(record.undo)
      ? record.undo.slice(-HISTORY_LIMIT)
      : [];
    redoStack = Array.isArray(record.redo)
      ? record.redo.slice(-HISTORY_LIMIT)
      : [];
    return true;
  }

  function bindEvents() {
    dom.canvas.addEventListener("pointerdown", pointerDown);
    dom.canvas.addEventListener("pointermove", pointerMove);
    dom.canvas.addEventListener("pointerup", pointerUp);
    dom.canvas.addEventListener("pointercancel", pointerUp);
    dom.canvas.addEventListener("pointerleave", (event) => {
      if (stroke && event.buttons === 0) pointerUp(event);
    });
    dom.canvas.addEventListener("contextmenu", (event) => {
      event.preventDefault();
    });

    if (dom.finish) {
      dom.finish.addEventListener("click", () => {
        if (!canEdit()) return;
        const ok = window.confirm(
          "完成すると絵が固定され、加筆できなくなります。よろしいですか？"
        );
        if (!ok) return;
        freezeCanvas();
        setStatus("描画を固定しています...");
        finishSession();
      });
    }

    if (dom.addLayer) dom.addLayer.addEventListener("click", addLayer);
    if (dom.undo) dom.undo.addEventListener("click", undo);
    if (dom.redo) dom.redo.addEventListener("click", redo);

    dom.tools.forEach((button) => {
      button.addEventListener("click", () => {
        if (!canEdit()) return;
        state.tool = button.dataset.tool || "pen";
        dom.tools.forEach((other) => {
          other.setAttribute(
            "aria-pressed",
            other === button ? "true" : "false"
          );
        });
      });
    });

    if (dom.brushSize) {
      dom.brushSize.addEventListener("input", () => {
        state.size = Number(dom.brushSize.value) || 1;
        if (dom.brushSizeValue) {
          dom.brushSizeValue.textContent = String(state.size);
        }
      });
    }

    if (dom.brushColor) {
      dom.brushColor.addEventListener("input", () => {
        state.color = dom.brushColor.value;
      });
    }

    dom.swatches.forEach((button) => {
      button.addEventListener("click", () => {
        if (!canEdit()) return;
        const color = button.dataset.color;
        if (!color) return;
        state.color = color;
        if (dom.brushColor) dom.brushColor.value = color;
      });
    });

    if (dom.saveButton) {
      dom.saveButton.addEventListener("click", saveOfficial);
    }
    if (dom.downloadButton) {
      dom.downloadButton.addEventListener("click", (event) => {
        event.preventDefault();
        downloadComposite();
      });
    }
  }

  async function init() {
    bindEvents();

    const restored = await restore();
    if (!restored) {
      const initial = createLayer("レイヤー1");
      layers = [initial];
      activeLayerId = initial.id;
    } else {
      setStatus("前回の続きを復元しました。");
    }

    renderLayerList();
    composite();
    updateHistoryUi();

    if (state.saved) {
      freezeCanvas();
      showSavePanel();
      setStatus("この作品は正式保存済みです。");
    } else if (state.status === "expired") {
      freezeCanvas();
      showSavePanel();
      setSaveStatus(
        "保存猶予が切れました。合成 PNG を端末へ保存してください。"
      );
      setStatus(
        "保存猶予が切れました。この作品は出品できません。端末への保存だけ利用できます。"
      );
    } else if (state.status === "finished" || state.canSave) {
      freezeCanvas();
      showSavePanel();
      startGraceCountdown();
    }

    if (!state.canDraw) {
      dom.canvas.classList.add("is-frozen");
      if (dom.finish) dom.finish.disabled = true;
    }

    updateTimer();
    window.setInterval(updateTimer, 250);
  }

  init();
})();
