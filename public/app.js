"use strict";
(() => {
  const $ = (id) => document.getElementById(id);
  const MAX_BYTES = 2 * 1024 * 1024;
  const PAGES = {
    hide: ["Hide Message", "Encrypt a text message with AES-256 and hide it inside a PNG image."],
    extract: ["Extract Message", "Recover and decrypt a hidden message from a stego image using its key."],
    detect: ["Detect Hidden Data", "Analyze any image with two trained models (Decision Tree and Random Forest)."],
    bits: ["Bit Planes", "Each image is 8 layers of bits. Hidden data lives in Bit 0, the least significant."],
    results: ["Model Results", "How the two detection models performed on images they were never trained on."],
  };
  const state = { bytes: null, name: "", type: "", img: null, heat: null, stegoBlob: null, plain: "", tab: "hide", busy: 0 };

  // ---------- helpers
  const fmtBytes = (n) => {
    if (n < 1024) return `${n} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
    return `${(n / 1024 / 1024).toFixed(1)} MB`;
  };
  const pct = (x, d = 0) => `${(x * 100).toFixed(d)}%`;
  const notice = (id, text, kind = "info") => {
    const el = $(id);
    el.textContent = text || "";
    el.className = `notice ${kind}`;
  };
  const setBar = (id, frac, kind = "") => {
    const el = $(id);
    el.style.width = `${Math.max(0, Math.min(1, frac)) * 100}%`;
    el.className = `fill ${kind}`;
  };
  const toBase64 = (bytes) => {
    let s = "";
    const chunk = 0x8000;
    for (let i = 0; i < bytes.length; i += chunk) s += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
    return btoa(s);
  };
  const fromBase64 = (b64) => Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
  const isPng = (b) => b && b.length > 8 && b[0] === 0x89 && b[1] === 0x50 && b[2] === 0x4e && b[3] === 0x47;
  const busy = (on) => {
    state.busy += on ? 1 : -1;
    $("loading").hidden = state.busy <= 0;
    document.querySelectorAll(".btn.primary").forEach((b) => (b.disabled = state.busy > 0));
  };

  async function api(path, body) {
    busy(true);
    try {
      const res = await fetch(path, {
        method: body ? "POST" : "GET",
        headers: body ? { "Content-Type": "application/json" } : undefined,
        body: body ? JSON.stringify(body) : undefined,
      });
      let data = null;
      try { data = await res.json(); } catch (_) { /* not JSON */ }
      if (!res.ok) {
        const msg = data && data.error ? data.error
          : res.status === 413 ? "The upload is too large. Use an image under 2 MB."
          : `The server returned an error (${res.status}). Please try again.`;
        throw new Error(msg);
      }
      return data;
    } catch (e) {
      if (e instanceof TypeError) throw new Error("Could not reach the server. Check your connection.");
      throw e;
    } finally {
      busy(false);
    }
  }

  // ---------- image card
  const canvas = $("preview");
  const ctx = canvas.getContext("2d");

  function drawPreview() {
    const dpr = window.devicePixelRatio || 1;
    const w = canvas.clientWidth, h = canvas.clientHeight;
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    if (!state.img) return;
    const s = Math.min((w - 16) / state.img.width, (h - 16) / state.img.height);
    const dw = state.img.width * s, dh = state.img.height * s;
    const x = (w - dw) / 2, y = (h - dh) / 2;
    ctx.imageSmoothingEnabled = s < 1;
    ctx.drawImage(state.img, x, y, dw, dh);
    if (state.heat && $("heatToggle").checked && state.tab === "detect") {
      ctx.imageSmoothingEnabled = true;
      ctx.drawImage(state.heat, x, y, state.heat.width * 4 * s, state.heat.height * 4 * s);
    }
  }

  async function loadFile(file) {
    notice("imageError", "");
    if (!file) return;
    if (file.size > MAX_BYTES) return notice("imageError", "The image is larger than 2 MB. Use a smaller image.", "err");
    const bytes = new Uint8Array(await file.arrayBuffer());
    await setImage(bytes, file.name, file.type);
  }

  async function setImage(bytes, name, type) {
    const blob = new Blob([bytes], { type: type || "image/png" });
    const url = URL.createObjectURL(blob);
    const img = new Image();
    try {
      await new Promise((ok, bad) => { img.onload = ok; img.onerror = bad; img.src = url; });
    } catch (_) {
      URL.revokeObjectURL(url);
      return notice("imageError", "The file is not a valid or readable image.", "err");
    }
    Object.assign(state, { bytes, name, type: blob.type, img, heat: null, stegoBlob: null, plain: "" });
    $("dropHint").classList.add("gone");
    $("fileName").textContent = name;
    $("fileInfo").textContent = `${img.width} x ${img.height} px  |  ${fmtBytes(bytes.length)}`;
    const png = isPng(bytes);
    const cap = Math.max(0, Math.floor((img.width * img.height * 3 - 32) / 8));
    state.capacity = png ? cap : 0;
    $("fileCap").textContent = png ? `Can hide up to ${fmtBytes(cap)}` : "Not a PNG: cannot hide data in it";
    $("downloadBtn").disabled = true;
    ["hideNotice", "extractNotice", "detectNotice"].forEach((id) => notice(id, ""));
    resetDetect();
    $("recovered").value = "";
    $("copyBtn").disabled = $("saveTxtBtn").disabled = true;
    updateCapacity();
    drawPreview();
    if (state.tab === "bits") drawPlanes();
  }

  $("openBtn").addEventListener("click", () => $("file").click());
  $("file").addEventListener("change", (e) => { loadFile(e.target.files[0]); e.target.value = ""; });
  const drop = $("drop");
  drop.addEventListener("click", () => { if (!state.img) $("file").click(); });
  drop.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); $("file").click(); } });
  ["dragenter", "dragover"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
  drop.addEventListener("drop", (e) => loadFile(e.dataTransfer.files[0]));
  window.addEventListener("resize", () => { drawPreview(); });
  $("heatToggle").addEventListener("change", drawPreview);

  // ---------- tabs
  function showTab(tab) {
    state.tab = tab;
    document.querySelectorAll(".tab").forEach((t) => {
      const on = t.dataset.tab === tab;
      t.classList.toggle("active", on);
      t.setAttribute("aria-selected", on);
    });
    ["hide", "extract", "detect", "bits", "results"].forEach((t) => ($(`tab-${t}`).hidden = t !== tab));
    $("title").textContent = PAGES[tab][0];
    $("subtitle").textContent = PAGES[tab][1];
    $("layout").classList.toggle("full", tab === "results");
    $("heatToggleWrap").hidden = tab !== "detect";
    drawPreview();
    if (tab === "bits") drawPlanes();
    if (tab === "results") loadResults();
  }
  document.querySelectorAll(".tab").forEach((t) => t.addEventListener("click", () => showTab(t.dataset.tab)));
  document.querySelectorAll("[data-show]").forEach((c) =>
    c.addEventListener("change", () => ($(c.dataset.show).type = c.checked ? "text" : "password")));

  // ---------- hide
  function updateCapacity() {
    const msg = $("message").value;
    const bytes = new TextEncoder().encode(msg).length;
    $("count").textContent = `${msg.length.toLocaleString()} characters`;
    const tip = $("capTip");
    if (!state.img || !state.capacity) {
      $("capLabel").textContent = state.img ? "Open a PNG image to hide data." : "Open a PNG image to see its capacity.";
      setBar("capFill", 0);
      return notice("capTip", "");
    }
    const n = msg ? bytes + 53 : 0;
    const frac = n / state.capacity;
    $("capLabel").textContent = `Capacity used: ${fmtBytes(n)} of ${fmtBytes(state.capacity)}  (${pct(frac, 1)})`;
    setBar("capFill", Math.min(frac, 1), frac > 1 ? "bad" : "");
    if (frac > 1) notice("capTip", "The message is too large for this image.", "err");
    else if (frac > 0 && frac < 0.02) notice("capTip", "Short messages are very hard to detect. The AI scan will most likely report this image as clean.", "warn");
    else notice("capTip", "");
  }
  $("message").addEventListener("input", updateCapacity);

  $("hideBtn").addEventListener("click", async () => {
    const message = $("message").value, key = $("hideKey").value;
    if (!state.img) return notice("hideNotice", "Open a cover image first.", "err");
    if (!isPng(state.bytes)) return notice("hideNotice", "Only PNG images can hold a message (JPEG would destroy it).", "err");
    if (!message) return notice("hideNotice", "Type a message to hide.", "err");
    if (!key) return notice("hideNotice", "Enter a key. It is needed to read the message back later.", "err");
    notice("hideNotice", "Encrypting and hiding...", "info");
    try {
      const out = await api("/api/hide", { image: toBase64(state.bytes), message, key });
      const bytes = fromBase64(out.image);
      const name = state.name.replace(/\.[^.]+$/, "") + "_stego.png";
      state.stegoBlob = new Blob([bytes], { type: "image/png" });
      await setImage(bytes, name, "image/png");
      state.stegoBlob = new Blob([bytes], { type: "image/png" });
      $("downloadBtn").disabled = false;
      notice("hideNotice", `Message hidden (image quality: PSNR ${out.psnr ?? "very high"} dB, changes are invisible). ` +
        "Download the stego image. It is also loaded here, so you can go straight to Extract or Detect.", "ok");
    } catch (e) {
      notice("hideNotice", e.message, "err");
    }
  });
  $("downloadBtn").addEventListener("click", () => {
    if (!state.stegoBlob) return;
    const a = document.createElement("a");
    a.href = URL.createObjectURL(state.stegoBlob);
    a.download = state.name;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  });

  // ---------- extract
  $("extractBtn").addEventListener("click", async () => {
    const key = $("extractKey").value;
    $("recovered").value = "";
    $("copyBtn").disabled = $("saveTxtBtn").disabled = true;
    if (!state.img) return notice("extractNotice", "Open the stego image first.", "err");
    if (!isPng(state.bytes)) return notice("extractNotice", "Only PNG images can hold a message.", "err");
    if (!key) return notice("extractNotice", "Enter the key that was used to hide the message.", "err");
    notice("extractNotice", "Extracting and decrypting...", "info");
    try {
      const out = await api("/api/extract", { image: toBase64(state.bytes), key });
      state.plain = out.message;
      $("recovered").value = out.message;
      $("copyBtn").disabled = $("saveTxtBtn").disabled = false;
      notice("extractNotice", "Message recovered. The authentication tag was verified.", "ok");
    } catch (e) {
      notice("extractNotice", e.message, "err");
    }
  });
  $("copyBtn").addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(state.plain); notice("extractNotice", "Copied to clipboard.", "ok"); }
    catch (_) { $("recovered").select(); notice("extractNotice", "Press Ctrl+C to copy the selected text.", "info"); }
  });
  $("saveTxtBtn").addEventListener("click", () => {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([state.plain], { type: "text/plain" }));
    a.download = "message.txt";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  });

  // ---------- detect
  function resetDetect() {
    state.heat = null;
    const v = $("verdict");
    v.textContent = "No result yet";
    v.className = "verdict";
    $("sentence").textContent = "Open an image and press Analyze Image.";
    $("pct").textContent = "";
    setBar("pFill", 0);
    $("models").replaceChildren();
    ["tSize", "tArea", "tConf"].forEach((id) => ($(id).textContent = "-"));
    notice("detectNotice", "");
  }

  $("detectBtn").addEventListener("click", async () => {
    if (!state.img) return notice("detectNotice", "Open an image first.", "err");
    notice("detectNotice", "Analyzing image...", "info");
    try {
      const r = await api("/api/detect", { image: toBase64(state.bytes), key: $("detectKey").value });
      $("verdict").textContent = r.title;
      $("verdict").className = `verdict ${r.level}`;
      $("sentence").textContent = r.sentence;
      $("pct").textContent = pct(r.stego_probability);
      setBar("pFill", r.stego_probability, r.level);
      const box = $("models");
      box.replaceChildren();
      for (const [name, p] of Object.entries(r.predictions)) {
        const row = document.createElement("div");
        row.className = "model";
        const n = document.createElement("span"); n.className = "name"; n.textContent = name;
        const bar = document.createElement("div"); bar.className = "bar";
        const fill = document.createElement("div"); fill.className = `fill ${p.label === "Stego" ? "bad" : "good"}`;
        fill.style.width = pct(p.stego_probability);
        bar.appendChild(fill);
        const v = document.createElement("span"); v.className = "val"; v.textContent = `${p.label}  ${pct(p.stego_probability)}`;
        row.append(n, bar, v);
        box.appendChild(row);
      }
      const flagged = r.stego_probability >= 0.5 || r.key_payload;
      $("tSize").textContent = flagged ? `~${fmtBytes(r.estimated_payload_bytes)}` : "-";
      $("tArea").textContent = pct(r.anomaly_density);
      $("tConf").textContent = pct(r.confidence);
      if (r.heat) {
        const h = new Image();
        h.onload = () => { state.heat = h; drawPreview(); };
        h.src = `data:image/png;base64,${r.heat}`;
      } else { state.heat = null; drawPreview(); }
      if (r.key_payload) notice("detectNotice", "Confirmed by the key. The message itself is not decrypted here; use Extract Message.", "ok");
      else if (r.key_checked) notice("detectNotice", "This key does not match any StegoSense payload in the image.", "warn");
      else if (r.stego_probability < 0.5) notice("detectNotice", "The AI cannot see short messages (under about 2% of the image). Enter the key and analyze again to check for certain.", "info");
      else notice("detectNotice", "");
    } catch (e) {
      resetDetect();
      notice("detectNotice", e.message, "err");
    }
  });

  // ---------- bit planes (computed in the browser)
  const planesBox = $("planes");
  for (let bit = 0; bit < 8; bit++) {
    const cell = document.createElement("div");
    cell.className = "plane" + (bit === 0 ? " lsb" : "");
    const c = document.createElement("canvas");
    c.id = `plane${bit}`; c.width = 8; c.height = 8;
    const cap = document.createElement("div");
    cap.textContent = bit === 0 ? "Bit 0 (least significant)" : bit === 7 ? "Bit 7 (most significant)" : `Bit ${bit}`;
    cell.append(c, cap);
    planesBox.appendChild(cell);
  }
  function drawPlanes() {
    if (!state.img) return;
    const chan = Number(document.querySelector('input[name="chan"]:checked').value);
    const scale = Math.min(1, 480 / Math.max(state.img.width, state.img.height));
    const w = Math.max(1, Math.round(state.img.width * scale)), h = Math.max(1, Math.round(state.img.height * scale));
    const src = document.createElement("canvas");
    src.width = w; src.height = h;
    const sctx = src.getContext("2d");
    sctx.imageSmoothingEnabled = false;           // keep original pixel values
    sctx.drawImage(state.img, 0, 0, w, h);
    const px = sctx.getImageData(0, 0, w, h).data;
    for (let bit = 0; bit < 8; bit++) {
      const c = $(`plane${bit}`);
      c.width = w; c.height = h;
      const out = c.getContext("2d").createImageData(w, h);
      for (let i = 0; i < w * h; i++) {
        const r = px[i * 4], g = px[i * 4 + 1], b = px[i * 4 + 2];
        const v = chan === 3 ? Math.round(0.299 * r + 0.587 * g + 0.114 * b) : px[i * 4 + chan];
        const on = ((v >> bit) & 1) * 255;
        out.data[i * 4] = out.data[i * 4 + 1] = out.data[i * 4 + 2] = on;
        out.data[i * 4 + 3] = 255;
      }
      c.getContext("2d").putImageData(out, 0, 0);
    }
  }
  document.querySelectorAll('input[name="chan"]').forEach((r) => r.addEventListener("change", drawPlanes));

  // ---------- results
  let resultsLoaded = false;
  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }
  async function loadResults() {
    if (resultsLoaded) return;
    const body = $("resultsBody");
    try {
      const ev = await api("/api/results");
      const names = Object.keys(ev.metrics);
      const color = { [names[0]]: "blue", [names[1]]: "" };
      $("evalInfo").textContent = `${ev.n_train.toLocaleString()} training images  |  ${ev.n_test.toLocaleString()} test images  |  ${ev.n_features} features`;
      const grid = el("div", "res-grid");
      const left = el("div");
      left.appendChild(el("h2", "", "Overall performance"));
      for (const [key, title] of [["accuracy", "Accuracy"], ["precision", "Precision"], ["recall", "Recall"], ["f1", "F1-score"]]) {
        const m = el("div", "metric");
        m.appendChild(el("div", "muted small", title));
        for (const n of names) {
          const row = el("div", "mrow");
          const bar = el("div", "bar"), fill = el("div", `fill ${color[n]}`);
          fill.style.width = pct(ev.metrics[n][key]);
          bar.appendChild(fill);
          row.append(el("span", "muted", n), bar, el("strong", "", pct(ev.metrics[n][key], 1)));
          m.appendChild(row);
        }
        left.appendChild(m);
      }
      const right = el("div");
      right.appendChild(el("h2", "", "Confusion matrices (test images)"));
      const cms = el("div", "cms");
      for (const n of names) {
        const wrap = el("div");
        wrap.appendChild(el("div", "small", n));
        const cm = el("div", "cm");
        ev.metrics[n].confusion_matrix.forEach((row, r) => row.forEach((v, c) => cm.appendChild(el("div", r === c ? "ok" : "no", String(v)))));
        wrap.append(cm, el("div", "muted small", "rows: clean, stego | columns: predicted"));
        cms.appendChild(wrap);
      }
      right.appendChild(cms);
      grid.append(left, right);
      const rec = el("div");
      rec.appendChild(el("h2", "", "Stego images caught, by hidden message size (% of image capacity)"));
      const g2 = el("div", "res-grid");
      for (const rate of Object.keys(ev.stego_recall_by_rate[names[0]])) {
        const m = el("div", "metric");
        m.appendChild(el("div", "muted small", `${rate} of capacity`));
        for (const n of names) {
          const v = ev.stego_recall_by_rate[n][rate];
          const row = el("div", "mrow"), bar = el("div", "bar"), fill = el("div", `fill ${color[n]}`);
          fill.style.width = pct(v);
          bar.appendChild(fill);
          row.append(el("span", "muted", n), bar, el("strong", "", pct(v)));
          m.appendChild(row);
        }
        g2.appendChild(m);
      }
      rec.appendChild(g2);
      body.replaceChildren(grid, rec);
      resultsLoaded = true;
    } catch (e) {
      body.replaceChildren(el("div", "notice err", e.message));
    }
  }

  showTab("hide");
  updateCapacity();
})();
