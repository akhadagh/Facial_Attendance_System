# Recognition experiments (Stage 2: laptop camera)

This guide answers one question with measurements instead of guesses: **how well do Haar Cascade and LBPH work on this
laptop and this camera?** The answer gives us a first acceptance threshold, real speed figures, and the image size
and lighting settings for the rest of the project.

The wall camera tests (distance from 2 to 10 m) are done later, when the camera is bought (plan section 5.1).

## Before you start

- Stage 1 installation done, and `python scripts/check_camera.py` passes.
- 3 to 5 **volunteers to enrol** (you can be one), with codes `p01`, `p02`, and so on.
- 2 **volunteers who are never enrolled** (impostors), with codes `x01` and `x02`. They show whether strangers are rejected.
- Everyone has agreed to take part. Use codes, not names. Write the code-to-name list on paper, not in the project.
- Images are saved in `instance/face_data/spike/`, which Git never uploads.

Always work from the project folder with the virtual environment active:

```bash
cd ~/Facial_Attendance_System
source .venv/bin/activate
```

## Step 1: first capture session (batch b1)

Use normal room light. Each enrolled volunteer sits about 50 cm from the laptop and follows the prompts.

```bash
python scripts/spike_capture.py --person p01 --batch b1
python scripts/spike_capture.py --person p02 --batch b1
python scripts/spike_capture.py --person p03 --batch b1
```

**What success looks like:** lines like `[ 5/20] kept (face 210px, sharpness 180, light 120)`, then
`Kept 20 image(s) in ...`. Lines starting `rejected:` are normal: they show the quality checks working.

## Step 2: second capture session (batch b2)

Use a **different time or lighting**, ideally another day, or window light instead of room light. This is the test data.
Enrolled volunteers take 10 images each, and the impostors take part here only.

```bash
python scripts/spike_capture.py --person p01 --batch b2 --count 10
python scripts/spike_capture.py --person p02 --batch b2 --count 10
python scripts/spike_capture.py --person p03 --batch b2 --count 10
python scripts/spike_capture.py --person x01 --batch b2 --count 10
python scripts/spike_capture.py --person x02 --batch b2 --count 10
```

## Step 3: measure accuracy and choose a first threshold

```bash
python scripts/spike_evaluate.py --train b1 --test b2
python scripts/spike_evaluate.py --train b1 --test b2 --size 120
python scripts/spike_evaluate.py --train b1 --test b2 --no-clahe
```

Each command prints the distance ranges, a table for thresholds from 5 to 150, and a line starting `First estimate:`.
Paste all three outputs into the project thread.

**How to read it:** a good result has the "correct person" distances clearly lower than the "impostors" distances, and a
threshold with FAR 0.0% and a recall as high as possible. If no threshold avoids false acceptances, the fix is usually
better enrolment images (light, distance), not a cleverer algorithm.

## Step 4: live test and speed

Use the threshold from the `First estimate:` line (here shown as 60):

```bash
python scripts/spike_live.py --train b1 b2 --threshold 60 --seconds 60
```

During the minute: each enrolled volunteer sits in front of the camera at about 0.5 m, then 1 m, then 2 m. Then an
impostor does the same. **Success:** `CONFIRMED p01` appears for enrolled people, and impostors only appear as
`unknown face`. At the end it prints the measured FPS, detection and recognition time, and memory. Paste the output.

If the FPS is low (under 5), try detecting on a smaller copy of each frame:

```bash
python scripts/spike_live.py --train b1 b2 --threshold 60 --seconds 60 --detect-width 480
```

## Results

Filled in from bb's pasted output. Nothing here is estimated.

| Measurement | Value | Date |
| --- | --- | --- |
| Camera resolution and FPS (`check_camera.py`) | 640 x 480 at 30.1 FPS, 60 of 60 frames read (laptop webcam) | 2 Dec 2026 |
| Haar detection time per frame | 43 ms per full 640 x 480 frame; 1 face found, 114 px wide | 2 Dec 2026 |
| LBPH recognition time per face | Not yet measured | |
| Best image size (100 or 120) | Not yet measured | |
| CLAHE on or off | Not yet measured | |
| First threshold estimate (FAR 0%) | Not yet measured | |
| Recall / FRR at that threshold | Not yet measured | |
| Live test: enrolled people confirmed | Not yet measured | |
| Live test: impostors wrongly confirmed | Not yet measured | |
| Peak memory | Not yet measured | |

## Classroom protocol (wall camera)

These rules apply to the real-room capture that follows the laptop spike. Leave every results cell empty until a
script has produced the number from real images (label synthetic results as synthetic).

- Capture Enrolment, Validation and Test images as separate batches, on different days where possible. Record the
  camera, lighting and distance next to each figure.
- Capture Validation and Test images with the wall camera in the real classroom, one student at a time at their own
  seat, with nobody else in view (the capture refuses frames with more than one face). Use front, middle and back rows
  and at least two lighting conditions.
- Include at least 5 people who are not enrolled (10 is better) to measure false acceptance.
- Choose the threshold from Validation images only. Report accuracy, precision, recall, F1, FAR, FRR and milliseconds
  per face from Test images only (`scripts/evaluate_model.py`). Confirm that script reads only `SampleSplit.TEST`.
- Suggested targets, to be agreed with the supervisor: no stranger accepted and no wrong student identified at the
  chosen threshold. If that cannot be reached, report the FRR that results and rely on the lecturer review step.
- Check face size: after detection, faces in the back row should be about 80 to 100 pixels wide or more (rule of
  thumb). If smaller, move the camera, zoom, or use a higher resolution.
- Mock lecture: 30 minutes, 8 to 10 volunteers, scripted events (arrive late, leave early, a stranger sits down,
  someone covers their face briefly), compared with a hand-kept register. Run the paper register in parallel during
  the pilot.

## Cleaning up

The experiment images are only for Stage 2. When Stage 2 is reported, delete them:

```bash
rm -rf instance/face_data/spike
```
