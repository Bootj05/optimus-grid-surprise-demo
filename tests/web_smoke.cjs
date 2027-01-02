"use strict";

/**
 * Reproduce the lightweight DOM/API smoke checks used during development.
 *
 * Run from the repository: node tests/web_smoke.cjs
 * Requires Node.js 18+ and Python 3.10+; no npm packages or browser downloads.
 * Set OPTIMUS_PYTHON when Python is available under a different executable name.
 *
 * This intentionally small DOM double exercises app.js against the REAL HTTP
 * API, including its response shape, state changes, errors, model view and JSON
 * imports. Canvas operations are recorded; no pixels or CSS layout are tested.
 * It is NOT a real browser, accessibility audit, or visual regression test.
 * The VM runs this repository's trusted app.js; it is not a security sandbox.
 */
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const assert = require("node:assert/strict");
const { spawn, execFileSync } = require("node:child_process");

const repoRoot = path.resolve(__dirname, "..");
const python = process.env.OPTIMUS_PYTHON || (process.platform === "win32" ? "python" : "python3");
if (Number(process.versions.node.split(".")[0]) < 18) {
  throw new Error("This smoke check requires Node.js 18 or newer (built-in fetch and Blob).");
}

// Read IDs, names and initial values from the actual HTML instead of maintaining
// a second manually copied fixture. Python's HTMLParser is in the stdlib.
const parseHTML = `
import json, sys
from html.parser import HTMLParser
from pathlib import Path
class Nodes(HTMLParser):
    def __init__(self):
        super().__init__()
        self.nodes = []
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if 'id' in attrs or 'data-view' in attrs:
            self.nodes.append({'tag': tag, 'attrs': attrs})
parser = Nodes()
parser.feed(Path(sys.argv[1]).read_text(encoding='utf-8'))
print(json.dumps(parser.nodes))
`;
const nodeData = JSON.parse(execFileSync(python,
  ["-c", parseHTML, path.join(repoRoot, "web", "index.html")], { encoding: "utf8" }));

// A fresh server is a child of this test process. Port 0 avoids conflicts with
// a running lab and keeps the browser-contract checks and server in one process
// namespace even in environments that isolate separate executor invocations.
const server = spawn(python, ["-u", "demo.py", "serve", "--port", "0"], {
  cwd: repoRoot, stdio: ["ignore", "pipe", "pipe"],
});
let serverReady = false;
let baseURL = "";
let serverFailure = "";
let serverOutput = "";
let serverErrors = "";
server.stdout.on("data", (data) => {
  serverOutput = (serverOutput + data.toString()).slice(-8192);
  const match = serverOutput.match(/http:\/\/127\.0\.0\.1:\d+\//);
  if (match) {
    baseURL = match[0].replace(/\/$/, "");
    serverReady = true;
  }
});
server.stderr.on("data", (data) => { serverErrors = (serverErrors + data.toString()).slice(-8192); });
server.on("error", (error) => { serverFailure = error.message; });
server.on("exit", (code, signal) => {
  if (!serverReady) serverFailure = `Python server exited (${code ?? signal}). ${serverErrors}`;
});
process.on("exit", () => server.kill());
process.on("SIGINT", () => process.exit(130));
process.on("SIGTERM", () => process.exit(143));

const nodes = new Map();
const canvasOps = [];
let raf = null;

class Element {
  constructor(tag = "div", attrs = {}) {
    this.tagName = tag.toUpperCase();
    this.attrs = { ...attrs };
    this.id = attrs.id;
    this.value = attrs.value || "";
    this.min = attrs.min || "";
    this.max = attrs.max || "";
    this.name = attrs.name || "";
    this.type = attrs.type || "";
    this.className = attrs.class || "";
    this.children = [];
    this.handlers = {};
    this.style = { setProperty() {} };
    this.dataset = {};
    this.disabled = "disabled" in attrs;
    this.textContent = "";
    this.hidden = "hidden" in attrs;
    for (const [key, value] of Object.entries(attrs)) {
      if (key.startsWith("data-")) this.dataset[key.slice(5)] = value;
    }
    this.classList = {
      add: (key) => { this.className += " " + key; },
      contains: (key) => this.className.split(" ").includes(key),
      toggle: (key, enabled) => {
        const names = this.className.split(" ").filter((name) => name !== key);
        if (enabled) names.push(key);
        this.className = names.join(" ");
      },
    };
  }
  set innerHTML(value) { this._html = value; this.children = []; }
  get innerHTML() { return this._html || ""; }
  setAttribute(key, value) { this.attrs[key] = value; }
  getAttribute(key) { return this.attrs[key]; }
  append(...children) {
    this.children.push(...children);
    for (const child of children) {
      child.parentElement = this;
      if (child.id) nodes.set(child.id, child);
    }
  }
  replaceChildren(...children) { this.children = []; this.append(...children); }
  get lastElementChild() { return this.children.at(-1); }
  addEventListener(type, handler) { (this.handlers[type] ||= []).push(handler); }
  click() {
    for (const handler of this.handlers.click || []) handler({ preventDefault() {}, target: this });
  }
  focus() {}
  getBoundingClientRect() { return { width: 1000, height: 480, left: 0, top: 0 }; }
  setPointerCapture() {}
  getContext() {
    return new Proxy({ createRadialGradient() { return { addColorStop() {} }; } }, {
      get(object, key) {
        return key in object ? object[key] : (...args) => { canvasOps.push([key, ...args]); };
      },
      set(object, key, value) { object[key] = value; return true; },
    });
  }
}

const all = nodeData.map(({ tag, attrs }) => new Element(tag, attrs));
for (const node of all) if (node.id) nodes.set(node.id, node);
const form = nodes.get("config-form");
form.elements = all.filter((node) => node.name);
form.elements.push(nodes.get("run-button"));
form.elements.namedItem = function (name) { return this.find((node) => node.name === name); };
form.reportValidity = () => true;
nodes.get("canvas-loading").append(new Element(), new Element());
nodes.get("scene").parentElement = new Element();
nodes.get("playback-speed").value = "1";

const document = {
  hidden: false,
  getElementById: (id) => nodes.get(id),
  createElement: (tag) => new Element(tag),
  createTextNode: (text) => ({ textContent: text }),
  addEventListener() {},
  querySelectorAll(selector) {
    if (selector === "[data-view]") return all.filter((node) => node.dataset.view);
    if (selector === ".strategy-tab") return nodes.get("strategy-tabs").children;
    if (selector === "#comparison-body tr[data-strategy]") return nodes.get("comparison-body").children;
    throw new Error(`Unsupported selector in the deliberately small DOM double: ${selector}`);
  },
};
let lastRun = null;
let lastQuery = null;
let forceError = false;
let exportBlob = null;
const context = {
  document,
  window: { matchMedia: () => ({ matches: true }), devicePixelRatio: 1, addEventListener() {} },
  location: { protocol: "http:" },
  performance, Intl, Math, Number, Boolean, String, Array, Object, Map, Set, Error,
  URLSearchParams, AbortController, JSON, console, Blob,
  URL: {
    createObjectURL(blob) { exportBlob = blob; return "blob:test"; },
    revokeObjectURL() {},
  },
  setTimeout, clearTimeout,
  requestAnimationFrame(callback) { raf = callback; },
  FormData: class {
    constructor(element) { this.element = element; }
    entries() {
      return this.element.elements.filter((node) => node.name && !node.disabled)
        .map((node) => [node.name, node.value]);
    }
  },
  ResizeObserver: class {
    constructor(callback) { this.callback = callback; }
    observe() { this.callback(); }
  },
  async fetch(url, options) {
    if (forceError && url.startsWith("/api/run")) {
      return { ok: false, status: 500, json: async () => ({ error: "Testfout van engine" }) };
    }
    const response = await fetch(baseURL + url, options);
    if (url.startsWith("/api/run")) {
      lastQuery = new URL(url, baseURL).searchParams;
      lastRun = await response.clone().json();
    }
    return response;
  },
};

async function waitFor(condition, label) {
  const deadline = Date.now() + 20000;
  while (!condition()) {
    if (serverFailure) throw new Error(serverFailure);
    if (Date.now() > deadline) {
      throw new Error(`Timeout: ${label}. UI: ${nodes.get("run-status").textContent}. Server: ${serverErrors}`);
    }
    await new Promise((resolve) => setTimeout(resolve, 25));
  }
}
const submit = () => {
  for (const handler of form.handlers.submit) handler({ preventDefault() {} });
};

(async () => {
 console.log('Lightweight DOM/API contract smoke — not a real browser or visual test.');
 await waitFor(()=>serverReady,'server startup');
 vm.runInNewContext(fs.readFileSync(path.join(repoRoot, 'web', 'app.js'), 'utf8'),context);
 await waitFor(()=>nodes.get('run-status').classList.contains('success'),'startup');
 assert.equal(nodes.get('strategy-tabs').children.length,6);
 assert.equal(nodes.get('comparison-body').children.length,6);
 assert.equal(nodes.get('viewer-title').textContent,'Volledig beeld + aandachtslaag');
 assert.equal(lastQuery.get('refresh_frames'),'30');
 assert.equal(lastQuery.get('threshold'),'0.18');
 assert.equal(lastRun.config.frames,180);
 for(const id of ['full','dense','static','rotating','predictive','sentinel']){
  nodes.get('strategy-'+id).click();
  assert.equal(nodes.get('viewer-title').textContent,lastRun.summary.find(x=>x.strategy===id).name);
  assert.equal(nodes.get('strategy-'+id).getAttribute('aria-selected'),'true');
 }
 assert.equal(all.find(n=>n.dataset.view==='model').getAttribute('aria-pressed'),'true');
 assert.match(nodes.get('model-source').textContent,/Herkenning leest beeldmodel v/);
 nodes.get('strategy-static').click();
 assert.equal(all.find(n=>n.dataset.view==='model').disabled,true);
 nodes.get('strategy-sentinel').click();
 assert.equal(all.find(n=>n.dataset.view==='model').disabled,false);
 console.log('PASS startup, six strategy switches, model default/source and model disabled for baselines');
 nodes.get('timeline').value='50';for(const f of nodes.get('timeline').handlers.input)f();
 assert.match(nodes.get('frame-label').textContent,/051/);
 nodes.get('step-button').click();
 assert.match(nodes.get('frame-label').textContent,/052/);
 nodes.get('play-button').click();
 assert.equal(nodes.get('play-button').getAttribute('aria-label'),'Pauzeren');
 nodes.get('play-button').click();
 for(const view of all.filter(n=>n.dataset.view)){view.click();
 assert.equal(view.getAttribute('aria-pressed'),'true');}
 console.log('PASS timeline, stepping, playback controls and camera/model/prediction/residual toggles');
 const urgentFrame=lastRun.frames.findIndex(frame=>frame.results.sentinel.attention?.urgent&&frame.results.sentinel.analysis_scope==='regions');
 assert.ok(urgentFrame>0,'Need an urgent ROI frame from the actual mixed scenario');
 nodes.get('timeline').value=String(urgentFrame);for(const f of nodes.get('timeline').handlers.input)f();
 assert.equal(nodes.get('attention-state').textContent,'URGENTE AANDACHT');
 assert.equal(nodes.get('analysis-state').textContent,'REGIOANALYSE');
 assert.equal(nodes.get('attention-state').hidden,false);
 canvasOps.length=0;raf(0);
 assert.ok(canvasOps.some(x=>x[0]==='setLineDash'&&x[1][0]===5),'ROI overlay drawing');
 nodes.get('attention-toggle').click();canvasOps.length=0;raf(0);
 assert.equal(nodes.get('attention-toggle').getAttribute('aria-pressed'),'false');
 assert.ok(!canvasOps.some(x=>x[0]==='setLineDash'),'ROI overlay hidden');
 nodes.get('attention-toggle').click();
 assert.equal(nodes.get('metric-samples').textContent,new Intl.NumberFormat('nl-NL',{maximumFractionDigits:1}).format(lastRun.summary.find(x=>x.strategy==='sentinel').analysis_cell_fraction*100));
 assert.notEqual(nodes.get('metric-attention-time').textContent,'—');
 assert.equal(lastQuery.get('tile_size'),'6');
 assert.equal(lastQuery.get('urgent_threshold'),'0.5');
 nodes.get('strategy-static').click();
 assert.equal(nodes.get('attention-state').hidden,true);
 assert.equal(nodes.get('metric-attention-time').textContent,'—');
 nodes.get('strategy-sentinel').click();
 console.log('PASS urgent ROI badge, separate analysis scope, region overlay/toggle, measured attention time and analyzed fraction');
 nodes.get('scenario').value='quiet';
 nodes.get('frames').value='60';
 submit();
 assert.equal(nodes.get('scenario').disabled,true);
 await waitFor(()=>nodes.get('run-status').classList.contains('success')&&!nodes.get('scenario').disabled,'quiet run');
 assert.equal(lastRun.config.scenario,'quiet');
 assert.equal(lastRun.config.frames,60);
 assert.equal(nodes.get('metric-recall').textContent,'—');
 assert.equal(nodes.get('metric-delay').textContent,'—');
 assert.equal(nodes.get('metric-recall-detail').textContent,'Geen objectgebeurtenissen in deze run');
 nodes.get('timeline').value='1';for(const f of nodes.get('timeline').handlers.input)f();
 assert.equal(nodes.get('attention-state').textContent,'AANDACHTSLAAG: RUSTIG');
 assert.equal(nodes.get('analysis-state').textContent,'GEEN ZWARE ANALYSE');
 assert.notEqual(JSON.stringify(lastRun.frames[1].values),JSON.stringify(lastRun.frames[1].results.sentinel.model_values));
 assert.equal(lastRun.frames[1].results.sentinel.model_updated_cells,0);
 assert.equal(lastRun.frames[1].results.sentinel.analysis_source,'visual_model');
 assert.match(nodes.get('model-update').textContent,/Bijgewerkt: 0 cellen/);
 assert.ok(nodes.get('model-source').textContent.endsWith('v'+lastRun.frames[1].results.sentinel.model_version));
 nodes.get('timeline').value='30';for(const f of nodes.get('timeline').handlers.input)f();
 assert.equal(nodes.get('attention-state').textContent,'AANDACHTSLAAG: RUSTIG');
 assert.equal(nodes.get('analysis-state').textContent,'VOLLEDIGE ANALYSE');
 console.log('PASS null metrics, quiet attention, periodic full analysis, new config and disabled controls during request');
 forceError=true;
 submit();
 await waitFor(()=>nodes.get('run-status').classList.contains('error'),'server error');
 assert.equal(nodes.get('run-status').textContent,'Testfout van engine');
 assert.equal(nodes.get('run-button').disabled,false);
 assert.equal(nodes.get('export-button').disabled,false);
 forceError=false;
 submit();
 await waitFor(()=>nodes.get('run-status').classList.contains('success'),'recovery');
 nodes.get('export-button').click();const exported=JSON.parse(await exportBlob.text());
 assert.equal(exported.config.scenario,'quiet');
 assert.equal(exported.config.frames,60);
 assert.equal(exported.summary.length,6);
 console.log('PASS visible API error, recovery and JSON export of exact replay');
 async function importFixture(name,text,size=Buffer.byteLength(text)) {nodes.get('import-file').files=[{name,size,text:async()=>text}];for(const fn of nodes.get('import-file').handlers.change)await fn();}
 await importFixture('quiet-replay.json',JSON.stringify(exported));
 assert.equal(nodes.get('run-status').classList.contains('success'),true);
 assert.match(nodes.get('run-status').textContent,/quiet-replay.json/);
 assert.match(nodes.get('experiment-id').textContent,/REPLAY/);
 assert.match(nodes.get('frame-label').textContent,/001/);
 assert.equal(all.find(n=>n.dataset.view==='model').getAttribute('aria-pressed'),'true');
 await importFixture('broken.json','{');
 assert.match(nodes.get('run-status').textContent,/geen geldige JSON/);
 const invalid=JSON.parse(JSON.stringify(exported));invalid.frames[0].results.sentinel.model_values=[[]];
 await importFixture('bad-model.json',JSON.stringify(invalid));
 assert.match(nodes.get('run-status').textContent,/ongeldig beeldmodel/);
 await importFixture('huge.json','{}',65*1024*1024);
 assert.match(nodes.get('run-status').textContent,/64 MiB/);
 await importFixture('benchmark.json',JSON.stringify({schema_version:1,kind:'benchmark'}));
 assert.match(nodes.get('run-status').textContent,/geen benchmarkrapport/);
 await importFixture('quiet-replay.json',JSON.stringify(exported));
 assert.equal(nodes.get('run-status').classList.contains('success'),true);
 assert.equal(nodes.get('import-button').disabled,false);
 assert.equal(nodes.get('run-button').disabled,false);
 console.log('PASS raw/model difference on quiet frame, model version/update display, local replay import, malformed/oversize/model-invalid rejection and recovery');
 process.exit(0);
})().catch(error=>{console.error(error);process.exit(1);});
