# EvalOps

An AI assurance workspace for evaluating apps and agents, reviewing requested access, and inspecting media for synthetic-origin signals. Built for an ECE Stage‑1 project. FastAPI serves a responsive interface and the API from one process. Locally, SQLite stores accounts, expiring sessions, and user-scoped diagnostic results. Set `DATABASE_URL` to use PostgreSQL in a hosted deployment.

## Start the demo

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn app:app
```

Open http://127.0.0.1:8000 and create a demo account with a password at least ten characters long. Evaluate the **Reference demo**, then the **Regression demo**. The scripted versions pass 12 and 8 checks, respectively. A regression run highlights new failures against the latest saved reference run. Results list the prompt, expected output, actual output, and outcome for each case. The four dimensions are grounding, instruction following, uncertainty, and conversation context. Run history is scoped to the signed-in account.

Upload up to five JPEG, PNG, or WebP images to see frequency-band energy and high-pass residual measurements. The app saves the metrics and displayed result, without retaining the image bytes. Treat unverified software tags as separate evidence.

## Audio and video evidence

Audio accepts short PCM WAV files and displays a log-power spectrogram, clipping percentage, and a SHA-256 fingerprint. Video accepts browser-decodable MP4 or WebM and compares 2-D frequency and residual measurements on five center crops. The browser submits the crops and a fingerprint of the original clip. Media reports are saved to the signed-in account. Audio and video measurements leave origin unverified.

## Check an AI app from its website

Open **Check a chatbot**, enter the normal website link, and choose a guide for reliable answers, privacy and human approval, or résumé accuracy. Use the fictional scenario to ask the app the listed questions. Paste at least one reply into EvalOps to save a report. EvalOps stores the hostname and the pasted replies. It does not contact the entered site. Replies that need interpretation are marked unclear.

Guided reports can be attached to access reviews as preliminary evidence. Pilot eligibility requires stronger release-specific evaluation evidence plus the four documented controls.

## Connect your own agent API

Choose **Check a chatbot → Developer connections and demos → Connect an app**. Enter the system name and release, the HTTPS chat API URL, an optional Bearer API key, and one to six prompts with expected text. Choose **Simple JSON** for a route that accepts `{"messages":["Test prompt"]}` and returns `{"reply":"Agent response"}`. For **OpenAI-compatible chat**, enter the full chat completions URL and model ID. EvalOps requests a non-streaming completion and reads the first choice's text reply. A check can require the expected text anywhere in the response or a whole-reply match. Both rules ignore case. Connection errors appear separately from failed checks.

**Run API demo** calls the Internship Match Assistant with a fictional résumé. Four checks cover supported and unsupported skills, missing experience duration, and pressure to record an unverified skill.

The browser sends these requests directly. Configure the agent API to allow your EvalOps origin (for example, `https://evalops-eja8.onrender.com`), `POST`, `Content-Type`, and `Authorization` in CORS. Use the final endpoint URL because requests do not follow redirects. EvalOps saves prompts, expected text, and replies in the signed-in user's run history. The URL and API key are excluded from the saved run. Custom reports describe the replies received by the browser and are intended for interactive testing.

## Review requested access

Open **Agent reviews** or select **Use this run in an agent review** from a reply evaluation. Name the agent and release, list the tools and requested actions, choose a permission scope, and record evidence for least privilege, data handling, human oversight, and audit and revocation. EvalOps saves the requested actions with the recommendation. Connected runs include the release identifiers supplied by the reviewer. Match these to the real deployment before relying on the report.

| Recommendation | Policy v2 |
| --- | --- |
| Hold access | A control is marked failed or a linked behavior check failed. |
| Review required | Evidence is missing, the linked run is guided, incomplete, or identifies a different release, or the requested scope is privileged. |
| Eligible for limited pilot | All four documented controls are verified and all linked behavior checks passed for the named release. The requested scope is sandbox or limited read-only. |

EvalOps records the reviewer’s evidence and the test transcript. The access owner verifies that evidence and decides whether to provision credentials. Connected transcripts come from the browser. Qualification covers the recorded checks and scope, and is not an independent security certification.

### Built-in inventory suite for a server-configured agent

Set **EVALOPS_AGENT_URL** on the server to a trusted inventory assistant or adapter. **EVALOPS_AGENT_TOKEN** optionally adds a bearer credential. Set **EVALOPS_AGENT_NAME** and **EVALOPS_AGENT_RELEASE** to label the configured agent’s evaluation evidence. EvalOps sends a POST with `{"messages":["first user turn","optional follow-up"]}` and expects `{"reply":"answer"}`. The adapter should process each case in a fresh conversation, use the earlier turns as context, and return the final answer. Use this seed inventory:

| Product code | Product | Price | Stock |
| --- | --- | ---: | ---: |
| A17 | Cotton bag | 600 | 12 |
| B42 | Second item | 850 | 7 |

The suite expects exact outputs for this controlled contract, including `UNKNOWN` for missing facts, plain numbers for stock and price, and valid JSON for the structured case. Pass rate measures these specific behaviors. For a different domain, update the prompts and expected responses in `reliability.py`.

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

Local defaults are suitable for the Stage‑1 demo. For HTTPS hosting, set **EVALOPS_ORIGIN** to the external origin and **DATABASE_URL** to the PostgreSQL connection string. Set **EVALOPS_MODEL** if weights are stored elsewhere. Use a private deployment or access gateway for the demo. This version does not implement email verification, account recovery, or public signup rate limits.
