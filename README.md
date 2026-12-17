# StegoSense: AI-Powered Steganography & Detection System

A Tkinter desktop app with two independent features:

1. **Stego Workspace**: encrypt a text message (AES-256-GCM, key from PBKDF2-HMAC-SHA256) and hide it in a PNG with LSB steganography; extract and decrypt it again.
2. **AI Image Detection**: classify an image as Clean or Stego with a Decision Tree and a Random Forest and show both predictions with probabilities.

Educational tool. It does not monitor networks or block files.

## Interface
A sidebar app with five pages. Each page shows a numbered workflow (1 image, 2 message or key, 3 action) next to a preview of the loaded image, and a status bar with a progress indicator at the bottom.

| Page | What it does |
|---|---|
| **Hide Message** | message, key, capacity meter, Hide, Save (the saved stego image is loaded automatically) |
| **Extract Message** | key, Extract, recovered text with Copy and Save |
| **Detect Hidden Data** | verdict, stego probability, both models' scores, estimated hidden size, suspicious-area highlight, optional key check |
| **Bit-Plane Viewer** | the 8 bit planes of R, G, B or brightness |
| **Model Results** | accuracy, precision, recall, F1, confusion matrices and detection rate by message size |

Shortcuts: Ctrl+O opens an image, Ctrl+1 to Ctrl+5 switch pages. Every number comes from the real code; nothing is simulated.

## Setup
```
python -m venv venv
venv\Scripts\activate          # Linux/macOS: source venv/bin/activate
pip install -r requirements.txt          # app only
pip install -r requirements-train.txt    # also needed to train models and run tests
python main.py
```
The saved models need the scikit-learn version they were trained with; if you see a version warning, rerun `python -m ai_detection.train_model`.
Tkinter ships with Windows Python (Linux: `sudo apt install python3-tk`).

## Web version
The same hide, extract and detect features run in a browser (`public/` + `api/`), with the same encryption and detection code. Run it locally with `python -m webapp.devserver`; deploy it to Vercel as described in "Deploy" below. Uploads are limited to 2 MB.

## Layout
| Path | Purpose |
|---|---|
| `main.py` | entry point |
| `security/encryption.py` | AES-256-GCM, PBKDF2, payload format |
| `security/steganography.py` | LSB embed/extract, PNG validation |
| `ai_detection/preprocessing.py` | safe image loading (never resizes) |
| `ai_detection/feature_extraction.py` | 175 steganalysis features |
| `ai_detection/build_dataset.py` | builds `dataset/clean` and `dataset/stego` |
| `ai_detection/train_model.py` | trains, evaluates, saves models |
| `ai_detection/detection.py` | loads models and predicts |
| `webapp/`, `api/`, `public/` | web version: service logic, Vercel handlers, front end |
| `ai_detection/forest.py`, `export_models.py` | NumPy predictor for the trained trees, so no scikit-learn is needed at run time |
| `interface/gui.py`, `pages.py`, `state.py`, `theme.py` | Tkinter UI: window and sidebar, pages, shared state and background tasks, styling |
| `ai_detection/analysis.py` | real data behind the dashboard: heatmap, payload estimate, charts |
| `models/` | `decision_tree.npz`, `random_forest.npz` (used by the apps) and the original `.pkl` files |
| `outputs/` | `evaluation.json`, comparison and confusion-matrix plots |
| `tests/` | `python -m pytest -q tests` |

## How the security module works
* Payload: `magic | version | PBKDF2 iterations | salt(16) | nonce(12) | GCM tag(16) | ciphertext`. Salt and nonce are fresh per message; the password is never stored. Header fields are authenticated.
* LSBs of the R, G, B values are used. Embedding positions are a pseudo-random permutation seeded from the password, so the data is spread across the image and cannot be located without the password. A wrong password therefore reports "no hidden data found, or wrong password"; modified data fails GCM verification.
* Only PNG is accepted (limit 50 MB, 30 MP). The original file is never overwritten. Alpha channels are dropped in the stego output.

## AI module
```
python -m ai_detection.build_dataset   # downloads ~900 photos, creates stego pairs (needs internet)
python -m ai_detection.train_model     # trains and writes models/ and outputs/
```
* **Dataset**: real photographs (Lorem Picsum/Unsplash, 384x384) as clean images. Each has one stego twin made with this project's own embedder at 2, 5, 10, 25 or 50 % of capacity. Twins share a group id and stay in the same split (`GroupShuffleSplit`).
* **Features**: channel statistics, LSB-plane statistics, pairs-of-values chi-square, 2x2 LSB block patterns, weighted-stego (WS) payload estimates, and SPAM-style residual co-occurrences.
* **Results** (held-out test set, 458 images): see `outputs/evaluation.json`.

| Model | Accuracy | Precision | Recall | F1 |
|---|---|---|---|---|
| Decision Tree | 0.913 | 0.924 | 0.900 | 0.912 |
| Random Forest | 0.930 | 0.926 | 0.934 | 0.930 |

Stego recall for Random Forest by embedding rate: 2 % 0.68, 5 % 0.98, 10 % 1.00, 25 % 1.00, 50 % 1.00.
On 79 further unseen photos: 94 % of clean images were classified Clean; stego recall was 66 % at 2 %, 92 % at 5 % and 100 % from 10 %.

## Limitations
* The AI scan cannot see short messages (under about 2 % of the image, roughly 1,000 characters in a 384x384 photo); it reports Clean. Enter the key in SCAN to check for a StegoSense payload definitively (the payload is not decrypted or shown).
* Detection works on LSB embedding of this style. Very short messages (about 2 % of capacity or less) are **not** reliably detected (about 14 % found at 1 %); a prediction is never proof.
* Results are specific to this dataset and embedding method.
* LSB hiding is not secure against a determined steganalyst; the encryption is what protects the content.

## Deploy the web version (Vercel)
```
npm i -g vercel
vercel login
vercel link --project stegosense
vercel deploy --prod
```
The project named `stegosense` gets `https://stegosense.vercel.app` if no other account owns that name. Check `/api/health` afterwards; it should return `{"ok": true, "models": true}`. Or connect the GitHub repository in the Vercel project (Settings, then Git) so every push to `main` deploys automatically.
Limits: 2 MB and 3 megapixel uploads, PNG only for hide and extract, 30 s per request, no rate limiting. Images, messages and keys are processed in memory and not stored by this app, but they do travel to the server; use the desktop app for real secrets.
The models in `models/*.npz` and `outputs/evaluation.json` must be present (run `python -m ai_detection.train_model` to create them).

## Working as a team
```
git clone https://github.com/iadeelabbas/StegoSense.git
cd StegoSense
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements-train.txt
python -m pytest -q tests

git checkout -b feature/short-name       # work on a branch, not main
git add -A && git commit -m "describe the change"
git push -u origin feature/short-name    # then open a pull request on GitHub
```
* Keep one change per pull request and add a test for any behaviour you change.
* `dataset/` and `models/*.pkl` are not in Git. Rebuild them with the two commands under "AI module" (needs internet). Training also rewrites `models/*.npz` and `outputs/evaluation.json`, which are in Git because the web app uses them; commit those if you retrain.
* Changing the embedding or payload format breaks images made with older versions.
* Never commit keys, tokens or `.env*` files.
