# Installation guide (Ubuntu 26.04)

These steps set up the project on the development laptop. Run them in a terminal, one block at a time.
Each step says what you should see when it works.

## 1. Install system packages

```bash
sudo apt update
sudo apt install -y git mysql-server python3-venv python3-dev
```

**Works when:** `mysql --version` prints a version (Ubuntu 26.04 ships MySQL 8.4) and
`systemctl is-active mysql` prints `active`. If it prints `inactive`, run `sudo systemctl enable --now mysql`.

## 2. Get the code

```bash
cd ~
git clone https://github.com/akhadagh/Facial_Attendance_System.git
cd Facial_Attendance_System
git config user.email "you@example.com"   # your own email, used only for your commits
```

## 3. Create the virtual environment and install the libraries

A virtual environment keeps this project's libraries separate from the rest of the laptop.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

**Works when:** the last line says `Successfully installed ...` and your prompt starts with `(.venv)`.
Run `source .venv/bin/activate` again every time you open a new terminal for this project.

## 4. Create the database and its accounts

```bash
cp scripts/setup_mysql.sql /tmp/setup_mysql.sql
nano /tmp/setup_mysql.sql      # replace ALL THREE CHANGE_ME_... passwords with strong ones, then Ctrl+O, Enter, Ctrl+X
sudo mysql < /tmp/setup_mysql.sql
rm /tmp/setup_mysql.sql        # do not leave passwords lying around
```

Make each password with `python3 -c "import secrets; print(secrets.token_urlsafe(16))"`. Never leave the
`CHANGE_ME` text in place: this file is public on GitHub.

**Works when:** the command prints nothing (no error). The tables themselves are created later, in step 11.

## 5. Create your private settings file

```bash
cp .env.example .env
chmod 600 .env
python3 -c "import secrets; print(secrets.token_hex(32))"   # copy the long line it prints
nano .env
```

In `.env`, paste the long line as `SECRET_KEY=...` and set `DB_PASSWORD=` to the **ktu_app** password from step 4.
`.env` is listed in `.gitignore`, so Git never uploads it.

## 6. Turn on the safety check for commits

```bash
cp scripts/git-hooks/pre-commit .git/hooks/pre-commit
chmod +x .git/hooks/pre-commit
```

This stops Git from committing `.env` or any image file by mistake.

## 7. Check the environment

```bash
python scripts/check_environment.py
```

**Works when:** every line starts with `[PASS]` and the last line says `All checks passed.`

## 8. Check the camera

Sit in front of the laptop webcam, then:

```bash
python scripts/check_camera.py
```

**Works when:** it prints the resolution, the measured FPS, the Haar detection time, `1 face(s) found`, and
`PASS: camera works`. Please paste this output into the project thread: these are the first real performance numbers.

If it says `Could not open camera 0`:

```bash
sudo usermod -aG video $USER
```

then log out and back in, and try again. If you have two video devices, also try `python scripts/check_camera.py --source 1`.

## 9. Run the tests

```bash
python -m pytest
```

**Works when:** the last line says `... passed` with no failures (112 tests at Stage 3 when `TEST_DATABASE_URL` is set).

## 10. Start the app

```bash
python run.py
```

Open <http://127.0.0.1:5000> in the browser. You should see the Stage 1 page. Then open
<http://127.0.0.1:5000/health>: it should show `{"app": "ok", "database": "ok"}`. Press `Ctrl+C` in the terminal to stop.

## 11. Create the tables and your admin account

Follow "Setting up the tables" in [database.md](database.md). It creates the tables with the migrations, gives the
app account its exact rights, and creates your admin login.

## Troubleshooting

| Problem | Likely cause | Fix |
| --- | --- | --- |
| `SECRET_KEY is missing or still a placeholder` | `.env` not edited | Step 5 |
| `/health` shows `"database": "unreachable"` | Wrong `DB_PASSWORD`, or MySQL stopped | Check `.env`; `sudo systemctl start mysql`; see `instance/logs/app.log` |
| `ERROR 1396 ... ALTER USER failed` | The account does not exist yet | Run the setup file first (step 4) |
| `command denied to user 'ktu_app'` | Table rights not granted yet | `sudo mysql < scripts/grant_app_privileges.sql` |
| `ModuleNotFoundError` | Virtual environment not active | `source .venv/bin/activate` |
| `cv2.face` missing | Another OpenCV package installed too | `pip uninstall -y opencv-python opencv-contrib-python && pip install -r requirements.txt` |
| Camera check `FAIL` | Camera in use or no permission | Close other camera apps; step 8 tip |
