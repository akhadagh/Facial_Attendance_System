"""Check that this laptop is ready to run the project.

Run from the project folder, inside the virtual environment:
    python scripts/check_environment.py

It only reads information; it changes nothing.
"""

import importlib
from importlib import metadata
import os
import platform
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# import name -> installed package name
PACKAGES = {
    "flask": "Flask", "flask_login": "Flask-Login", "flask_wtf": "Flask-WTF",
    "flask_sqlalchemy": "Flask-SQLAlchemy", "flask_migrate": "Flask-Migrate",
    "sqlalchemy": "SQLAlchemy", "pymysql": "PyMySQL", "cryptography": "cryptography",
    "dotenv": "python-dotenv", "waitress": "waitress", "numpy": "numpy",
    "requests": "requests", "cv2": "opencv-contrib-python-headless",
}

results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str) -> None:
    results.append((name, ok, detail))


check("Python 3.11 or newer", sys.version_info >= (3, 11), platform.python_version())
check("Running inside a virtual environment", sys.prefix != sys.base_prefix, sys.prefix)

for module_name, dist_name in PACKAGES.items():
    try:
        importlib.import_module(module_name)
        check(f"Package {dist_name}", True, metadata.version(dist_name))
    except ImportError as exc:
        check(f"Package {dist_name}", False, f"{exc}; run: pip install -r requirements.txt")
    except metadata.PackageNotFoundError:
        check(f"Package {dist_name}", False, "a different package provides this; see requirements.txt")

try:
    import cv2

    check("OpenCV has LBPH (cv2.face)", hasattr(cv2, "face"),
          "contrib build OK" if hasattr(cv2, "face") else "install opencv-contrib-python-headless")
    cascade = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
    check("Haar frontal-face cascade file", cascade.exists(), str(cascade))
except ImportError:
    pass

check(".env file exists", (ROOT / ".env").exists(), "copy .env.example to .env")
check("mysql command available", shutil.which("mysql") is not None, "sudo apt install mysql-server")

try:
    from dotenv import load_dotenv
    from sqlalchemy import create_engine, text

    from app.config import mysql_url

    load_dotenv(ROOT / ".env")
    engine = create_engine(mysql_url(), pool_pre_ping=True)
    with engine.connect() as conn:
        version = conn.execute(text("SELECT VERSION()")).scalar()
    check("Connect to MySQL as the app user", True, f"MySQL {version}, database {os.environ.get('DB_NAME')}")
except Exception as exc:  # noqa: BLE001
    # Show the error type only: messages can contain the connection address.
    check("Connect to MySQL as the app user", False, f"{type(exc).__name__}: see docs/installation.md step 4")

width = max(len(name) for name, _, _ in results)
for name, ok, detail in results:
    print(f"[{'PASS' if ok else 'FAIL'}] {name.ljust(width)}  {detail}")

failed = [name for name, ok, _ in results if not ok]
print()
print("All checks passed." if not failed else f"{len(failed)} check(s) failed: fix them, then run this again.")
sys.exit(1 if failed else 0)
