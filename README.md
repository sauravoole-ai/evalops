# EvalOps

### An AI Agent Evaluation and Reliability Framework

EvalOps is a B.Tech Electronics and Communication Engineering Stage-I project for evidence-based review of AI responses, agent execution logs, and media signals. It combines explicit scoring rules with image, audio, and video analysis, including a trained experimental image classifier and interpretable DSP measurements.

**Live Stage-I demo:** [evalops-lab.onrender.com](https://evalops-lab.onrender.com)  
**Current Stage-I source:** [codex/browser-only-checks branch](https://github.com/sauravoole-ai/evalops/tree/codex/browser-only-checks)

The default `main` branch contains an earlier application prototype. The current Stage-I demo, source code, setup instructions, scoring method, dataset details, and experimental limitations are documented in the linked branch README.

## What the Stage-I demo evaluates

- **Responses and conversations** against explicit answer checks, supplied references, and a shared rubric.
- **Agent execution logs** for completion, failures, unnecessary actions, permissions, human approval, and recovery.
- **Images** through a grayscale crop, two-dimensional FFT, selectable frequency bands, high-pass residuals, and an experimental classifier.
- **Audio and video** through spectral, clipping, sampled-frame, and residual measurements.
- **Multiple candidates** against the same task and rubric, with evidence coverage shown beside scores.

EvalOps evaluates submitted evidence. It does not independently browse or verify the AI application that produced it.

## Image forensics at a glance

The image pipeline removes the DC mean, applies a Hann window, and computes a two-dimensional FFT on the measured grayscale crop. Radial-band energy and high-pass residual features feed the experimental logistic classifier. The report visualizes that same signal data so reviewers can inspect the measurements behind the feature vector.

Classifier outputs are uncalibrated model scores. Low-resolution or ambiguous evidence can be inconclusive, and experimental results do not establish reliable AI-origin detection.

## Open the current implementation

The Stage-I branch README includes local run instructions, the scoring and coverage equations, the agent log format, DSP details, benchmark results, dataset attribution, limitations, and regression-test commands.

- [Read the Stage-I README](https://github.com/sauravoole-ai/evalops/blob/codex/browser-only-checks/README.md)
- [Browse the Stage-I source](https://github.com/sauravoole-ai/evalops/tree/codex/browser-only-checks)
- [Open the live demo](https://evalops-lab.onrender.com)

## Academic references

- [Any-Resolution AI-Generated Image Detection by Spectral Learning, CVPR 2025](https://openaccess.thecvf.com/content/CVPR2025/html/Karageorgiou_Any-Resolution_AI-Generated_Image_Detection_by_Spectral_Learning_CVPR_2025_paper.html)
- [Tiny-GenImage dataset](https://huggingface.co/datasets/TheKernel01/Tiny-GenImage)
- [Oxford-IIIT Pet dataset](https://huggingface.co/datasets/timm/oxford-iiit-pet)
