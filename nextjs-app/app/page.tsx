"use client";

import { useEffect, useRef, useState } from "react";
import Image from "next/image";
import {
  CircleAlert,
  Download,
  Eye,
  EyeOff,
  LockKeyhole,
  ScanSearch,
  ShieldCheck,
  Upload,
} from "lucide-react";

const tabs = [
  { id: "hide", label: "Hide", icon: LockKeyhole },
  { id: "extract", label: "Extract", icon: Eye },
  { id: "detect", label: "Detect", icon: ScanSearch },
] as const;

type Tab = (typeof tabs)[number]["id"];

type ApiErrorResponse = { error?: string };
type HideResponse = { image: string; payload_bytes: number; capacity_bytes: number; psnr: number | null };
type DetectionResponse = {
  status: "model_result" | "unsupported_format" | "no_match" | "authentication_failed" | "verified";
  title: string;
  sentence: string;
  level: string;
  key_checked: boolean;
  key_payload: number | null;
  message: string | null;
  predictions: Record<string, Prediction>;
};
type Prediction = { label: "Clean" | "Stego" };

function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : "Request failed.";
}

function Logo() {
  return (
    <Image className="logo" src="/brand-logo.png" alt="" width={54} height={54} priority unoptimized />
  );
}

function Loading({ status }: { status: string }) {
  return (
    <div className="loading" role="status" aria-live="polite">
      <div className="loaderCard">
        <div className="loaderVisual" aria-hidden="true">
          <span className="loaderOrbit loaderOrbitOuter" />
          <span className="loaderOrbit loaderOrbitInner" />
          <div className="loaderGlyph"><ShieldCheck size={42} /></div>
          <span className="loaderCore" />
        </div>
        <strong>{status}</strong>
        <div className="loaderTrack"><i /></div>
      </div>
    </div>
  );
}

export default function Home() {
  const [tab, setTab] = useState<Tab>("hide");
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [startup, setStartup] = useState(true);
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState("");
  const [message, setMessage] = useState("");
  const [algorithm, setAlgorithm] = useState<"AES" | "DES">("AES");
  const [hideKey, setHideKey] = useState("");
  const [extractKey, setExtractKey] = useState("");
  const [detectKey, setDetectKey] = useState("");
  const [showHide, setShowHide] = useState(false);
  const [showExtract, setShowExtract] = useState(false);
  const [showDetect, setShowDetect] = useState(false);
  const [notice, setNotice] = useState("");
  const [recovered, setRecovered] = useState("");
  const [showRecoveredPopup, setShowRecoveredPopup] = useState(false);
  const [stegoUrl, setStegoUrl] = useState("");
  const [detectResult, setDetectResult] = useState<DetectionResponse | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const timer = window.setTimeout(() => setStartup(false), 1700);
    return () => window.clearTimeout(timer);
  }, []);

  useEffect(() => () => {
    if (preview) URL.revokeObjectURL(preview);
  }, [preview]);

  useEffect(() => () => {
    if (stegoUrl) URL.revokeObjectURL(stegoUrl);
  }, [stegoUrl]);

  function onFile(selected?: File) {
    if (!selected) return;
    if (selected.size > 2 * 1024 * 1024) {
      setNotice("Image exceeds 2 MB.");
      return;
    }
    setFile(selected);
    setNotice("");
    setPreview(URL.createObjectURL(selected));
    setStegoUrl("");
    setRecovered("");
    setShowRecoveredPopup(false);
    setDetectResult(null);
    setStatus(`Loaded ${selected.name}`);
  }

  async function api<T>(path: string, body: Record<string, string>): Promise<T> {
    setBusy(true);
    try {
      const res = await fetch(path, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const data = await res.json() as ApiErrorResponse & T;
      if (!res.ok) throw new Error(data.error || `Server error (${res.status})`);
      return data;
    } catch (error: unknown) {
      if (error instanceof TypeError) throw new Error("Python backend unavailable.");
      throw new Error(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }

  async function fileBase64() {
    if (!file) throw new Error("Select an image first.");
    const bytes = new Uint8Array(await file.arrayBuffer());
    let binary = "";
    for (let i = 0; i < bytes.length; i += 0x8000) {
      binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
    }
    return btoa(binary);
  }

  async function hideMessage() {
    try {
      if (!file) throw new Error("Select a PNG.");
      if (!message) throw new Error("Enter a message.");
      if (!hideKey) throw new Error("Enter a password.");
      setStatus("Encrypting…");
      setNotice("");
      const out = await api<HideResponse>("/api/hide", {
        image: await fileBase64(), message, key: hideKey, algorithm,
      });
      const bytes = Uint8Array.from(atob(out.image), c => c.charCodeAt(0));
      setStegoUrl(URL.createObjectURL(new Blob([bytes], { type: "image/png" })));
      setNotice("Hidden successfully.");
    } catch (error: unknown) {
      setNotice(errorMessage(error));
    } finally {
      setStatus("");
    }
  }

  async function extractMessage() {
    try {
      if (!extractKey) throw new Error("Enter the password.");
      setStatus("Decrypting…");
      setNotice("");
      const out = await api<{ message: string }>("/api/extract", { image: await fileBase64(), key: extractKey });
      setRecovered(out.message);
      setNotice(`Verified · ${out.message.length} chars`);
      setShowRecoveredPopup(out.message.length > 0);
    } catch (error: unknown) {
      setNotice(errorMessage(error));
    } finally {
      setStatus("");
    }
  }

  async function detectImage() {
    try {
      setStatus("Scanning…");
      setNotice("");
      setDetectResult(null);
      setShowRecoveredPopup(false);
      const image = await fileBase64();
      const out = await api<DetectionResponse>("/api/detect", { image, key: detectKey });
      setDetectResult(out);
      setNotice("");
      if (out.status === "verified" && out.message !== null) {
        setRecovered(out.message);
        setShowRecoveredPopup(out.message.length > 0);
      }
    } catch (error: unknown) {
      setNotice(errorMessage(error));
    } finally {
      setStatus("");
    }
  }

  function switchTab(nextTab: Tab) {
    setTab(nextTab);
    setNotice("");
  }

  return (
    <main className="shell">
      {(startup || busy) && <Loading status={busy ? status : "Initializing secure workspace"} />}
      <header>
        <div className="brand"><Logo /><b>Stego<span>Sense</span></b></div>
        <nav role="tablist" aria-label="StegoSense tools">
          {tabs.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              className={tab === id ? "tab active" : "tab"}
              aria-current={tab === id ? "page" : undefined}
              role="tab"
              aria-selected={tab === id}
              onClick={() => switchTab(id)}
            >
              <Icon size={16} />{label}
            </button>
          ))}
        </nav>
      </header>

      <section className="workspace">
        {tab === "hide" && (
          <div className="grid three">
            <article className="card">
              <h2>Cover image</h2>
              <div className="drop" onClick={() => fileRef.current?.click()}>
                {preview ? <Image src={preview} alt="Cover preview" width={360} height={220} unoptimized /> : <><Upload /><b>Select PNG</b></>}
              </div>
              <button className="button primary" onClick={() => fileRef.current?.click()}><Upload size={16} /> Browse</button>
              {file && <div className="mono"><b>{file.name}</b></div>}
            </article>
            <article className="card">
              <h2>Message</h2>
              <textarea value={message} onChange={e => setMessage(e.target.value)} placeholder="Enter message" />
              <label className="fieldLabel" htmlFor="encryption-algorithm">Encryption algorithm</label>
              <select
                id="encryption-algorithm"
                value={algorithm}
                onChange={e => setAlgorithm(e.target.value === "DES" ? "DES" : "AES")}
              >
                <option value="AES">AES</option>
                <option value="DES">DES</option>
              </select>
              <h2>Password</h2>
              <div className="password">
                <input type={showHide ? "text" : "password"} value={hideKey} onChange={e => setHideKey(e.target.value)} placeholder="Enter password" />
                <button aria-label={showHide ? "Hide password" : "Show password"} onClick={() => setShowHide(v => !v)}>{showHide ? <EyeOff size={16} /> : <Eye size={16} />}</button>
              </div>
            </article>
            <article className="card">
              <h2>Result</h2>
              {notice && <div className="notice" role="status">{notice}</div>}
              {stegoUrl && <Image className="stegoPreview" src={stegoUrl} alt="Stego result" width={360} height={220} unoptimized />}
              <div className="actions">
                <button className="button primary" disabled={busy} onClick={hideMessage}>Encrypt &amp; Hide</button>
                {stegoUrl && <a className="button" href={stegoUrl} download="stegosense-stego.png"><Download size={16} /> Download</a>}
              </div>
            </article>
          </div>
        )}

        {tab === "extract" && (
          <div className="grid two">
            <article className="card">
              <h2>Stego image</h2>
              <div className="drop" onClick={() => fileRef.current?.click()}>
                {preview ? <Image src={preview} alt="Stego preview" width={360} height={220} unoptimized /> : <><Upload /><b>Select PNG</b></>}
              </div>
              <button className="button primary" onClick={() => fileRef.current?.click()}><Upload size={16} /> Browse</button>
              <h2>Password</h2>
              <div className="password">
                <input type={showExtract ? "text" : "password"} value={extractKey} onChange={e => setExtractKey(e.target.value)} placeholder="Enter password" />
                <button aria-label={showExtract ? "Hide password" : "Show password"} onClick={() => setShowExtract(v => !v)}>{showExtract ? <EyeOff size={16} /> : <Eye size={16} />}</button>
              </div>
              <button className="button primary" disabled={busy} onClick={extractMessage}>Extract</button>
            </article>
            <article className="card">
              <h2>Message</h2>
              {notice && <div className="notice" role="status">{notice}</div>}
              <textarea value={recovered} readOnly />
            </article>
          </div>
        )}

        {tab === "detect" && (
          <div className="grid detectGrid">
            <article className="card">
              <h2>Image</h2>
              <div className="drop" onClick={() => fileRef.current?.click()}>
                {preview ? <Image src={preview} alt="Detection preview" width={360} height={220} unoptimized /> : <><Upload /><b>Select image</b></>}
              </div>
              <button className="button primary" onClick={() => fileRef.current?.click()}><Upload size={16} /> Browse</button>
              <div className="password">
                <input type={showDetect ? "text" : "password"} value={detectKey} onChange={e => setDetectKey(e.target.value)} placeholder="Optional password for exact verification" />
                <button aria-label={showDetect ? "Hide password" : "Show password"} onClick={() => setShowDetect(v => !v)}>{showDetect ? <EyeOff size={16} /> : <Eye size={16} />}</button>
              </div>
              <p className="fieldHint">Leave blank to run both image models. Add the password to authenticate StegoSense messages in the original PNG.</p>
              {notice && <div className="notice" role="status">{notice}</div>}
              <button className="button primary" disabled={busy} onClick={detectImage}>Analyze</button>
            </article>
            <article className="card verdictCard">
              <h2>Detection</h2>
              {detectResult
                ? <>
                  <div className={`verdict ${detectResult.level}`}>{detectResult.title}</div>
                  <p>{detectResult.sentence}</p>
                </>
                : <p className="fieldHint">Choose an image and analyze it to see both model classifications. A password is optional for exact StegoSense verification.</p>}
            </article>
            <article className="card">
              <h2>{detectResult?.status === "verified" ? "Model cross-check" : "Both image models"}</h2>
              {detectResult?.status === "verified" && (
                <p className="fieldHint">
                  Password verification confirms the hidden message. Model classifications are
                  secondary pattern checks and cannot override this result.
                </p>
              )}
              {detectResult && Object.entries(detectResult.predictions).map(([name, prediction]) => (
                <div className="model" key={name}>
                <div className="modelHeading">
                  <b>{name}</b>
                  <strong className={`modelVerdict ${prediction.label === "Stego" || detectResult.status === "verified" ? "stego" : "clean"}`}>
                    {detectResult.status === "verified" && prediction.label === "Clean"
                      ? "Missed verified payload"
                      : prediction.label === "Stego" ? "Stego-like" : "Not stego"}
                  </strong>
                </div>
                <span className="fieldHint">
                  {detectResult.status === "verified" && prediction.label === "Clean"
                    ? "Classified as clean, but password verification confirms hidden content."
                    : prediction.label === "Stego"
                      ? "Stego-like patterns detected."
                      : "No stego-like patterns detected."}
                </span>
                </div>
              ))}
              {!detectResult && (
                <p className="fieldHint">Decision Tree and Random Forest classifications will appear here after analysis.</p>
              )}
            </article>
          </div>
        )}
      </section>

      {showRecoveredPopup && (
        <div className="messageModalBackdrop">
          <section
            className="messageModal"
            role="alertdialog"
            aria-modal="true"
            aria-labelledby="message-found-title"
            aria-describedby="message-found-content"
          >
            <h2 id="message-found-title"><CircleAlert size={23} /> Warning: Hidden text found</h2>
            <pre id="message-found-content">{recovered}</pre>
            <div className="actions">
              <button className="button primary" onClick={() => setShowRecoveredPopup(false)}>
                Close
              </button>
            </div>
          </section>
        </div>
      )}

      <input ref={fileRef} className="hidden" type="file" accept="image/png,image/jpeg,image/bmp,image/tiff" onChange={e => onFile(e.target.files?.[0])} />
    </main>
  );
}
