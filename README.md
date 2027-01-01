# Optimus Grid Surprise Demo

Simple conceptual demonstrator for using structured grid sampling + predictive coding (surprise detection) to reduce visual data processing for low-latency robot control (e.g. humanoid like Optimus).

## Idea
Inspired by efficient sampling techniques in super-resolution microscopy (structured illumination, selective/grid patterns to extract useful info without full dense capture).

Instead of processing the full video stream every ~50 ms:
1. Maintain a prediction of the expected scene.
2. Sample key points on a grid (or sparse pattern).
3. Compare samples to prediction.
4. Only escalate to heavy analysis on significant mismatches ("surprises").

Most frames are confirmation; surprises trigger deeper processing or reactive control.

This is a simplified simulation, not production code.

## Run
```bash
python demo.py
```

Requires Python 3. No external dependencies for the basic version.
