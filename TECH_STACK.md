# StegoSense Tech Stack

This document summarizes the technologies and techniques currently used in
StegoSense. Dependency lists are maintained in `requirements.txt`,
`requirements-train.txt`, and `nextjs-app/package.json`.

## Application stack

| Area | Technologies |
|---|---|
| Web frontend | Next.js 16, React 19, TypeScript 5 |
| Web UI | CSS, `lucide-react` icons, and Next.js fonts |
| Python web API | Python standard-library `http.server`; JSON requests and responses |
| Desktop UI | Tkinter (Python standard library) |
| Image handling | Pillow |
| Numerical/image analysis | NumPy |
| Cryptography | PyCryptodome |
| Model training | scikit-learn, pandas, matplotlib, joblib |
| Dataset download | Kaggle CLI (`kaggle`) |
| Tests | pytest |

The Next.js app sends `/api/*` requests to the Python API. The Python service
implements hide, extract, detect, results, and health operations. The
repository also includes a Tkinter desktop interface.

## Hiding and message protection

- **Image format:** PNG is used for lossless storage; re-encoding or resizing
  an image can destroy embedded data.
- **Steganography:** the application uses least-significant-bit (LSB)
  replacement in the red, green, and blue channels. It embeds a payload length
  followed by payload bytes.
- **Embedding positions:** a deterministic pseudo-random permutation is
  derived from the supplied password using SHA-256. This spreads the bits
  through the image and allows extraction with the same password.
- **Default encryption:** AES-256-GCM provides encryption and authentication.
  A random salt and PBKDF2-HMAC-SHA256 derive the key from the password; each
  payload also includes a random nonce and authentication tag.
- **Legacy option:** DES-CBC payloads are supported for compatibility. Their
  integrity is checked with encrypt-then-MAC using HMAC-SHA256. DES is an
  older, less secure cipher; AES is the default and recommended choice.

Encryption protects message contents; LSB hiding alone is not encryption and
does not guarantee that the presence of a payload will go unnoticed.

## Steganalysis and machine learning

The detection pipeline converts an RGB image into 175 numerical features and
uses two classifiers:

- **Decision Tree**
- **Random Forest**

Features include per-channel pixel statistics, LSB bit-plane and neighbor
patterns, pairs-of-values chi-square statistics, 2x2 LSB block frequencies,
weighted-stego (WS) estimates, and SPAM-style pixel-residual co-occurrences.
The WS statistic is also used to produce a block heatmap and an approximate
payload-size estimate.

Training images are prepared as clean images and LSB-embedded stego examples.
Source-image groups are kept together with `GroupShuffleSplit` to reduce
train/test leakage between an image and its stego variants. Training evaluates
classification metrics and calibrates model thresholds using held-out
calibration data.

Model results are **estimates based on the training data and features**; they
cannot prove that an image does or does not contain hidden content. When a
password is provided for a supported original PNG, payload-header matching and
cryptographic authentication provide a separate, exact verification path for
StegoSense payloads.

## Training, evaluation, and model runtime

- `requirements.txt` contains the Python runtime dependencies: PyCryptodome,
  Pillow, and NumPy.
- `requirements-train.txt` includes the runtime dependencies plus model
  training, dataset, and test dependencies.
- Training uses scikit-learn, then exports tree data to NumPy `.npz` files.
  The applications use the lightweight NumPy predictor in `ai_detection/forest.py`
  and do not need scikit-learn installed just to load the exported models.
- Evaluation metrics and generated plots are stored under `outputs/`; trained
  model files are stored under `models/`.

Run the test suite from the repository root with:

```bash
python -m pytest -q tests
```
