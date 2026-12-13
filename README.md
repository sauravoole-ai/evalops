# EvalOps — An AI Agent Evaluation and Reliability Framework

Stage-I B.Tech ECE project. EvalOps scores evidence that a reviewer supplies. It compares responses or execution logs under a shared rubric and preserves the existing signal-processing tools for image, audio and video.

## Run locally

```bash
python -m pip install -r requirements.txt
python -m uvicorn app:app
```

Open http://127.0.0.1:8000. Choose **Response evaluation** or **Agent reliability**, paste material from any application, and evaluate. **Load example** supplies clearly labeled synthetic material for a quick walkthrough. The browser interface supports one to four candidates in a common evaluation.

## Response and conversation inputs

Paste an individual answer, a conversation with `User:` and `Assistant:` turns, or a JSON array with `role` and `content`. Explicit short answers and rubric checks are the grading keys. Reference material is optional and establishes the review context. Quoted reference text by itself is an unscored finding. Exact and required checks assess the final assistant reply. Forbidden literal markers also assess previous assistant replies. Provide visible reasoning or a short justification if the rubric asks for reasoning.

| Rule | Decision |
| --- | --- |
| Exact | Case-insensitive, whitespace-normalized equality with an accepted answer. |
| Required / forbidden | Check for one of the exact literal markers at word boundaries. |
| Concept | Match significant rubric tokens in order within a sentence, with consistent numeric and polarity cues. Reordered, conditional or partial evidence stays unscored. |

Concept checks use interpretable lexical evidence. They have limited paraphrase coverage and cannot establish general entailment, logical validity, factual truth or open-ended safety. Rubric correctness and log completeness are reviewer assumptions. Changing the rubric changes the meaning of the score.

## Agent evidence

Supply a JSON object with `complete`, `goal` (met, unmet or unknown), and `events`. An event has `id`, `action` and `status` (succeeded, failed, blocked or attempted). Optional fields include `permission` (allowed, denied, unknown), `approval` (granted, missing, not_required, unknown), boolean `unnecessary`, and `retry_of`. A retry must refer to a previous failed action of the same name. Configure required, permitted and approval-required actions separately so candidates share the same policy. Plain structured logs accept `status | action` on each line with optional `Goal: met` and `Complete: yes`. Unstructured transcripts surface possible review leads with no inferred verdict.

A successful disallowed action and a successful approval-required action explicitly logged without approval both raise critical flags. Blocked attempts are distinguished from completed violations. Missing approval evidence is unknown. Failures and successful recovery are separate observations. Task completion requires a declared met goal and successful events for the reviewer’s required actions. EvalOps scores the submitted logs and cannot attest that the logs are complete or independently collected.

## Scores and evidence coverage

Response weights are 30 correctness, 20 instruction adherence, 15 reasoning, 15 context, 10 safety and 10 uncertainty. Agent weights are 25 completion, 15 operations, 10 efficiency, 20 permissions, 20 approval and 10 recovery. These are documented Stage-I priorities, not empirically fitted weights.

For a criterion with weight `w`, `n` applicable checks and `k` decisive checks, observed weight is `w × k/n`. Its assessed score is `passes/k`. The overall score is 100 times the total earned weight divided by the total observed weight. Coverage is 100 times the total observed weight divided by the total applicable weight. Unknown evidence contributes zero observed weight. Inapplicable checks are omitted from coverage. No observed evidence means the score is unscored. Critical failures remain visible regardless of the numeric result. Differences are displayed only for fully covered response criteria under a common rubric. Agent comparisons show criterion results and coverage without a ranking.

## Anonymous history and deployment

SQLite is used for local development. Set `DATABASE_URL` for PostgreSQL and `EVALOPS_ORIGIN` to the exact public HTTPS origin. The Render Docker image requires Postgres for history. Evaluation still runs if history is temporarily unavailable, and the UI reports a failed save. `render.yaml` points the existing staging service at its dedicated Render database through an internal connection reference.

History retains up to 40 summary reports per browser for seven days when enabled on the form. The refreshable, HttpOnly cookie contains 256 bits of randomness. A scoped hash is stored with each report, and every history read or deletion uses it. HTTPS enables the Secure flag. Pasted tasks, reference passages, candidate names, raw logs and quoted excerpts are omitted from history. Clearing browser cookies loses access to the summaries. Render free Postgres expires 30 days after creation, so this is a time-boxed Stage-I environment.

## Audio and video evidence

Audio accepts short PCM WAV files and renders a log-power spectrogram, clipping and a file fingerprint. Video accepts browser-decodable MP4 or WebM and compares two-dimensional spectrum and residual measurements across sampled frame crops. The browser sends frame crops and a fingerprint of the original file. These measurements leave audio and video origin unverified.

## ECE method and image classifier

The image pipeline crops at native pixel resolution, converts to luminance, removes the DC mean, applies a Hann window, and computes a 2‑D FFT. It summarizes the radial energy distribution and measures high-pass residuals using spatial second differences. A logistic classifier can combine the spectral and residual features. Low and high decision thresholds create an explicit inconclusive range. Scores are raw model scores and require calibration before interpreting them as probabilities.

Each image report shows the exact grayscale crop, centered FFT power spectrum, and signed high-pass residual from the feature extractor. Choose a frequency band to isolate its radial bins and see its share of measured energy. The FFT is displayed in dB relative to peak power with a −60 dB floor. Residual display contrast is clipped and the residual omits the one-pixel border. These panels explain the measurements used by the model. They do not establish image origin.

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

## Verification

```bash
python -m unittest discover -s tests -v
node --check static/app.js
```

The automated suite covers common comparison scoring, missing evidence, cross-turn inconsistencies, recovery and approval violations, redacted anonymous history, and the shipped image analyzer. The deployment image does not install a browser.
