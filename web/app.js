"use strict";

// Rendering only: scenarios, predictions, detections and metrics all come from Python.
(() => {
  const $ = (id) => document.getElementById(id);
  const form = $("config-form");
  const canvas = $("scene");
  const ctx = canvas.getContext("2d");
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const state = {
    catalog: null, run: null, selected: "sentinel", frame: 0,
    view: "model", showSamples: true, showAttention: true, playing: false, lastTick: 0,
    dirty: true, request: null, loading: false, yaw: -0.74, tilt: 0.53,
    zoom: 1, pointer: null, hover: null, size: { width: 0, height: 0 },
  };
  const number = (value, decimals = 0) => Number.isFinite(value)
    ? new Intl.NumberFormat("nl-NL", { maximumFractionDigits: decimals }).format(value)
    : "—";
  const percent = (value, decimals = 1) => Number.isFinite(value) ? number(value * 100, decimals) : "—";
  const positionKey = (x, y) => `${x},${y}`;
  const coordinateSet = (points) => new Set((points || []).map(([x, y]) => positionKey(x, y)));
  const reasonNames = {
    initial: "Eerste volledige analyse", initialization: "Eerste volledige analyse",
    warmup: "Eerste volledige analyse", bootstrap: "Eerste volledige analyse", full: "Volledige analyse", always: "Analyse op elk frame",
    full_analysis: "Analyse op elk frame", mismatch: "Afwijking gemeten",
    sample_mismatch: "Afwijking gemeten", surprise: "Afwijking gemeten",
    periodic: "Periodieke hercontrole", periodic_refresh: "Periodieke hercontrole",
    refresh: "Periodieke hercontrole", scheduled_refresh: "Periodieke hercontrole",
    stale: "Verouderde waarneming", max_age: "Verouderde waarneming",
    uncertainty: "Onzekerheid te groot", no_surprise: "Geen afwijking op meetpunten",
    confirmation: "Geen afwijking op meetpunten", motion: "Beweging gecompenseerd",
    attention: "Aandachtsregio geselecteerd", urgent: "Urgent contrastsignaal",
    attention_regions: "Aandachtsregio geselecteerd", region_analysis: "Gerichte regioanalyse",
    broad_change: "Brede beeldverandering", full_fallback: "Volledige hercontrole",
    widespread_change: "Brede beeldverandering",
  };

  function setStatus(message, kind = "") {
    $("run-status").textContent = message;
    $("run-status").className = `run-status ${kind}`;
  }

  function rangeProgress(input) {
    const min = Number(input.min) || 0;
    const max = Number(input.max) || 1;
    const p = max > min ? (Number(input.value) - min) / (max - min) : 0;
    input.style.setProperty("--progress", `${Math.max(0, Math.min(1, p)) * 100}%`);
  }

  function updateControls() {
    $("step-value").textContent = `${$("step").value} ${Number($("step").value) === 1 ? "cel" : "cellen"}`;
    $("refresh-value").textContent = `${$("refresh").value} frames`;
    rangeProgress($("step"));
    rangeProgress($("refresh"));
    const scenario = state.catalog?.scenarios?.find((item) => item.id === $("scenario").value);
    if (scenario) $("scenario-description").textContent = scenario.description;
  }

  function setPlaying(playing) {
    state.playing = Boolean(playing && state.run);
    state.lastTick = performance.now();
    const button = $("play-button");
    button.setAttribute("aria-label", state.playing ? "Pauzeren" : "Afspelen");
    button.title = state.playing ? "Pauzeren" : "Afspelen";
    button.innerHTML = state.playing
      ? '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M5 4h3v12H5zM12 4h3v12h-3z"/></svg>'
      : '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="m6 3 11 7-11 7Z"/></svg>';
  }

  function strategyInfo(id) {
    return state.run?.strategies?.find((item) => item.id === id)
      || state.catalog?.strategies?.find((item) => item.id === id)
      || { id, name: id, description: "" };
  }

  function createStrategyTabs() {
    const parent = $("strategy-tabs");
    parent.replaceChildren();
    const strategies = [...(state.run?.strategies || state.catalog?.strategies || [])].sort((a, b) =>
      (a.id === "sentinel" ? 0 : 1) - (b.id === "sentinel" ? 0 : 1));
    strategies.forEach((strategy, index) => {
      const tab = document.createElement("button");
      tab.type = "button";
      tab.className = "strategy-tab";
      tab.id = `strategy-${strategy.id}`;
      tab.dataset.strategy = strategy.id;
      tab.role = "tab";
      tab.setAttribute("aria-controls", "scene-panel");
      tab.setAttribute("aria-selected", String(strategy.id === state.selected));
      tab.tabIndex = strategy.id === state.selected ? 0 : -1;
      const dot = document.createElement("span");
      dot.className = "tab-dot";
      dot.setAttribute("aria-hidden", "true");
      tab.append(dot, document.createTextNode(strategy.name));
      tab.addEventListener("click", () => selectStrategy(strategy.id));
      tab.addEventListener("keydown", (event) => {
        let next = index;
        if (event.key === "ArrowRight") next = (index + 1) % strategies.length;
        else if (event.key === "ArrowLeft") next = (index + strategies.length - 1) % strategies.length;
        else if (event.key === "Home") next = 0;
        else if (event.key === "End") next = strategies.length - 1;
        else return;
        event.preventDefault();
        selectStrategy(strategies[next].id);
        $(`strategy-${strategies[next].id}`).focus();
      });
      parent.append(tab);
    });
  }

  function selectStrategy(id) {
    const previous = state.selected;
    state.selected = id;
    if (id === "sentinel" && previous !== "sentinel") state.view = "model";
    document.querySelectorAll(".strategy-tab").forEach((tab) => {
      const selected = tab.dataset.strategy === id;
      tab.setAttribute("aria-selected", String(selected));
      tab.tabIndex = selected ? 0 : -1;
    });
    document.querySelectorAll("#comparison-body tr[data-strategy]").forEach((row) => {
      row.classList.toggle("selected", row.dataset.strategy === id);
    });
    const strategy = strategyInfo(id);
    $("scene-panel").setAttribute("aria-labelledby", `strategy-${id}`);
    $("strategy-description-title").textContent = strategy.name;
    $("strategy-description").textContent = strategy.description;
    updateSummary();
    updateFrame();
  }

  function updateSummary() {
    const summary = state.run?.summary?.find((item) => item.strategy === state.selected);
    if (!summary) return;
    $("metric-recall").textContent = percent(summary.event_recall, 0);
    $("metric-recall-unit").textContent = summary.event_recall === null ? "" : "%";
    $("metric-recall-detail").textContent = summary.event_count
      ? `${number(summary.detected_events)} van ${number(summary.event_count)} gebeurtenissen · hele run`
      : "Geen objectgebeurtenissen in deze run";
    $("metric-samples").textContent = percent(summary.analysis_cell_fraction);
    $("metric-samples-detail").textContent = `Goedkoop vergeleken: ${percent(summary.sample_fraction)}% van het beeld`;
    $("metric-analyses").textContent = number(summary.escalations);
    $("metric-analyses-unit").textContent = `/ ${number(state.run.frames.length)}`;
    $("metric-delay").textContent = number(summary.first_detection_median_ms, 1);
    const hasAttention = summary.strategy === "sentinel";
    $("metric-attention-time").textContent = hasAttention ? number(summary.attention_processing_p99_ms, 3) : "—";
    $("metric-attention-detail").textContent = hasAttention
      ? "Gemeten scan over het volledige beeld" : "Deze strategie heeft geen aparte aandachtslaag";
    $("metric-urgent").textContent = hasAttention ? number(summary.urgent_signals) : "—";
    $("metric-urgent-unit").textContent = hasAttention ? `/ ${number(state.run.frames.length)}` : "";
  }

  function updateComparison() {
    const body = $("comparison-body");
    body.replaceChildren();
    const summaries = [...state.run.summary].sort((a, b) =>
      (a.strategy === "sentinel" ? 0 : 1) - (b.strategy === "sentinel" ? 0 : 1));
    for (const summary of summaries) {
      const row = document.createElement("tr");
      row.dataset.strategy = summary.strategy;
      row.classList.toggle("selected", summary.strategy === state.selected);
      const nameCell = document.createElement("td");
      const button = document.createElement("button");
      button.className = "row-strategy";
      button.type = "button";
      button.innerHTML = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="m5 3 5 5-5 5"/></svg>';
      button.append(document.createTextNode(summary.name || strategyInfo(summary.strategy).name));
      button.addEventListener("click", () => selectStrategy(summary.strategy));
      nameCell.append(button);
      row.append(nameCell);
      const cells = [
        summary.event_recall === null ? "n.v.t." : `${percent(summary.event_recall, 0)}%`,
        number(summary.missed_events), `${percent(summary.analysis_cell_fraction)}%`,
        number(summary.escalations), summary.strategy === "sentinel" ? number(summary.attention_processing_p99_ms, 3) : "—",
        number(summary.processing_p99_ms, 3),
        number(summary.modeled_cost_ms, 1),
      ];
      cells.forEach((text, index) => {
        const cell = document.createElement("td");
        cell.textContent = text;
        if (index === 0 && summary.event_recall === 1) cell.className = "metric-good";
        if (index === 1 && summary.missed_events > 0) cell.className = "metric-warning";
        row.append(cell);
      });
      body.append(row);
    }
  }

  function updateEventStrip() {
    const strip = $("event-strip");
    strip.replaceChildren();
    const windows = new Map();
    const frames = state.run.frames;
    frames.forEach((frame, index) => {
      (frame.events || []).forEach((event) => {
        if (!windows.has(event.id)) windows.set(event.id, { start: index, end: index, label: event.label });
        windows.get(event.id).end = index;
      });
    });
    for (const event of windows.values()) {
      const marker = document.createElement("span");
      marker.className = "event-marker";
      marker.style.left = `${100 * event.start / frames.length}%`;
      marker.style.width = `${Math.max(.35, 100 * (event.end - event.start + 1) / frames.length)}%`;
      marker.title = `Simulatiewaarheid: ${event.label || "object"}, frame ${event.start + 1}–${event.end + 1}`;
      strip.append(marker);
    }
    strip.setAttribute("aria-label", `${windows.size} objectgebeurtenissen volgens de simulatiewaarheid. Amber markeert hun aanwezigheid.`);
    strip.title = "Amber: aanwezigheid van objecten volgens de simulatiewaarheid, onafhankelijk van detectie.";
  }

  function updateFrame() {
    if (!state.run) { state.dirty = true; return; }
    const frame = state.run.frames[state.frame];
    const result = frame.results[state.selected];
    const hasModel = Array.isArray(result.model_values);
    if (state.view === "model" && !hasModel) state.view = "actual";
    document.querySelectorAll("[data-view]").forEach((button) => {
      const active = button.dataset.view === state.view;
      button.classList.toggle("active", active);
      button.setAttribute("aria-pressed", String(active));
      button.disabled = button.dataset.view === "model" && !hasModel;
      if (button.dataset.view === "model") button.title = hasModel ? "Het actuele beeldmodel dat herkenning als invoer krijgt" : "Deze strategie of replay heeft geen beeldmodel";
    });
    const info = strategyInfo(state.selected);
    $("viewer-title").textContent = info.name;
    $("frame-label").textContent = `FRAME ${String(state.frame + 1).padStart(3, "0")} / ${state.run.frames.length}`;
    $("time-label").textContent = `${number(frame.time_ms / 1000, 2)} s`;
    $("timeline").value = String(state.frame);
    rangeProgress($("timeline"));
    const badge = $("analysis-state");
    const scope = result.analysis_scope || (result.escalated ? "full" : "none");
    badge.className = `analysis-state ${result.escalated ? "triggered" : ""}`;
    badge.textContent = scope === "regions" ? "REGIOANALYSE" : scope === "full" ? "VOLLEDIGE ANALYSE" : "GEEN ZWARE ANALYSE";
    const attention = result.attention;
    const attentionBadge = $("attention-state");
    const attentionLevel = attention?.level || "none";
    attentionBadge.hidden = state.selected !== "sentinel";
    attentionBadge.className = `attention-state ${attentionLevel}`;
    attentionBadge.textContent = attentionLevel === "urgent" ? "URGENTE AANDACHT" : attentionLevel === "notice" ? "AANDACHT GEVRAAGD" : "AANDACHTSLAAG: RUSTIG";
    attentionBadge.title = "Urgent is hier een contrastsignaal, geen oordeel over gevaar.";
    const reasons = (result.reasons || []).map((reason) => reasonNames[reason] || reason.replaceAll("_", " "));
    $("frame-reason").textContent = reasons.length ? reasons.join(" · ") : state.selected === "sentinel" ? "Volledig beeld gecontroleerd · geen aandachtssignaal" : "Geen afwijking op meetpunten";
    const regionCount = attention?.regions?.length || 0;
    $("model-source").textContent = hasModel
      ? `Herkenning leest beeldmodel v${number(result.model_version)}`
      : state.selected === "sentinel" ? "Deze replay bevat geen beeldmodel" : "Baseline: herkenning leest camerabeeld";
    $("model-update").textContent = hasModel
      ? `Bijgewerkt: ${number(result.model_updated_cells)} cellen · Oudste waarneming: ${number(result.model_max_age_frames)} frames`
      : "Camerabeeld, verwachting en afwijking blijven beschikbaar";
    const analysisText = scope === "regions" ? "Geselecteerde regio’s geanalyseerd." : scope === "full" ? "Volledige analyse uitgevoerd." : "Geen zware analyse uitgevoerd.";
    canvas.setAttribute("aria-label", `${info.name}, frame ${state.frame + 1}. ${result.sampled.length} vergelijkingspunten, ${result.surprises.length} gemeten afwijkingen, ${regionCount} aandachtsregio’s, ${result.detections.length} gedetecteerde cellen. ${analysisText} Sleep om te draaien; pijltjestoetsen draaien, plus en min zoomen.`);
    state.dirty = true;
  }

  function configFromForm() {
    const config = { ...state.catalog.defaults };
    // Keep imported dimensions and timing when rerunning its visible settings.
    for (const key of Object.keys(config)) {
      if (state.run?.config?.[key] !== undefined) config[key] = state.run.config[key];
    }
    for (const [key, value] of new FormData(form).entries()) {
      config[key] = key === "scenario" ? value : Number(value);
    }
    return config;
  }

  async function getJSON(url, signal) {
    const response = await fetch(url, { signal, headers: { Accept: "application/json" }, cache: "no-store" });
    let data;
    try { data = await response.json(); }
    catch { throw new Error("De server gaf geen geldige JSON terug. Start de app via python demo.py serve."); }
    if (!response.ok) {
      const message = typeof data.error === "string" ? data.error : data.error?.message || data.message;
      throw new Error(message || `De server antwoordde met status ${response.status}.`);
    }
    return data;
  }

  function applyRun(data, importedName = "") {
    state.run = data;
    state.frame = 0;
    const ids = data.summary.map((summary) => summary.strategy);
    if (!ids.includes(state.selected)) state.selected = ids.includes("sentinel") ? "sentinel" : ids[0];
    if (importedName && state.selected === "sentinel") state.view = "model";
    for (const [key, value] of Object.entries(data.config)) {
      const field = form.elements.namedItem(key);
      if (field) field.value = String(value);
    }
    updateControls();
    createStrategyTabs();
    $("timeline").max = String(data.frames.length - 1);
    $("timeline").disabled = false;
    $("play-button").disabled = false;
    $("step-button").disabled = false;
    $("export-button").disabled = false;
    $("scene-size").textContent = `${data.config.width} × ${data.config.height}`;
    $("experiment-id").textContent = `${importedName ? "REPLAY / " : ""}SEED ${data.config.seed} / ${data.frames.length} FRAMES`;
    updateComparison();
    updateEventStrip();
    selectStrategy(state.selected);
  }

  function validateReplay(data) {
    const require = (condition, message) => { if (!condition) throw new Error(`Ongeldige replay: ${message}`); };
    require(data?.schema_version === 1 && data.kind === "experiment", "open een experiment-JSON met frametrace, geen benchmarkrapport.");
    const cfg = data.config;
    require(cfg && Number.isInteger(cfg.width) && cfg.width > 0 && cfg.width <= 128
      && Number.isInteger(cfg.height) && cfg.height > 0 && cfg.height <= 128, "de beeldafmetingen ontbreken of zijn te groot.");
    require(Number.isFinite(cfg.dt_ms) && cfg.dt_ms > 0 && Number.isInteger(cfg.seed)
      && typeof cfg.scenario === "string" && cfg.scenario.length <= 128, "ongeldige tijdstap, seed of scenario.");
    require(Array.isArray(data.frames) && data.frames.length > 0 && data.frames.length <= 1000
      && cfg.width * cfg.height * data.frames.length <= 1_000_000, "maximaal 1.000 frames en 1.000.000 cel-frames zijn toegestaan.");
    require(Array.isArray(data.strategies) && data.strategies.length > 0 && data.strategies.length <= 16
      && Array.isArray(data.summary) && data.summary.length === data.strategies.length, "strategiegegevens ontbreken.");
    const ids = new Set();
    for (const strategy of data.strategies) {
      require(typeof strategy.id === "string" && /^[a-z0-9_-]{1,48}$/.test(strategy.id) && !ids.has(strategy.id)
        && typeof strategy.name === "string" && strategy.name.length <= 200
        && typeof strategy.description === "string" && strategy.description.length <= 3000, "ongeldige strategiebeschrijving.");
      ids.add(strategy.id);
    }
    const summaryIds = new Set();
    const metricKeys = ["event_count", "detected_events", "missed_events", "event_recall", "first_detection_median_ms",
      "escalations", "sample_fraction", "analysis_cell_fraction", "processing_p99_ms", "modeled_cost_ms"];
    for (const summary of data.summary) {
      require(ids.has(summary.strategy) && !summaryIds.has(summary.strategy), "samenvatting en strategieën verschillen.");
      summaryIds.add(summary.strategy);
      for (const key of metricKeys) require(summary[key] === null || Number.isFinite(summary[key]), `ongeldige metriek ${key}.`);
    }
    const validPoint = (point) => Array.isArray(point) && point.length === 2
      && Number.isInteger(point[0]) && Number.isInteger(point[1])
      && point[0] >= 0 && point[0] < cfg.width && point[1] >= 0 && point[1] < cfg.height;
    const grid = (values) => Array.isArray(values) && values.length === cfg.height
      && values.every((row) => Array.isArray(row) && row.length === cfg.width
        && row.every((v) => Number.isFinite(v) && v >= 0 && v <= 1));
    for (const [index, frame] of data.frames.entries()) {
      require(frame.index === index && Number.isFinite(frame.time_ms) && frame.time_ms >= 0 && grid(frame.values), `ongeldig camerabeeld op frame ${index}.`);
      require(Array.isArray(frame.events) && frame.events.length <= cfg.width * cfg.height, `ongeldige events op frame ${index}.`);
      for (const event of frame.events) require(typeof event.id === "string" && typeof event.label === "string"
        && Array.isArray(event.cells) && event.cells.length <= cfg.width * cfg.height && event.cells.every(validPoint), `ongeldige eventcoördinaten op frame ${index}.`);
      for (const id of ids) {
        const result = frame.results?.[id];
        require(result && typeof result.escalated === "boolean" && Array.isArray(result.reasons)
          && result.reasons.every((reason) => typeof reason === "string") && grid(result.predicted), `ontbrekend of ongeldig resultaat voor ${id} op frame ${index}.`);
        for (const key of ["sampled", "surprises", "detections"]) require(Array.isArray(result[key])
          && result[key].length <= cfg.width * cfg.height && result[key].every(validPoint), `ongeldige ${key} op frame ${index}.`);
        require(result.model_values == null || grid(result.model_values), `ongeldig beeldmodel op frame ${index}.`);
        if (result.attention != null) {
          const attention = result.attention;
          require(["none", "notice", "urgent"].includes(attention.level) && typeof attention.urgent === "boolean"
            && Array.isArray(attention.regions) && attention.regions.length <= cfg.width * cfg.height, `ongeldige aandacht op frame ${index}.`);
          for (const region of attention.regions) require(validPoint([region.x, region.y])
            && Number.isInteger(region.width) && region.width > 0 && region.x + region.width <= cfg.width
            && Number.isInteger(region.height) && region.height > 0 && region.y + region.height <= cfg.height
            && Number.isFinite(region.score) && region.score >= 0 && region.score <= 1, `ongeldige aandachtsregio op frame ${index}.`);
        }
      }
    }
    return data;
  }

  async function importReplay(file) {
    if (!file || state.loading) return;
    setPlaying(false);
    state.loading = true;
    $("import-button").disabled = true;
    $("run-button").disabled = true;
    $("canvas-loading").hidden = false;
    $("canvas-loading").lastElementChild.textContent = "Replay controleren…";
    try {
      if (file.size > 64 * 1024 * 1024) throw new Error("De replay mag maximaal 64 MiB groot zijn.");
      let data;
      try { data = JSON.parse(await file.text()); }
      catch { throw new Error("Dit bestand bevat geen geldige JSON."); }
      validateReplay(data);
      applyRun(data, file.name);
      $("canvas-empty").hidden = true;
      setStatus(`${file.name} · ${data.frames.length} frames · lokaal geladen`, "success");
    } catch (error) {
      setStatus(error.message, "error");
    } finally {
      state.loading = false;
      $("import-button").disabled = false;
      $("run-button").disabled = false;
      $("canvas-loading").hidden = true;
      $("import-file").value = "";
    }
  }

  async function runExperiment() {
    if (!state.catalog || !form.reportValidity()) return;
    const config = configFromForm();
    if (state.request) state.request.abort();
    const controller = new AbortController();
    state.request = controller;
    state.loading = true;
    setPlaying(false);
    for (const element of form.elements) element.disabled = true;
    $("import-button").disabled = true;
    $("canvas-loading").hidden = false;
    $("canvas-empty").hidden = true;
    $("canvas-loading").lastElementChild.textContent = "Alle strategieën vergelijken…";
    setStatus("De Python-engine rekent alle strategieën door…");
    const timeout = setTimeout(() => controller.abort(), 90000);
    try {
      const query = new URLSearchParams(Object.entries(config).map(([key, value]) => [key, String(value)]));
      const data = await getJSON(`/api/run?${query}`, controller.signal);
      if (!Array.isArray(data.frames) || !data.frames.length || !Array.isArray(data.summary)) {
        throw new Error("De server gaf geen volledig experiment terug.");
      }
      applyRun(data);
      setStatus(`${data.frames.length} frames · ${data.summary.length} strategieën · klaar`, "success");
      if (!reducedMotion) setPlaying(true);
    } catch (error) {
      const message = error.name === "AbortError"
        ? "Het experiment duurde te lang. Probeer minder frames en voer opnieuw uit."
        : error.message;
      setStatus(message, "error");
      if (!state.run) $("canvas-empty").hidden = false;
    } finally {
      clearTimeout(timeout);
      if (state.request === controller) {
        state.request = null;
        state.loading = false;
        for (const element of form.elements) element.disabled = false;
        $("import-button").disabled = false;
        $("canvas-loading").hidden = true;
      }
    }
  }

  async function initialize() {
    updateControls();
    if (!ctx) {
      $("canvas-loading").hidden = true;
      setStatus("Deze browser ondersteunt geen Canvas. Gebruik een recente browser om de scène te bekijken.", "error");
      return;
    }
    if (location.protocol === "file:") {
      $("canvas-loading").hidden = true;
      $("canvas-empty").hidden = false;
      setStatus("Start vanuit de projectmap met python demo.py serve en open het adres dat verschijnt.", "error");
      return;
    }
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 15000);
    $("run-button").disabled = true;
    $("import-button").disabled = true;
    $("canvas-loading").hidden = false;
    $("canvas-empty").hidden = true;
    try {
      state.catalog = await getJSON("/api/catalog", controller.signal);
      clearTimeout(timeout);
      const scenarios = state.catalog.scenarios;
      if (!Array.isArray(scenarios) || !scenarios.length || !Array.isArray(state.catalog.strategies)) {
        throw new Error("De server gaf geen geldige catalogus terug.");
      }
      $("scenario").replaceChildren(...scenarios.map((scenario) => {
        const option = document.createElement("option");
        option.value = scenario.id;
        option.textContent = scenario.name;
        return option;
      }));
      for (const [key, value] of Object.entries(state.catalog.defaults)) {
        const field = form.elements.namedItem(key);
        if (field) field.value = String(value);
      }
      updateControls();
      createStrategyTabs();
      await runExperiment();
    } catch (error) {
      state.catalog = null;
      $("canvas-loading").hidden = true;
      $("canvas-empty").hidden = false;
      setStatus(`Verbinding met de engine mislukt. ${error.message}`, "error");
    } finally {
      clearTimeout(timeout);
      $("run-button").disabled = false;
      $("import-button").disabled = false;
    }
  }

  // Orthographic projection gives a legible 3D view of the numeric 2D experiment.
  // Height is a visual encoding of intensity, not a physical depth measurement.
  function projection(width, height) {
    const w = state.size.width;
    const h = state.size.height;
    const cos = Math.cos(state.yaw), sin = Math.sin(state.yaw);
    const spanX = Math.abs(cos) * width + Math.abs(sin) * height;
    const spanY = Math.abs(sin) * width + Math.abs(cos) * height;
    const scale = Math.min((w - 64) / spanX, (h - 122) / (spanY * state.tilt + 3.8)) * state.zoom;
    const cx = w / 2, cy = h * 0.60;
    const project = (x, y, z = 0) => {
      x -= width / 2;
      y -= height / 2;
      return [cx + (cos * x - sin * y) * scale, cy + (sin * x + cos * y) * scale * state.tilt - z * scale];
    };
    return { project, cos, sin, scale, cx, cy };
  }

  function path(points, fill, stroke, lineWidth = 1) {
    if (!points.length) return;
    ctx.beginPath();
    ctx.moveTo(points[0][0], points[0][1]);
    for (let i = 1; i < points.length; i++) ctx.lineTo(points[i][0], points[i][1]);
    ctx.closePath();
    if (fill) { ctx.fillStyle = fill; ctx.fill(); }
    if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = lineWidth; ctx.stroke(); }
  }

  function drawLine(a, b, color, width = 1) {
    ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]);
    ctx.strokeStyle = color; ctx.lineWidth = width; ctx.stroke();
  }

  function sceneData() {
    const frame = state.run?.frames[state.frame];
    if (!frame) return null;
    const result = frame.results[state.selected];
    const observed = frame.values;
    const prediction = result.predicted;
    let values = observed;
    if (state.view === "model") values = result.model_values || observed;
    else if (state.view === "prediction") values = prediction;
    else if (state.view === "residual") values = observed.map((row, y) => row.map((value, x) => Math.abs(value - prediction[y][x])));
    return { frame, result, values, height: values.length, width: values[0].length };
  }

  function render() {
    if (!ctx) return;
    state.dirty = false;
    const w = state.size.width, h = state.size.height;
    if (!w || !h) return;
    ctx.clearRect(0, 0, w, h);
    const background = ctx.createRadialGradient(w * .5, h * .5, 10, w * .5, h * .5, w * .65);
    background.addColorStop(0, "#182c35"); background.addColorStop(1, "#0c161c");
    ctx.fillStyle = background; ctx.fillRect(0, 0, w, h);
    const data = sceneData();
    if (!data) return;
    const { values, width, height, result } = data;
    const { project, sin, cos, scale } = projection(width, height);
    const base = [project(-.08, -.08), project(width + .08, -.08), project(width + .08, height + .08), project(-.08, height + .08)];
    ctx.save();
    ctx.shadowColor = "#0009"; ctx.shadowBlur = 34; ctx.shadowOffsetY = 17;
    path(base, "#102129", "#527984", 1);
    ctx.restore();
    const sampled = coordinateSet(result.sampled);
    const surprises = coordinateSet(result.surprises);
    const detected = coordinateSet(result.detections);
    const cells = [];
    for (let y = 0; y < height; y++) {
      for (let x = 0; x < width; x++) cells.push({ x, y, v: values[y][x], depth: sin * (x + .5) + cos * (y + .5) });
    }
    cells.sort((a, b) => a.depth - b.depth);
    for (const { x, y, v } of cells) {
      const key = positionKey(x, y);
      const isResidual = state.view === "residual";
      const raised = isResidual ? v > state.run.config.threshold : v >= .7;
      const z = raised ? (isResidual ? Math.max(.18, v * 3.5) : Math.max(.6, (v - .4) * 5.2)) : 0;
      const p00 = project(x, y), p10 = project(x + 1, y), p11 = project(x + 1, y + 1), p01 = project(x, y + 1);
      const floor = Math.round(32 + Math.min(v, .65) * 28);
      path([p00, p10, p11, p01], `rgb(${floor - 10},${floor + 4},${floor + 12})`, "#3a586744", .55);
      if (raised) {
        const top = [project(x + .06, y + .06, z), project(x + .94, y + .06, z), project(x + .94, y + .94, z), project(x + .06, y + .94, z)];
        const bottom = [project(x + .06, y + .06), project(x + .94, y + .06), project(x + .94, y + .94), project(x + .06, y + .94)];
        const walls = [];
        if (cos > 0) walls.push({ indices: [2, 3], fill: isResidual ? "#9e4f43" : "#8d6a43" });
        else walls.push({ indices: [0, 1], fill: isResidual ? "#9e4f43" : "#8d6a43" });
        if (sin > 0) walls.push({ indices: [1, 2], fill: isResidual ? "#713c37" : "#675439" });
        else walls.push({ indices: [3, 0], fill: isResidual ? "#713c37" : "#675439" });
        for (const wall of walls) {
          const [a, b] = wall.indices;
          path([bottom[a], bottom[b], top[b], top[a]], wall.fill, "#0d171d44", .7);
        }
        const topFill = isResidual ? "#ef9b82" : state.view === "prediction" ? "#8daea2" : state.view === "model" ? "#85b9b0" : "#d2ad78";
        path(top, topFill, "#f6dab033", .7);
        if (detected.has(key) && state.view !== "residual") path(top, null, "#9be9cb", Math.max(1, scale * .055));
      }
      const point = project(x + .5, y + .5, z + .025);
      if (state.showSamples && sampled.has(key)) {
        ctx.beginPath(); ctx.arc(point[0], point[1], Math.max(1.1, Math.min(2.4, scale * .09)), 0, Math.PI * 2);
        ctx.fillStyle = surprises.has(key) ? "#ffb19a" : "#70dfbf";
        ctx.fill();
      }
      if (surprises.has(key)) {
        path([project(x + .11, y + .11, z + .04), project(x + .89, y + .11, z + .04), project(x + .89, y + .89, z + .04), project(x + .11, y + .89, z + .04)], "#e68c6e19", "#f39078", Math.max(.9, scale * .055));
      }
    }
    if (state.showAttention && result.attention?.regions?.length) {
      const regions = result.attention.regions;
      ctx.save();
      ctx.setLineDash([5, 3]);
      for (const [index, region] of regions.entries()) {
        const urgent = result.attention.urgent && region.score >= state.run.config.urgent_threshold;
        const x2 = Math.min(width, region.x + region.width);
        const y2 = Math.min(height, region.y + region.height);
        const outline = [project(region.x, region.y, .06), project(x2, region.y, .06), project(x2, y2, .06), project(region.x, y2, .06)];
        path(outline, urgent ? "#ef8e7c12" : "#b0a7f214", urgent ? "#f6a28d" : "#b9b0f4", 1.6);
        if (regions.length <= 12 && scale >= 8) {
          const label = project(region.x + .25, region.y + .3, .15);
          ctx.fillStyle = urgent ? "#ffd3c3" : "#d8d2ff";
          ctx.font = "8px ui-monospace, monospace";
          ctx.textAlign = "left";
          ctx.fillText(`A${index + 1} · ${number(region.score, 2)}`, label[0], label[1]);
        }
      }
      ctx.restore();
    }
    // Scale marks remain useful at different grid sizes and camera rotations.
    ctx.font = "8px ui-monospace, monospace";
    ctx.textAlign = "center"; ctx.fillStyle = "#52717f";
    for (let x = 0; x <= width; x += Math.max(1, Math.round(width / 6))) {
      const a = project(x, height + .2), b = project(x, height + .55), t = project(x, height + 1.15);
      drawLine(a, b, "#50727f", .8); ctx.fillText(String(x), t[0], t[1]);
    }
    for (let y = 0; y <= height; y += Math.max(1, Math.round(height / 5))) {
      const a = project(-.2, y), b = project(-.55, y), t = project(-1.2, y);
      drawLine(a, b, "#50727f", .8); ctx.fillText(String(y), t[0], t[1] + 3);
    }
    const north = project(width + 1, 0);
    ctx.fillStyle = "#7d9ca6"; ctx.font = "9px ui-monospace, monospace";
    ctx.fillText("X", north[0], north[1]);
    if (state.hover) drawHover(data, project);
  }

  function drawHover(data, project) {
    const { x, y } = state.hover;
    if (x < 0 || y < 0 || x >= data.width || y >= data.height) return;
    path([project(x, y, .03), project(x + 1, y, .03), project(x + 1, y + 1, .03), project(x, y + 1, .03)], "#c2fff215", "#c2fff2aa", 1);
    const v = data.values[y][x];
    $("cell-readout").textContent = `X ${x} · Y ${y} · ${state.view === "residual" ? "Afwijking" : "Intensiteit"} ${number(v, 3)}`;
  }

  function resize() {
    const rect = canvas.getBoundingClientRect();
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    state.size = { width: rect.width, height: rect.height };
    canvas.width = Math.round(rect.width * ratio);
    canvas.height = Math.round(rect.height * ratio);
    if (ctx) ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    state.dirty = true;
  }

  function animate(now) {
    if (state.playing && state.run && !state.loading) {
      const speed = Number($("playback-speed").value);
      const interval = state.run.config.dt_ms / speed;
      if (now - state.lastTick >= interval) {
        const jump = Math.max(1, Math.floor((now - state.lastTick) / interval));
        state.lastTick += jump * interval;
        state.frame = Math.min(state.frame + jump, state.run.frames.length - 1);
        updateFrame();
        if (state.frame === state.run.frames.length - 1) setPlaying(false);
      }
    }
    if (state.dirty) render();
    requestAnimationFrame(animate);
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (state.catalog) runExperiment();
    else initialize();
  });
  form.addEventListener("input", () => {
    updateControls();
    if (state.run && !state.loading) setStatus("Instellingen gewijzigd. Voer het experiment opnieuw uit.");
  });
  $("play-button").addEventListener("click", () => {
    if (!state.run) return;
    if (!state.playing && state.frame === state.run.frames.length - 1) {
      state.frame = 0; updateFrame();
    }
    setPlaying(!state.playing);
  });
  $("step-button").addEventListener("click", () => {
    if (!state.run) return;
    setPlaying(false);
    state.frame = Math.min(state.frame + 1, state.run.frames.length - 1);
    updateFrame();
  });
  $("timeline").addEventListener("input", () => {
    setPlaying(false); state.frame = Number($("timeline").value); updateFrame();
  });
  $("playback-speed").addEventListener("change", () => { state.lastTick = performance.now(); });
  document.querySelectorAll("[data-view]").forEach((button) => {
    button.addEventListener("click", () => {
      if (button.disabled) return;
      state.view = button.dataset.view;
      document.querySelectorAll("[data-view]").forEach((item) => {
        const active = item === button;
        item.classList.toggle("active", active);
        item.setAttribute("aria-pressed", String(active));
      });
      state.dirty = true;
    });
  });
  $("camera-reset").addEventListener("click", () => {
    state.yaw = -.74; state.tilt = .53; state.zoom = 1; state.hover = null;
    state.dirty = true;
  });
  $("samples-toggle").addEventListener("click", () => {
    state.showSamples = !state.showSamples;
    $("samples-toggle").classList.toggle("active", state.showSamples);
    $("samples-toggle").setAttribute("aria-pressed", String(state.showSamples));
    state.dirty = true;
  });
  $("attention-toggle").addEventListener("click", () => {
    state.showAttention = !state.showAttention;
    $("attention-toggle").classList.toggle("active", state.showAttention);
    $("attention-toggle").setAttribute("aria-pressed", String(state.showAttention));
    state.dirty = true;
  });
  $("import-button").addEventListener("click", () => $("import-file").click());
  $("import-file").addEventListener("change", () => importReplay($("import-file").files?.[0]));
  $("export-button").addEventListener("click", () => {
    if (!state.run) return;
    const blob = new Blob([JSON.stringify(state.run, null, 2) + "\n"], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    const scenario = String(state.run.config.scenario).replace(/[^a-z0-9_-]/gi, "_");
    link.href = url;
    link.download = `optimus-${scenario}-seed-${state.run.config.seed}.json`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
  });
  canvas.addEventListener("pointerdown", (event) => {
    state.pointer = { id: event.pointerId, x: event.clientX, y: event.clientY };
    state.hover = null;
    canvas.setPointerCapture(event.pointerId);
  });
  canvas.addEventListener("pointermove", (event) => {
    if (state.pointer?.id === event.pointerId) {
      state.yaw += (event.clientX - state.pointer.x) * .007;
      state.tilt = Math.min(.85, Math.max(.22, state.tilt + (event.clientY - state.pointer.y) * .002));
      state.pointer.x = event.clientX; state.pointer.y = event.clientY;
      state.dirty = true;
      return;
    }
    if (!state.run) return;
    const rect = canvas.getBoundingClientRect();
    const width = state.run.config.width, height = state.run.config.height;
    const { sin, cos, scale, cx, cy } = projection(width, height);
    const rx = (event.clientX - rect.left - cx) / scale;
    const ry = (event.clientY - rect.top - cy) / (scale * state.tilt);
    const x = Math.floor(cos * rx + sin * ry + width / 2);
    const y = Math.floor(-sin * rx + cos * ry + height / 2);
    state.hover = x >= 0 && x < width && y >= 0 && y < height ? { x, y } : null;
    if (!state.hover) $("cell-readout").textContent = "Sleep om te draaien · scroll om te zoomen";
    state.dirty = true;
  });
  const releasePointer = () => { state.pointer = null; };
  canvas.addEventListener("pointerup", releasePointer);
  canvas.addEventListener("pointercancel", releasePointer);
  canvas.addEventListener("lostpointercapture", releasePointer);
  canvas.addEventListener("pointerleave", () => {
    state.hover = null; $("cell-readout").textContent = "Sleep om te draaien · scroll om te zoomen"; state.dirty = true;
  });
  canvas.addEventListener("wheel", (event) => {
    event.preventDefault();
    state.zoom = Math.max(.55, Math.min(2, state.zoom * Math.exp(-event.deltaY * .001)));
    state.dirty = true;
  }, { passive: false });
  canvas.addEventListener("keydown", (event) => {
    if (event.key === "ArrowLeft") state.yaw -= .1;
    else if (event.key === "ArrowRight") state.yaw += .1;
    else if (event.key === "ArrowUp") state.tilt = Math.min(.85, state.tilt + .05);
    else if (event.key === "ArrowDown") state.tilt = Math.max(.22, state.tilt - .05);
    else if (event.key === "+" || event.key === "=") state.zoom = Math.min(2, state.zoom * 1.1);
    else if (event.key === "-") state.zoom = Math.max(.55, state.zoom / 1.1);
    else if (event.key === " ") { if (state.run) $("play-button").click(); }
    else return;
    event.preventDefault(); state.dirty = true;
  });
  document.addEventListener("visibilitychange", () => { if (document.hidden) setPlaying(false); });
  if (typeof ResizeObserver !== "undefined") new ResizeObserver(resize).observe(canvas.parentElement);
  else window.addEventListener("resize", resize);
  resize();
  requestAnimationFrame(animate);
  initialize();
})();
