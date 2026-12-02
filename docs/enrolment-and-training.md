# Face capture and model training (Stage 6)

Covers FR5 (face capture), FR6 (training) and plan sections 4.1 and 4.2.

## How capture works

1. Admin opens a student's page and clicks **Capture face images**. The button only works when the student is
   active and their signed consent is recorded.
2. Choose the **purpose**:
   - **Enrolment**: these images train the model. Do this first.
   - **Validation**: a second short capture on **another day or in different light**. It is used only to choose the
     recognition threshold, never for training.
   - **Test**: a third capture, used once at the end for the report's figures.
3. Click **Start capture**. The laptop camera turns on (the camera worker owns it), and the preview shows a white
   guide oval. The box is green when the frame is good and red when it is rejected.
4. The student follows the instructions: straight, slightly left, right, up and down (3 images each, 15 in total).
   Every frame is checked first. Rejected frames are **never saved**, and the reason appears on screen: no face, more
   than one face, face too small, too dark, too bright or blurred. Kept images are at least 0.5 s apart, with a
   short pause when the pose changes.
5. When 15 images are kept, the camera turns off. **Stop** keeps the images taken so far. After 3 minutes it
   stops by itself.

Images are saved as 200x200 grayscale face crops in `instance/face_data/students/<database id>/` with random file
names: no names or index numbers anywhere in the path. Each capture gets a batch name such as `20261202-1`.

## Stored images

**See stored images** on the capture page shows the thumbnails, grouped by batch. Only admins can open it, and every
visit is written to the audit log (`faces.viewed`). Delete any image that shows the wrong person or a bad pose.

## Training (the Model page)

- **Train and activate** uses the **enrolment** images of every active student who has consent and at least
  `MIN_TRAINING_IMAGES` (10) of them. The page lists who is included and who still needs images.
- Each image goes through the same preprocessing used for recognition: resize to 100x100, then CLAHE.
- LBPH starts with OpenCV's defaults (radius 1, 8 neighbours, 8x8 grid). Labels inside the model are database ids,
  never names.
- Each training run saves a **new version** (`instance/models/lbph_v<N>_<random>.yml` plus a `.json` with labels and
  settings) and makes it the only active one. You can switch back to an older version.
- **Threshold:** chosen per model version on the **Choose threshold** page (`/admin/model/threshold`). See below.

## Choosing the threshold

LBPH gives each face a *distance* to the nearest enrolled student (smaller = more alike). A face is accepted only
when the distance is at or below the threshold. The page shows every **Validation** image to the active model:

- images of students **in** the model are *genuine* trials (they should be accepted as that student);
- images of consenting people **not in** the model are *impostor* trials (they should be rejected).

It then counts, for thresholds 5, 10, 15 …, the recall, FRR, misidentification rate, FAR, precision and F1
(formulas in `app/vision/metrics.py`). The suggestion is the threshold with the best recall that accepts **no**
stranger and confuses **no** students, moved halfway towards the first unsafe distance to leave a margin. No
suggestion is made until there are genuine images and impostor images from at least 2 people.

Saving writes the value on the active model and the audit log (`model.threshold_set`). A newly trained version
starts with no threshold, because distances change when the model changes. A `RECOGNITION_THRESHOLD` in `.env`
overrides the saved value (for experiments only). Enrolment images are never used here, and the numbers on this
page are validation numbers: report final accuracy from the separate Test images.

## Consent withdrawal and old models

A trained model file holds texture histograms of every student it learned, so it also counts as their biometric
data. When a student withdraws consent:

1. their images and sample records are deleted (Stage 5);
2. the dashboard says **retrain the model**, based on the active model's own label list;
3. the next training run also **deletes the files of older model versions** that still contain any student without
   consent. Those versions stay listed as "File deleted" and cannot be activated.

## Camera rules

- Only one thing uses the camera at a time. Starting a second capture while one runs gives a clear message.
- The camera is released as soon as the capture ends, so it is never on when nothing needs it.
- If the camera cannot be opened, or stops sending pictures, the capture stops and shows why.

## Settings (`.env`)

| Setting | Default | Meaning |
| --- | --- | --- |
| `ENROLMENT_IMAGES` | 15 | images kept per capture (5 to 30) |
| `MIN_TRAINING_IMAGES` | 10 | enrolment images a student needs to be included in a model |
| `RECOGNITION_THRESHOLD` | empty | overrides the threshold saved on the model. Leave empty normally. |

## Files

| File | Job |
| --- | --- |
| `app/vision/enrolment.py` | Decides frame by frame what to keep (poses, checks, spacing). No Flask or camera code. |
| `app/workers/camera_worker.py` | The only code that reads the camera: background thread, preview picture, releases the camera. |
| `app/services/enrolment.py` | Starting and stopping capture, saving images, listing and deleting them. |
| `app/services/training.py` | Who is included, training, versions, activation, purging old model files. |
| `app/blueprints/enrolment.py` | The capture, stored images and Model pages. |
| `app/static/js/capture.js` | Updates the capture page twice a second. |
| `tests/test_enrolment.py` | 22 tests with synthetic images and a fake camera. |

Tests now run in a temporary instance folder, so they can never touch real face images or models.

## What to check on the laptop (real faces, real camera)

The automated tests use patterns, not faces, and a fake camera. Only your laptop can confirm the real thing:

```bash
cd ~/Desktop/Facial_Attendance_System
git fetch && git checkout stage-6-enrolment
source .venv/bin/activate
pip install -r requirements.txt
python -m pytest        # expect 202 passed
python run.py
```

1. Register yourself and one volunteer as students, and record consent (version 1.0) for both.
2. On each student's page, click **Capture face images**, then **Start capture**. Follow the instructions.
   Check that the box turns red with a reason when you cover your face, or when a second person leans in.
3. Open **See stored images** and check that all 15 images are of the right person.
4. Open **Model**, then **Train and activate**. It should report 2 students and 30 images.
5. Note anything that felt slow or confusing. Also note how many frames were rejected as "blurred". If
   good frames are rejected, the sharpness setting needs calibrating on your camera.
