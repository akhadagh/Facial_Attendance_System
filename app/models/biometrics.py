"""Records ABOUT face images and trained models. The images and model files
themselves live in the private instance/ folder, never in the database or URLs."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from ..extensions import db
from .base import CreatedAtMixin, SampleSplit, enum_column, utcnow


class FaceSample(CreatedAtMixin, db.Model):
    __tablename__ = "face_samples"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Deleting a student's samples (consent withdrawn) removes these rows too.
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True)
    file_name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)  # random name, no personal data
    capture_batch: Mapped[str] = mapped_column(String(32), nullable=False)
    split: Mapped[SampleSplit] = mapped_column(enum_column(SampleSplit), default=SampleSplit.TRAIN, nullable=False)
    sharpness: Mapped[float | None] = mapped_column(Float)
    brightness: Mapped[float | None] = mapped_column(Float)
    captured_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)


class RecognitionModel(db.Model):
    __tablename__ = "recognition_models"

    id: Mapped[int] = mapped_column(primary_key=True)
    version: Mapped[int] = mapped_column(Integer, unique=True, nullable=False)
    file_name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    trained_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    trained_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    student_count: Mapped[int] = mapped_column(Integer, nullable=False)
    sample_count: Mapped[int] = mapped_column(Integer, nullable=False)
    threshold: Mapped[float | None] = mapped_column(Float)  # LBPH distance limit, from validation
    params: Mapped[dict] = mapped_column(JSON, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
