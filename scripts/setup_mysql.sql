-- Creates the project databases and the MySQL accounts (section 6 of the plan).
-- Before running: replace ALL THREE 'CHANGE_ME_...' passwords below with your own strong passwords.
-- Put the ktu_app password in .env as DB_PASSWORD. Do not commit the edited copy.
--
-- Run with:  sudo mysql < /tmp/setup_mysql.sql      (see docs/installation.md step 4)
-- Then, after the tables exist:  sudo mysql < scripts/grant_app_privileges.sql

CREATE DATABASE IF NOT EXISTS ktu_attendance CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
CREATE DATABASE IF NOT EXISTS ktu_attendance_test CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;

-- Used by the running app. Its rights are set table by table in grant_app_privileges.sql,
-- so it can never change or delete audit log rows.
CREATE USER IF NOT EXISTS 'ktu_app'@'localhost' IDENTIFIED BY 'CHANGE_ME_APP_PASSWORD';

-- Used only to create or change tables (migrations). Its password is typed when needed, never stored.
CREATE USER IF NOT EXISTS 'ktu_admin'@'localhost' IDENTIFIED BY 'CHANGE_ME_ADMIN_PASSWORD';
GRANT ALL PRIVILEGES ON ktu_attendance.* TO 'ktu_admin'@'localhost';

-- Used only by the automated tests, and only on the separate test database.
CREATE USER IF NOT EXISTS 'ktu_test'@'localhost' IDENTIFIED BY 'CHANGE_ME_TEST_PASSWORD';
GRANT ALL PRIVILEGES ON ktu_attendance_test.* TO 'ktu_test'@'localhost';

FLUSH PRIVILEGES;
