#!/usr/bin/env bash
# One-command setup/update for the development laptop (Stages 1 to 3).
# Safe to run again: every step checks what is already done.
#
#     cd ~/Desktop/Facial_Attendance_System
#     bash scripts/setup_laptop.sh
#
# It will ask for: your Ubuntu password (for sudo mysql), the ktu_admin MySQL password,
# and, the first time only, the details for your admin login.
set -euo pipefail

cd "$(dirname "$0")/.."
step() { printf '\n\033[1m== %s ==\033[0m\n' "$1"; }

step "0/8 Checking for unsaved work"
if ! git diff --quiet || ! git diff --cached --quiet; then
  echo "FAIL: you have uncommitted changes. Commit or stash them first (git status)."
  exit 1
fi

step "1/8 Getting the latest code (main branch)"
git checkout main
git pull --ff-only origin main

step "2/8 Virtual environment and libraries"
[ -d .venv ] || python3 -m venv .venv
# shellcheck disable=SC1091
source .venv/bin/activate
pip install -q --upgrade pip
pip install -q -r requirements.txt
echo "Libraries installed."
cp scripts/git-hooks/pre-commit .git/hooks/pre-commit && chmod +x .git/hooks/pre-commit

step "3/8 Settings file"
if [ ! -f .env ]; then
  echo "FAIL: .env is missing. Create it first (docs/installation.md step 5)."
  exit 1
fi
if grep -qE '^(SECRET_KEY|DB_PASSWORD)=change-me' .env; then
  echo "FAIL: SECRET_KEY or DB_PASSWORD in .env is still 'change-me'. Fix it first (installation.md step 5)."
  exit 1
fi
echo ".env looks complete."

step "4/8 Test database account (ktu_test)"
if grep -q '^TEST_DATABASE_URL=' .env; then
  echo "Already set up."
else
  TEST_PW="$(python -c 'import secrets; print(secrets.token_urlsafe(16))')"
  echo "Creating the ktu_test MySQL account (sudo may ask for your Ubuntu password)..."
  sudo mysql -e "CREATE DATABASE IF NOT EXISTS ktu_attendance_test CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
    CREATE USER IF NOT EXISTS 'ktu_test'@'localhost' IDENTIFIED BY '${TEST_PW}';
    ALTER USER 'ktu_test'@'localhost' IDENTIFIED BY '${TEST_PW}';
    GRANT ALL PRIVILEGES ON ktu_attendance_test.* TO 'ktu_test'@'localhost';
    FLUSH PRIVILEGES;"
  printf '\n# Automated tests use the separate MySQL test database (added by setup_laptop.sh)\nTEST_DATABASE_URL=mysql+pymysql://ktu_test:%s@127.0.0.1:3306/ktu_attendance_test\n' "$TEST_PW" >> .env
  unset TEST_PW
  echo "Created, and TEST_DATABASE_URL added to .env."
fi

step "5/8 Automated tests on MySQL"
python -m pytest -q

step "6/8 Creating or updating the real tables (asks for the ktu_admin password)"
python scripts/db_upgrade.py

step "7/8 Giving the app account its exact rights"
sudo mysql < scripts/grant_app_privileges.sql
echo "Done."

step "8/8 Admin login"
ADMINS="$(python - <<'PY'
from app import create_app
from app.extensions import db
from app.models import Role, User
with create_app().app_context():
    print(db.session.query(User).filter_by(role=Role.ADMIN).count())
PY
)"
ADMINS="$(echo "$ADMINS" | tail -n 1)"
if [ "$ADMINS" -gt 0 ]; then
  echo "An admin account already exists."
else
  python scripts/create_admin.py
fi

step "Final check"
python scripts/check_environment.py
echo
echo "Setup complete. Start the app with:  source .venv/bin/activate && python run.py"
