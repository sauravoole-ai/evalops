# EvalOps

### An AI Agent Evaluation and Reliability Framework

EvalOps is a B.Tech Electronics and Communication Engineering Stage-I project for examining AI responses, agent behavior, and media signals. It combines explicit evaluation criteria, evidence coverage, persistent reports, and signal-processing tools for image, audio, and video analysis.

**Production app:** [evalops-eja8.onrender.com](https://evalops-eja8.onrender.com)

**Stage-I Lab demo:** [evalops-lab.onrender.com](https://evalops-lab.onrender.com)

## Evaluation workspaces

- **Response evaluation** — review answers and conversations against a task, references, and explicit criteria.
- **Agent reliability** — inspect submitted action evidence for task completion, failures, permissions, approvals, unnecessary actions, and recovery.
- **Image forensics** — inspect the grayscale crop, actual two-dimensional FFT spectrum, selectable frequency bands, high-pass residual, and experimental classifier result.
- **Audio and video forensics** — inspect signal spectra, clipping, sampled video frames, and residual measurements.
- **Access review and history** — record review evidence and revisit saved reports in the user account.

EvalOps evaluates submitted material and measurements. Scores depend on the supplied rubric and evidence. Missing evidence remains unknown, and critical risk flags are shown separately from numeric scores.

## Run locally

Requires Python 3.11 or later.

```bash
python -m venv .venv
# Activate the environment, then:
python -m pip install -r requirements.txt
python -m uvicorn app:app --reload
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000), create an account, then choose an evaluation workspace. Set `DATABASE_URL` to use PostgreSQL. Local development uses SQLite.

## Image FFT and residual visualization

The image pipeline validates a still JPEG, PNG, or WebP, applies EXIF orientation, converts a centered crop to grayscale, removes its mean (DC component), applies a Hann window, and computes a two-dimensional FFT. Radial energy bands and high-pass residual features are measured from that same crop.

The image report visualizes the measured grayscale crop, centered FFT power spectrum, and signed residual. Select a radial band to isolate it in the spectrum and view its share of measured energy. The spectrum uses decibels relative to peak power with a −60 dB display floor. Residual display contrast is clipped around zero and omits the one-pixel border.

The logistic classifier combines spectral and residual features. Its outputs are raw model scores, not calibrated probabilities. The model uses conservative thresholds with an inconclusive range and abstains on images below the configured minimum short edge. The plots make signal measurements inspectable. They do not prove image origin.

## Model and experimental evidence

The bundled experimental baseline was trained on 240 images from [Tiny-GenImage](https://huggingface.co/datasets/TheKernel01/Tiny-GenImage), published under CC BY-NC-SA 4.0. No source images are included. Use the bundled weights for the noncommercial academic demo.

Training and holdout directories each contain `camera/` and `generated/` subdirectories. Keep sources and generators disjoint between splits, group edits of the same source image, and evaluate separately recompressed inputs.

```bash
python -m pip install -r requirements-train.txt
python train.py datasets/training datasets/holdout
python -m tools.image_benchmark datasets
```

One validation run on 40 camera photos and 40 Midjourney images from Tiny-GenImage produced 19 decisive outputs at JPEG quality 92, with one error among those outputs and no camera photo flagged as AI. Resizing before compression to JPEG quality 65 produced 77 inconclusive results and one error among three decisive outputs. A separate 40-image Oxford-IIIT Pet camera sample produced seven decisive outputs, with one false positive.

These are limited experiments across one held-out generator and two photo collections. They do not establish general AI-image detection accuracy. The benchmark script reports decision coverage, accuracy among decisive outputs, and camera false positives.

## Data and history

Run history is scoped to the signed-in user. Image uploads are analyzed in memory, and image bytes are not retained. Reports store signal features and classifier results. Evaluation history and account data use SQLite locally or PostgreSQL when `DATABASE_URL` is configured.

## Checks

```bash
python -m unittest discover -s tests -v
node --check static/app.js
```

The test suite covers evaluation behavior, history isolation, image analysis, and benchmark metrics.

## References

- [Any-Resolution AI-Generated Image Detection by Spectral Learning, CVPR 2025](https://openaccess.thecvf.com/content/CVPR2025/html/Karageorgiou_Any-Resolution_AI-Generated_Image_Detection_by_Spectral_Learning_CVPR_2025_paper.html)
- [Tiny-GenImage dataset](https://huggingface.co/datasets/TheKernel01/Tiny-GenImage)
- [Oxford-IIIT Pet dataset](https://huggingface.co/datasets/timm/oxford-iiit-pet)
