// Runs public/app.js against a minimal DOM stub and a real dev server.
// Usage: node tests/frontend/app.test.mjs <port> <path-to-png>
import fs from "node:fs";
import vm from "node:vm";
import assert from "node:assert/strict";

const [port, pngPath] = [process.argv[2], process.argv[3]];
const BASE = `http://127.0.0.1:${port}`;
const blobs = new Map();
let blobCount = 0;

class El {
  constructor(tag = "div") {
    this.tagName = tag; this.children = []; this.handlers = {}; this.style = {}; this.dataset = {};
    this.textContent = ""; this.value = ""; this.hidden = false; this.disabled = false; this.className = "";
    this.checked = false; this.type = ""; this.width = 300; this.height = 300; this.clientWidth = 380; this.clientHeight = 300;
    const self = this, set = new Set();
    this.classList = { add: (c) => set.add(c), remove: (c) => set.delete(c), toggle: (c, on) => (on ? set.add(c) : set.delete(c)), contains: (c) => set.has(c) };
  }
  addEventListener(t, f) { (this.handlers[t] ||= []).push(f); }
  async fire(t, ev = {}) { for (const f of this.handlers[t] || []) await f({ target: this, preventDefault() {}, ...ev }); }
  appendChild(c) { this.children.push(c); return c; }
  append(...c) { this.children.push(...c); }
  replaceChildren(...c) { this.children = c; }
  setAttribute() {} select() {} click() {} getContext() { return CTX; }
}
const CTX = new Proxy({}, { get: (_, k) => k === "getImageData" ? (x, y, w, h) => ({ data: new Uint8ClampedArray(w * h * 4) })
  : k === "createImageData" ? (w, h) => ({ data: new Uint8ClampedArray(w * h * 4) }) : () => {}, set: () => true });

const byId = {};
const tabs = ["hide", "extract", "detect", "bits", "results"].map((t) => Object.assign(new El("button"), { dataset: { tab: t } }));
const radio = Object.assign(new El("input"), { value: "1", checked: true });
const document = {
  getElementById: (id) => (byId[id] ||= new El()),
  createElement: (t) => new El(t),
  querySelectorAll: (sel) => (sel === ".tab" ? tabs : sel === 'input[name="chan"]' ? [radio] : sel.includes("data-show") ? [] : sel === ".btn.primary" ? [] : []),
  querySelector: () => radio,
};
class Image {
  set src(v) {
    const b = blobs.get(v);
    if (b) { this.width = (b[16] << 24) | (b[17] << 16) | (b[18] << 8) | b[19]; this.height = (b[20] << 24) | (b[21] << 16) | (b[22] << 8) | b[23]; }
    else { this.width = 96; this.height = 96; }
    setTimeout(() => this.onload && this.onload(), 0);
  }
}
class FakeBlob { constructor(parts, o = {}) { this.parts = parts; this.type = o.type || ""; } }
const URLstub = { createObjectURL: (b) => { const u = `blob:${++blobCount}`; blobs.set(u, b.parts[0]); return u; }, revokeObjectURL() {} };

const window = { addEventListener() {}, devicePixelRatio: 1 };
const ctx = vm.createContext({
  document, window, Image, Blob: FakeBlob, URL: URLstub, fetch: (p, o) => fetch(p.startsWith("/") ? BASE + p : p, o),
  atob, btoa, TextEncoder, Uint8Array, Math, Object, Number, String, JSON, Promise, setTimeout, clearTimeout, Error, TypeError,
  navigator: { clipboard: { writeText: async () => {} } }, console,
});
vm.runInContext(fs.readFileSync(new URL("../../public/app.js", import.meta.url), "utf8"), ctx);

const $ = (id) => document.getElementById(id);
const tab = async (name) => tabs.find((t) => t.dataset.tab === name).fire("click");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const until = async (cond, what, ms = 60000) => { const t = Date.now(); while (!cond()) { if (Date.now() - t > ms) throw new Error("timeout: " + what); await sleep(30); } };
const png = fs.readFileSync(pngPath);
const file = { size: png.length, name: "cover.png", type: "image/png", arrayBuffer: async () => png.buffer.slice(png.byteOffset, png.byteOffset + png.byteLength) };

// errors before any image is loaded
await tab("hide"); await $("hideBtn").fire("click");
assert.match($("hideNotice").textContent, /Open a cover image/);

// oversize upload is rejected on the client
await $("file").fire("change", { target: { files: [{ size: 3 * 1024 * 1024, name: "big.png", arrayBuffer: async () => new ArrayBuffer(1) }], value: "" } });
assert.match($("imageError").textContent, /larger than 2 MB/);

// load a real PNG
await $("file").fire("change", { target: { files: [file], value: "" } });
await until(() => $("fileName").textContent === "cover.png", "image load");
assert.match($("fileInfo").textContent, /384 x 384/);
assert.match($("fileCap").textContent, /Can hide up to 54\.0 KB/);

// validation
await $("hideBtn").fire("click"); assert.match($("hideNotice").textContent, /Type a message/);
$("message").value = "Web test message \u2713"; await $("message").fire("input");
assert.match($("capTip").textContent, /Short messages/);
await $("hideBtn").fire("click"); assert.match($("hideNotice").textContent, /Enter a key/);

// hide
$("hideKey").value = "k3y!";
await $("hideBtn").fire("click");
await until(() => /Message hidden/.test($("hideNotice").textContent) || $("hideNotice").className.includes("err"), "hide");
assert.match($("hideNotice").textContent, /Message hidden/); assert.equal($("downloadBtn").disabled, false);
assert.match($("fileName").textContent, /cover_stego\.png/);

// extract: wrong key then right key
await tab("extract");
$("extractKey").value = "WRONG"; await $("extractBtn").fire("click");
await until(() => $("extractNotice").className.includes("err"), "extract wrong");
assert.match($("extractNotice").textContent, /No hidden message was found with this key/);
$("extractKey").value = "k3y!"; await $("extractBtn").fire("click");
await until(() => $("recovered").value !== "", "extract right");
assert.equal($("recovered").value, "Web test message \u2713"); assert.equal($("copyBtn").disabled, false);

// detect with key
await tab("detect");
$("detectKey").value = "k3y!"; await $("detectBtn").fire("click");
await until(() => $("verdict").textContent !== "No result yet", "detect");
assert.equal($("verdict").textContent, "Hidden payload confirmed");
assert.equal($("models").children.length, 2); assert.match($("tConf").textContent, /\d+%/);
$("detectKey").value = ""; await $("detectBtn").fire("click");
await until(() => $("verdict").textContent !== "Hidden payload confirmed", "detect no key");
assert.match($("detectNotice").textContent, /cannot see short messages/);

// bit planes + results
await tab("bits");
await tab("results");
await until(() => $("resultsBody").children.length > 0, "results");
assert.match($("evalInfo").textContent, /training images/);
console.log("frontend flows OK");
process.exit(0);
