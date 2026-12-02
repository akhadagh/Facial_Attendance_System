"""Where enrolled students' face images live on disk.

    instance/face_data/students/<student id>/<random file name>.png

The folder name is the database id, never a name or index number, and the
instance/ folder is private (chmod 700) and never served by the web app.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from flask import current_app


def student_folder(student_id: int) -> Path:
    return Path(current_app.instance_path) / "face_data" / "students" / str(int(student_id))


def delete_student_images(student_id: int) -> int:
    """Delete every image file for one student. Returns how many files were removed."""
    folder = student_folder(student_id)
    if not folder.is_dir():
        return 0
    count = sum(1 for p in folder.iterdir() if p.is_file())
    shutil.rmtree(folder)
    return count
