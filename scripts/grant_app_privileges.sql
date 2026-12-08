-- Gives the app account (ktu_app) exactly the rights it needs, table by table.
-- Run AFTER the tables exist (python scripts/db_upgrade.py), and again after any migration that adds a table:
--     sudo mysql < scripts/grant_app_privileges.sql
--
-- The audit log only allows SELECT and INSERT, so recorded actions cannot be edited or erased by the app.

USE ktu_attendance;

-- Remove any older, broader database-wide grant (from the Stage 1 version of setup_mysql.sql).
-- The error "There is no such grant defined" here is harmless and is skipped.
DELIMITER //
CREATE PROCEDURE ktu_revoke_old_grant()
BEGIN
  DECLARE CONTINUE HANDLER FOR SQLEXCEPTION BEGIN END;
  REVOKE SELECT, INSERT, UPDATE, DELETE ON ktu_attendance.* FROM 'ktu_app'@'localhost';
END //
DELIMITER ;
CALL ktu_revoke_old_grant();
DROP PROCEDURE ktu_revoke_old_grant;

GRANT SELECT, INSERT, UPDATE, DELETE ON ktu_attendance.users TO 'ktu_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON ktu_attendance.courses TO 'ktu_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON ktu_attendance.students TO 'ktu_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON ktu_attendance.enrolments TO 'ktu_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON ktu_attendance.consents TO 'ktu_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON ktu_attendance.face_samples TO 'ktu_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON ktu_attendance.recognition_models TO 'ktu_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON ktu_attendance.class_sessions TO 'ktu_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON ktu_attendance.verification_rounds TO 'ktu_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON ktu_attendance.round_sightings TO 'ktu_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON ktu_attendance.attendance_records TO 'ktu_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON ktu_attendance.notification_outbox TO 'ktu_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON ktu_attendance.faculties TO 'ktu_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON ktu_attendance.departments TO 'ktu_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON ktu_attendance.programmes TO 'ktu_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON ktu_attendance.academic_levels TO 'ktu_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON ktu_attendance.academic_years TO 'ktu_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON ktu_attendance.semesters TO 'ktu_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON ktu_attendance.class_groups TO 'ktu_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON ktu_attendance.classrooms TO 'ktu_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON ktu_attendance.lecturer_profiles TO 'ktu_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON ktu_attendance.course_offerings TO 'ktu_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON ktu_attendance.lecturer_course_allocations TO 'ktu_app'@'localhost';
GRANT SELECT, INSERT ON ktu_attendance.audit_log TO 'ktu_app'@'localhost';
GRANT SELECT ON ktu_attendance.alembic_version TO 'ktu_app'@'localhost';

FLUSH PRIVILEGES;
