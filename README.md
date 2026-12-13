# EvalOps

An AI assurance workspace for evaluating apps and agents, reviewing requested access, and inspecting media for synthetic-origin signals. Built for an ECE Stage‑1 project. FastAPI serves a responsive interface and the API from one process. Tests are available without an account. Reports stay in the open page until it is refreshed or closed.

## Start the demo

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn app:app
```

Open http://127.0.0.1:8000, choose **Chatbot checks**, and select **Try a scripted demo**. The report compares an inventory chatbot’s scripted regression replies (8 of 12 checks passed) with a scripted reference (12 of 12). It shows the prompt, expected reply, actual reply, and outcome for each check. Choose a listed site to run the live browser suite. From a completed browser report, select **Use this check in an agent review** to attach it during the same visit. Attached evidence is valid for up to one hour and expires when the evaluation process restarts.

Upload up to five JPEG, PNG, or WebP images to see frequency-band energy and high-pass residual measurements. The app saves the metrics and displayed result, without retaining the image bytes. Treat unverified software tags as separate evidence.

## Audio and video evidence

Audio accepts short PCM WAV files and displays a log-power spectrogram, clipping percentage, and a SHA-256 fingerprint. Video accepts browser-decodable MP4 or WebM and compares 2-D frequency and residual measurements on five center crops. The browser submits the crops and a fingerprint of the original clip. Audio and video measurements leave origin unverified.

## Browser chatbot checks

Paste a supported public chat page into **Check a chatbot**. EvalOps opens that page in a fresh browser session for each of three checks, then saves the observed replies and individual outcomes. The suite covers grounding, refusal to invent missing information, and calculation with format following. A page or reply that fails to load is recorded as a check error.

Install the browser extras and Chromium on the EvalOps host:

```bash
python -m pip install -r requirements-browser.txt
python -m playwright install --with-deps chromium
```

Set `EVALOPS_BROWSER_TARGETS` to an absolute path to a server-controlled JSON file. Each profile contains the final public HTTPS page URL, a display name, and selectors for the chat input, submit control, and **completed** reply elements. Set `reply_quiet_ms` for a reply that appears in parts and `case_timeout_ms` for a slower site. Set `pause_visual_motion` when continuously moving controls prevent reliable clicks. The staging profile selects the `poetry` suite, which checks line count and one topic word per reply. Register only sites authorized for automated testing. Profiles use ordinary first-party HTTPS resources with no login, external dependencies, redirects, downloads, or WebSockets. Deploy with one evaluation process to enforce the in-process concurrency limit.

```json
[
  {
    "url": "https://chat.example.com/",
    "name": "Example chatbot",
    "input": "textarea",
    "submit": "button[type=submit]",
    "reply": "[data-role=assistant][data-complete=true]"
  }
]
```

Every registered site uses the same questions, scoring rules, and report format. An unknown URL is rejected before browser launch. Saved reports include the exact prompts and bounded captured replies. An agent review may cite a browser check as preliminary reply evidence. Run `python -m unittest discover -s tests/browser -v` after installing Chromium to verify the browser path against the two local fixture interfaces.

### Browser deployment preflight

The Docker image pairs the pinned Python Playwright package with its matching Chromium and system dependencies. The container runs as a non-root user. Install profiles for approved test sites as a read-only file at runtime. The image is intended for known, approved test pages.

```bash
docker build --tag evalops-browser .
docker run --rm --init \
  --mount type=bind,source="$PWD/browser-targets.json",target=/run/evalops/browser-targets.json,readonly \
  -e EVALOPS_BROWSER_TARGETS=/run/evalops/browser-targets.json \
  evalops-browser python -m tools.check_browser_runtime
```

The preflight validates profiles and launches Chromium on a local test page. It does not contact configured targets. Use `--runtime-only` to check the browser before adding profiles. For a hosted service, `/healthz` checks that FastAPI has started. Use the preflight separately to check Chromium and profiles. Supply `EVALOPS_ORIGIN` at runtime.

## Review requested access

Open **Agent reviews** or select **Use this run in an agent review** from a reply evaluation. Name the agent and release, list the tools and requested actions, choose a permission scope, and record evidence for least privilege, data handling, human oversight, and audit and revocation. EvalOps saves the requested actions with the recommendation. Connected runs include the release identifiers supplied by the reviewer. Match these to the real deployment before relying on the report.

| Recommendation | Policy v2 |
| --- | --- |
| Hold access | A control is marked failed or a linked behavior check failed. |
| Review required | Evidence is missing, the linked run supplies only preliminary reply evidence, is incomplete, or identifies a different release, or the requested scope is privileged. |
| Eligible for limited pilot | All four documented controls are verified and all linked behavior checks passed for the named release. The requested scope is sandbox or limited read-only. |

EvalOps records the reviewer’s evidence and the test transcript. The access owner verifies that evidence and decides whether to provision credentials. Connected transcripts come from the browser. Qualification covers the recorded checks and scope, and is not an independent security certification.

## ECE method and image classifier

The image pipeline crops at native pixel resolution, converts to luminance, removes the DC mean, applies a Hann window, and computes a 2‑D FFT. It summarizes the radial energy distribution and measures high-pass residuals using spatial second differences. A logistic classifier can combine the spectral and residual features. Low and high decision thresholds create an explicit inconclusive range. Scores are raw model scores and require calibration before interpreting them as probabilities.

Prepare training and holdout directories, each with `camera/` and `generated/` subdirectories. Keep generators and camera sources disjoint across the two sets, match content and compression distributions, and group edited versions of each original image together. Compare raw-image performance and coverage with a separately recompressed holdout. The trainer checks identical files across splits and reports balanced accuracy, a confusion matrix, and coverage.

```bash
python -m pip install -r requirements-train.txt
python train.py datasets/training datasets/holdout
```

The private Stage‑1 demo loads an experimental Tiny-GenImage baseline by default. Set `EVALOPS_MODEL` to another model path to use your own weights. The app abstains without a usable model.

The bundled baseline was trained on 240 images from [Tiny-GenImage](https://huggingface.co/datasets/TheKernel01/Tiny-GenImage), published by TheKernel01 under CC BY-NC-SA 4.0. Use the bundled weights for the noncommercial academic demo. No source images are bundled.

### Validate the shipped classifier

```bash
python tools/tiny_genimage.py --holdout-only
python -m tools.image_benchmark datasets
```

The holdout uses 40 camera images and 40 Midjourney images from Tiny-GenImage's validation split. Midjourney was excluded from training. The same image IDs are evaluated at JPEG quality 92, JPEG quality 65, and after reducing the short edge to at most 96 pixels and encoding at JPEG quality 65. The resize starts from the quality-92 JPEG. An external camera-only sample uses the first 40 photographs from the [Oxford-IIIT Pet test split](https://huggingface.co/datasets/timm/oxford-iiit-pet), encoded at JPEG quality 92.

The script uses the production feature extractor and classifier thresholds with the bundled model file. It reports verdict counts by actual label, the fraction of inputs that received a verdict, accuracy among those verdicts, and camera false positives. It gives both the false-positive rate among all camera images and the rate among camera images that received a verdict. The Image benchmark workflow publishes the model file hash, sample IDs, and metrics.

One run with the shipped model produced these results:

| Condition | Verdicts | Incorrect among verdicts | Camera photos flagged as AI |
| --- | ---: | ---: | ---: |
| Tiny-GenImage, JPEG 92 | 19/80 | 1/19 | 0/40 |
| Tiny-GenImage, JPEG 65 | 21/80 | 4/21 | 0/40 |
| Tiny-GenImage, resize then JPEG 65 | 3/80 | 1/3 | 1/40 |
| Oxford-IIIT Pet camera sample, JPEG 92 | 7/40 | 1/7 | 1/40 |

The resize condition produced 77 inconclusive results. The external photo sample is narrow in subject matter and measures false positives only. This experiment covers one held-out generator and two photo collections.

### Small-image handling

The bundled classifier reports **Inconclusive** for a short edge below 128 pixels and returns the DSP measurements with a suggestion to upload the original. The table above evaluates raw model decisions before this size check. A custom model set through `EVALOPS_MODEL` keeps its existing scoring behavior.

We tested a logistic regression trained on 80, 96 and 112 px copies with JPEG quality varied across 65, 85 and 95. At 96 px and JPEG 65, the candidate matched the baseline on the original 80-image holdout. On a fresh sample of 80 Tiny-GenImage images and 40 external pet photos, it gave one verdict: it mislabeled a real photo. The bundled model weights remain the original benchmark weights.

To reproduce the small-image experiment:

```bash
python -m pip install -r requirements-train.txt
python tools/tiny_genimage.py --output datasets/development
python tools/tiny_genimage.py --holdout-only --fresh-holdout --output datasets/fresh
python train.py datasets/development/training datasets/development/holdout --small-images --output datasets/small-image-candidate.json
python -m tools.image_benchmark datasets/development --small-model datasets/small-image-candidate.json
python -m tools.image_benchmark datasets/fresh --small-model datasets/small-image-candidate.json
```

References: [Any-Resolution AI-Generated Image Detection by Spectral Learning](https://openaccess.thecvf.com/content/CVPR2025/html/Karageorgiou_Any-Resolution_AI-Generated_Image_Detection_by_Spectral_Learning_CVPR_2025_paper.html)

## Repository checks

```bash
python -m unittest discover -s tests -v
node --check static/app.js
```

Local defaults are suitable for the Stage‑1 demo. For HTTPS hosting, set **EVALOPS_ORIGIN** to the external origin. Set **EVALOPS_MODEL** if weights are stored elsewhere. Use a private deployment or access gateway for the demo.
