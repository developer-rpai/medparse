# ECG

Two paths share one feature function.

## Waveform files

`load_waveform` reads CSV and WFDB. CSV looks for a `# fs=` comment and a column named `signal_mv`, `signal`, or `ecg`. A `time_s` column can set the rate when `fs` is absent. WFDB needs the `ecg` extra (`wfdb`). Pass `--fs` when the file does not say.

This path is the one to use when you have a real recording you are allowed to process. medparse does not ship PhysioNet files.

## Printout images

`digitize_image` is experimental and always sets `experimental=True`.

Assumptions, which are the usual paper defaults and are wrong for some devices:

- 25 mm/s
- 10 mm/mV
- the isoelectric line is near the median of the trace
- one trace column is one sample

The page is cropped to the red grid. Channels are converted to a wider integer before the redness test, because an 8-bit addition overflows and paints the page red. Dark pixels (gray under 90) form the trace. Each column contributes the center of its longest dark run, then a short median filter. Columns outside that inked span are dropped, so the padded margin is not read as an extra beat. If the grid spacing cannot be measured, the code falls back to 10 px/mm and says so in `notes`.

A grayscale photocopy has no red grid. Spacing is estimated from the darker vertical lines, and `px_per_mm` is that estimate rather than the 10 px/mm default when the grid is visible. The trace is still experimental. Perspective photos, overlapping leads, and handwriting are not supported. Do not treat the trace as a measurement, and do not read a rhythm from it.

## Features

`compute_features` returns heart rate, mean RR (ms), SDNN, RMSSD, and QRS peak indexes.

- `builtin` is a small Pan–Tompkins-style detector written with NumPy. It is the CLI default so the command works without NeuroKit2.
- `neurokit2` uses that library's QRS detector.
- `auto` prefers NeuroKit2 and falls back to builtin.

The feature row from `features_to_row` is what you append to a training table. It includes the method name and the experimental flag. It is not an interpretation.

The synthetic cohort draws Jonah Ellis as a regular strip near 72 bpm and Helen Cho with extra RR jitter. The jitter is in the generator. The feature code does not decide that the rhythm is atrial fibrillation.

## Notebook

`notebooks/baseline_model.ipynb` fits a logistic regression on `simulate_feature_cohort`. The label is a noisy function of age and a few labs. The AUC describes that toy task.
