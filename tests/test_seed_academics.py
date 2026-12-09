"""The academic seed is idempotent and never imports unconfirmed data."""

import importlib.util
from pathlib import Path

from app import create_app
from app.extensions import db
from app.models import (AcademicLevel, AcademicYear, Course, CourseOffering, Department, Faculty, LecturerProfile,
                        Programme, Semester)

SEED_PATH = Path(__file__).resolve().parent.parent / "scripts" / "seed_academics.py"


def load_seed():
    spec = importlib.util.spec_from_file_location("seed_academics", SEED_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_seed_is_idempotent_and_keeps_imported_rows_unverified(tmp_path, monkeypatch):
    monkeypatch.setenv("TEST_DATABASE_URL", f"sqlite:///{(tmp_path / 'seed.db').as_posix()}")
    app = create_app("testing")
    seed = load_seed()
    monkeypatch.setattr(seed, "create_app", lambda: app)

    with app.app_context():
        db.create_all()

    assert seed.seed() == 0
    assert seed.seed() == 0

    with app.app_context():
        for model in (Faculty, Department, Programme, AcademicLevel, AcademicYear, Semester, Course, LecturerProfile,
                      CourseOffering):
            assert db.session.query(model).count() > 0

        assert db.session.query(Programme).count() == 13
        assert all(p.programme_type and p.duration_years for p in db.session.query(Programme))
        assert db.session.query(LecturerProfile).filter_by(
            full_name="Dr. Ebenezer Komla Gavua", designation="Head of Department").count() == 1
        assert db.session.query(LecturerProfile).filter_by(
            full_name="Prof. Seth Alornyo", designation="Associate Professor").count() == 1
        assert db.session.query(LecturerProfile).filter_by(
            full_name="Mr. Solomon Anab", designation="Assistant Lecturer").count() == 1
        assert all(not lecturer.email and not lecturer.phone_number and not lecturer.staff_id
                   for lecturer in db.session.query(LecturerProfile))
        assert db.session.query(Course).count() == 11
        assert db.session.query(CourseOffering).count() == 11
        assert all(offering.is_verified is False for offering in db.session.query(CourseOffering))
        assert all(offering.verification_note for offering in db.session.query(CourseOffering))
