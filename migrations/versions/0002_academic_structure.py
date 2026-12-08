"""academic structure: faculties, departments, programmes, terms, classes, offerings

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-07

Additive only. Existing courses, students, sessions and attendance rows are preserved.
The new columns on existing tables are nullable, and courses.lecturer_id is widened to
allow a timetable course that has not yet been assigned to a lecturer.
"""

from alembic import op
import sqlalchemy as sa


revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "faculties",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=20), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
        sa.UniqueConstraint("name"),
    )

    op.create_table(
        "departments",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("faculty_id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=20), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["faculty_id"], ["faculties.id"], name="fk_departments_faculty",
                                ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
        sa.UniqueConstraint("name"),
    )
    op.create_index("ix_departments_faculty", "departments", ["faculty_id"])

    op.create_table(
        "programmes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("department_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("award", sa.String(length=40), nullable=True),
        sa.Column("is_verified", sa.Boolean(), nullable=False),
        sa.Column("source", sa.String(length=160), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["department_id"], ["departments.id"], name="fk_programmes_department",
                                ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )
    op.create_index("ix_programmes_department", "programmes", ["department_id"])

    op.create_table(
        "academic_levels",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=40), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.CheckConstraint("number > 0 AND number <= 900", name="ck_academic_level_number"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
        sa.UniqueConstraint("number"),
    )

    op.create_table(
        "academic_years",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=20), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("is_current", sa.Boolean(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )

    op.create_table(
        "semesters",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("academic_year_id", sa.Integer(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=40), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("is_current", sa.Boolean(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["academic_year_id"], ["academic_years.id"], name="fk_semesters_year",
                                ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("academic_year_id", "number", name="uq_semester_per_year"),
    )

    op.create_table(
        "class_groups",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("programme_id", sa.Integer(), nullable=False),
        sa.Column("level_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["programme_id"], ["programmes.id"], name="fk_class_groups_programme",
                                ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["level_id"], ["academic_levels.id"], name="fk_class_groups_level",
                                ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("programme_id", "level_id", "name", name="uq_class_group"),
    )
    op.create_index("ix_class_groups_programme_level", "class_groups", ["programme_id", "level_id"])

    op.create_table(
        "classrooms",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("building", sa.String(length=120), nullable=True),
        sa.Column("capacity", sa.Integer(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("capacity IS NULL OR capacity > 0", name="ck_classroom_capacity"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )

    op.create_table(
        "lecturer_profiles",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("full_name", sa.String(length=160), nullable=False),
        sa.Column("title", sa.String(length=20), nullable=True),
        sa.Column("designation", sa.String(length=120), nullable=True),
        sa.Column("department_id", sa.Integer(), nullable=True),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("is_verified", sa.Boolean(), nullable=False),
        sa.Column("source", sa.String(length=160), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["department_id"], ["departments.id"], name="fk_lecturer_profiles_department",
                                ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_lecturer_profiles_user",
                                ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id"),
    )
    op.create_index("ix_lecturer_profiles_name", "lecturer_profiles", ["full_name"])

    op.create_table(
        "course_offerings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("course_id", sa.Integer(), nullable=False),
        sa.Column("academic_year_id", sa.Integer(), nullable=False),
        sa.Column("semester_id", sa.Integer(), nullable=False),
        sa.Column("programme_id", sa.Integer(), nullable=False),
        sa.Column("level_id", sa.Integer(), nullable=False),
        sa.Column("class_group_id", sa.Integer(), nullable=True),
        sa.Column("classroom_id", sa.Integer(), nullable=True),
        sa.Column("expected_students", sa.Integer(), nullable=True),
        sa.Column("is_verified", sa.Boolean(), nullable=False),
        sa.Column("verification_note", sa.String(length=255), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("expected_students IS NULL OR expected_students >= 0",
                           name="ck_offering_expected_students"),
        sa.ForeignKeyConstraint(["course_id"], ["courses.id"], name="fk_offerings_course",
                                ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["academic_year_id"], ["academic_years.id"], name="fk_offerings_year",
                                ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["semester_id"], ["semesters.id"], name="fk_offerings_semester",
                                ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["programme_id"], ["programmes.id"], name="fk_offerings_programme",
                                ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["level_id"], ["academic_levels.id"], name="fk_offerings_level",
                                ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["class_group_id"], ["class_groups.id"], name="fk_offerings_class_group",
                                ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["classroom_id"], ["classrooms.id"], name="fk_offerings_classroom",
                                ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("course_id", "academic_year_id", "semester_id", "programme_id", "level_id",
                            "class_group_id", name="uq_offering_term"),
    )
    op.create_index("ix_offerings_term", "course_offerings", ["academic_year_id", "semester_id"])
    op.create_index("ix_offerings_programme_level", "course_offerings", ["programme_id", "level_id"])

    op.create_table(
        "lecturer_course_allocations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("lecturer_profile_id", sa.Integer(), nullable=False),
        sa.Column("offering_id", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(length=40), nullable=True),
        sa.Column("is_verified", sa.Boolean(), nullable=False),
        sa.Column("source", sa.String(length=160), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["lecturer_profile_id"], ["lecturer_profiles.id"],
                                name="fk_allocations_lecturer", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["offering_id"], ["course_offerings.id"],
                                name="fk_allocations_offering", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("lecturer_profile_id", "offering_id", name="uq_allocation"),
    )
    op.create_index("ix_allocations_offering", "lecturer_course_allocations", ["offering_id"])

    with op.batch_alter_table("courses") as batch_op:
        batch_op.add_column(sa.Column("department_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("programme_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("level_id", sa.Integer(), nullable=True))
        batch_op.alter_column("lecturer_id", existing_type=sa.Integer(), nullable=True)
        batch_op.create_foreign_key("fk_courses_department", "departments", ["department_id"], ["id"],
                                    ondelete="SET NULL")
        batch_op.create_foreign_key("fk_courses_programme", "programmes", ["programme_id"], ["id"],
                                    ondelete="SET NULL")
        batch_op.create_foreign_key("fk_courses_level", "academic_levels", ["level_id"], ["id"],
                                    ondelete="SET NULL")
        batch_op.create_index("ix_courses_programme", ["programme_id"])
        batch_op.create_index("ix_courses_department", ["department_id"])

    with op.batch_alter_table("students") as batch_op:
        batch_op.add_column(sa.Column("programme_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("level_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("class_group_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key("fk_students_programme", "programmes", ["programme_id"], ["id"],
                                    ondelete="SET NULL")
        batch_op.create_foreign_key("fk_students_level", "academic_levels", ["level_id"], ["id"],
                                    ondelete="SET NULL")
        batch_op.create_foreign_key("fk_students_class_group", "class_groups", ["class_group_id"],
                                    ["id"], ondelete="SET NULL")
        batch_op.create_index("ix_students_programme", ["programme_id"])
        batch_op.create_index("ix_students_class_group", ["class_group_id"])

    with op.batch_alter_table("class_sessions") as batch_op:
        batch_op.add_column(sa.Column("offering_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("classroom_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key("fk_sessions_offering", "course_offerings", ["offering_id"], ["id"],
                                    ondelete="SET NULL")
        batch_op.create_foreign_key("fk_sessions_classroom", "classrooms", ["classroom_id"], ["id"],
                                    ondelete="SET NULL")
        batch_op.create_index("ix_sessions_offering", ["offering_id"])


def downgrade():
    with op.batch_alter_table("class_sessions") as batch_op:
        batch_op.drop_index("ix_sessions_offering")
        batch_op.drop_constraint("fk_sessions_classroom", type_="foreignkey")
        batch_op.drop_constraint("fk_sessions_offering", type_="foreignkey")
        batch_op.drop_column("classroom_id")
        batch_op.drop_column("offering_id")

    with op.batch_alter_table("students") as batch_op:
        batch_op.drop_index("ix_students_class_group")
        batch_op.drop_index("ix_students_programme")
        batch_op.drop_constraint("fk_students_class_group", type_="foreignkey")
        batch_op.drop_constraint("fk_students_level", type_="foreignkey")
        batch_op.drop_constraint("fk_students_programme", type_="foreignkey")
        batch_op.drop_column("class_group_id")
        batch_op.drop_column("level_id")
        batch_op.drop_column("programme_id")

    with op.batch_alter_table("courses") as batch_op:
        batch_op.drop_index("ix_courses_department")
        batch_op.drop_index("ix_courses_programme")
        batch_op.drop_constraint("fk_courses_level", type_="foreignkey")
        batch_op.drop_constraint("fk_courses_programme", type_="foreignkey")
        batch_op.drop_constraint("fk_courses_department", type_="foreignkey")
        batch_op.alter_column("lecturer_id", existing_type=sa.Integer(), nullable=False)
        batch_op.drop_column("level_id")
        batch_op.drop_column("programme_id")
        batch_op.drop_column("department_id")

    op.drop_index("ix_allocations_offering", table_name="lecturer_course_allocations")
    op.drop_table("lecturer_course_allocations")
    op.drop_index("ix_offerings_programme_level", table_name="course_offerings")
    op.drop_index("ix_offerings_term", table_name="course_offerings")
    op.drop_table("course_offerings")
    op.drop_index("ix_lecturer_profiles_name", table_name="lecturer_profiles")
    op.drop_table("lecturer_profiles")
    op.drop_table("classrooms")
    op.drop_index("ix_class_groups_programme_level", table_name="class_groups")
    op.drop_table("class_groups")
    op.drop_table("semesters")
    op.drop_table("academic_years")
    op.drop_table("academic_levels")
    op.drop_index("ix_programmes_department", table_name="programmes")
    op.drop_table("programmes")
    op.drop_index("ix_departments_faculty", table_name="departments")
    op.drop_table("departments")
    op.drop_table("faculties")
