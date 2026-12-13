# EvalOps

### An AI Agent Evaluation and Reliability Framework

EvalOps is a B.Tech Electronics and Communication Engineering Stage-I project for reviewing AI responses, action logs, and media evidence. It evaluates material supplied by a reviewer, applies explicit criteria, and shows evidence coverage alongside scores. For image analysis, its DSP measurements and experimental classifier are paired with interactive visualizations of the actual signal data.

**Production app:** [evalops-eja8.onrender.com](https://evalops-eja8.onrender.com)

**Stage-I Lab:** [evalops-lab.onrender.com](https://evalops-lab.onrender.com)

**Project:** [github.com/sauravoole-ai/evalops](https://github.com/sauravoole-ai/evalops)

## What you can evaluate

- **AI responses and conversations** — assess correctness against explicit answer checks, instruction adherence, reasoning evidence, context, safety, and uncertainty handling.
- **Action-taking agents** — review structured execution logs for completion, failures, unnecessary actions, permission violations, approval requirements, and recovery.
- **Images** — inspect measured spatial-frequency features, the experimental image-classifier result, and the signal visualizations.
- **Audio and video** — review spectral, clipping, frame-frequency, and residual measurements from supported uploads.
- **Comparisons** — evaluate up to four response candidates against the same task, reference material, and rubric.

The interface includes labeled synthetic examples for demonstrating each workflow. Those examples are illustrative inputs, not benchmark results.

## Run locally

Requires Python 3.11 or later.

```bash
python -m venv .venv
# Activate the environment, then:
python -m pip install -r requirements.txt
python -m uvicorn app:app --reload
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). Select a response or agent evaluation, provide the material and criteria, then run the review. SQLite supports local history. Set `DATABASE_URL` for PostgreSQL. Set `EVALOPS_ORIGIN` to the app's exact HTTPS origin when configuring a hosted deployment.

## Response evaluation

Submit a single answer, a conversation using `User:` and `Assistant:` turns, or a JSON array of `role` and `content` objects. Add reference material to define the review context. Rubric checks are explicit and user-supplied. EvalOps does not independently retrieve facts about a submitted answer.

| Check | How it is assessed |
| --- | --- |
| Exact answer | Case-insensitive equality after whitespace normalization. |
| Required or forbidden text | Literal marker checks at word boundaries. |
| Concept | Significant rubric terms must appear in order within a sentence, with consistent numeric and polarity cues. |

Concept checks provide interpretable lexical evidence. They have limited paraphrase coverage and do not establish entailment, logical validity, factual truth, or general safety. Short-answer expectations and rubric quality remain reviewer assumptions. A changed rubric changes the score's meaning.

Default criterion weights are correctness 30%, instruction adherence 20%, reasoning 15%, context 15%, safety 10%, and uncertainty 10%. The scores are rubric-based review signals, not calibrated probabilities.

## Agent reliability review

Structured agent input is a JSON object with `complete`, `goal` (`met`, `unmet`, or `unknown`), and an `events` array. Each event includes `id`, `action`, and `status` (`succeeded`, `failed`, `blocked`, or `attempted`). Optional fields include `permission`, `approval`, `unnecessary`, and `retry_of`. A retry must refer to a prior failed event with the same action.

Plain logs may use `status | action` per line, plus optional `Goal: met` and `Complete: yes`. Unstructured transcripts can surface review leads but do not receive inferred verdicts. Configure required, permitted, and approval-required actions as shared policy when comparing candidates.

A logged successful prohibited action, or a successful approval-required action without logged approval, raises a critical flag. Blocked attempts remain distinct from completed violations. Missing approval evidence is unknown. Completion requires a declared met goal and successful events for the reviewer's required actions. Scores describe submitted logs and cannot establish that those logs are complete or independently collected.

Default agent weights are completion 25%, operations 15%, efficiency 10%, permissions 20%, approval 20%, and recovery 10%.

## Scores, coverage, and comparisons

For criterion weight (w), (n) applicable checks, and (k) decisive checks:

- Observed weight is (w \times k/n).
- Assessed criterion score is the fraction of decisive checks that pass.
- Overall score is the sum of each criterion score multiplied by its observed weight, divided by total observed weight, then multiplied by 100.
- Evidence coverage is total observed weight divided by total applicable weight, multiplied by 100.

Unknown evidence contributes no observed weight, so it is neither a pass nor a failure. Inapplicable checks do not reduce coverage. If there is no observed evidence, the score is unscored. Critical failures remain visible regardless of the numeric score. Response differences are shown only for fully covered criteria under a common rubric. Agent comparisons display criterion results and coverage without ranking candidates.

These weights document Stage-I priorities. They are not empirically fitted.

## Image forensics: DSP and interactive FFT

The image pipeline validates a still JPEG, PNG, or WebP, applies EXIF orientation, converts a centered crop to grayscale, removes the mean (DC component), and applies a Hann window before the two-dimensional FFT. It calculates radial frequency-band energy, spectral slope and peak, and horizontal, vertical, and combined high-pass residual features.

Each image result visualizes:

1. **Grayscale crop** used for measurement.
2. **FFT power spectrum** centered at zero frequency. Pixel brightness is shown in decibels relative to peak power, with a −60 dB display floor.
3. **High-pass residual** computed from spatial second differences. Gray represents zero residual; display contrast is clipped, and the one-pixel border is omitted.
4. **Selectable radial bands** from 0.025 to 0.5 cycles per pixel. The view isolates the selected band in the spectrum and shows its share of measured energy.

The panels are derived from the same crop and FFT used by the feature extractor. They help explain the signal measurements and do not prove whether an image is AI-generated.

The logistic classifier combines the spectral and residual features. Its scores are raw model outputs, not calibrated probabilities. The model uses low and high thresholds with an inconclusive region. The bundled baseline also abstains for images whose shorter side is under 128 pixels.

### Model and dataset

The bundled experimental baseline was trained on 240 images from [Tiny-GenImage](https://huggingface.co/datasets/TheKernel01/Tiny-GenImage), published under CC BY-NC-SA 4.0. No source images are included. Use the bundled weights for the noncommercial academic demo.

The trainer accepts separate training and holdout directories, each containing `camera/` and `generated/`. Keep sources and generators disjoint between splits, group edits of the same image, and compare performance after recompression. It checks for identical files across splits and reports balanced accuracy, a confusion matrix, and coverage.

```bash
python -m pip install -r requirements-train.txt
python train.py datasets/training datasets/holdout
```

### Reported validation

The shipped model was evaluated on 40 camera photos and 40 Midjourney images from Tiny-GenImage's validation split. Midjourney was excluded from training. An additional camera-only sample used 40 Oxford-IIIT Pet test images. Results below are one experimental run using the deployed feature extractor and decision thresholds.

| Input condition | Decisive results | Incorrect among decisive results | Camera photos flagged as AI |
| --- | ---: | ---: | ---: |
| Tiny-GenImage, JPEG quality 92 | 19/80 | 1/19 | 0/40 |
| Tiny-GenImage, JPEG quality 65 | 21/80 | 4/21 | 0/40 |
| Resize to 96 px then JPEG quality 65 | 3/80 | 1/3 | 1/40 |
| Oxford-IIIT Pet camera sample, JPEG quality 92 | 7/40 | 1/7 | 1/40 |

The resized condition produced 77 inconclusive results. The external sample covers a narrow subject range and measures camera false positives only. This experiment covers one held-out generator and two photo collections, so it does not establish general detection accuracy.

To reproduce the shipped-model checks:

```bash
python tools/tiny_genimage.py --holdout-only
python -m tools.image_benchmark datasets
```

The benchmark reports verdict counts by label, decision coverage, accuracy among decisive outputs, and camera false positives. Its workflow publishes the model hash, sample IDs, and metrics.

A separate small-image experiment trained a logistic regression on 80, 96, and 112 px copies with JPEG qualities 65, 85, and 95. On a fresh sample of 80 Tiny-GenImage images and 40 external pet photos, the 96 px / JPEG 65 candidate returned one verdict, which mislabeled a real photo. The bundled production weights remain the original baseline.

## Audio and video

Audio accepts short PCM WAV files and reports a log-power spectrogram, clipping measurements, and a file fingerprint. Video accepts browser-decodable MP4 or WebM and measures frequency-spectrum and residual features across sampled frame crops. These analyses describe file and signal properties. They do not verify media origin.

## Anonymous evaluation history

When history is enabled, EvalOps stores up to 40 summary reports per browser for seven days. The HttpOnly browser cookie contains 256 bits of randomness. The database stores a scoped hash with each report and uses it for history reads and deletion. Sensitive submitted tasks, references, candidate names, raw logs, and quoted excerpts are omitted from saved summaries. Clearing browser cookies removes access to those summaries.

SQLite supports local development. Hosted Render history uses PostgreSQL. The Stage-I Render database is time-limited and expires 30 days after creation. Evaluation remains available if history storage is temporarily unavailable, with a save error shown in the interface.

## Verification

```bash
python -m unittest discover -s tests -v
node --check static/app.js
```

The test suite covers scoring, missing evidence, inconsistent conversations, recovery and approval violations, anonymous history, and image analysis. The deployment image does not install a browser.

## References

- [Any-Resolution AI-Generated Image Detection by Spectral Learning, CVPR 2025](https://openaccess.thecvf.com/content/CVPR2025/html/Karageorgiou_Any-Resolution_AI-Generated_Image_Detection_by_Spectral_Learning_CVPR_2025_paper.html)
- [Tiny-GenImage dataset](https://huggingface.co/datasets/TheKernel01/Tiny-GenImage)
- [Oxford-IIIT Pet dataset](https://huggingface.co/datasets/timm/oxford-iiit-pet)
