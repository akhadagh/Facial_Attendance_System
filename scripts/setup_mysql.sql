-- Creates the project database and the two MySQL accounts (section 6 of the plan).
-- Before running: replace BOTH 'CHANGE_ME_...' passwords below with strong passwords,
-- and put the ktu_app password in .env as DB_PASSWORD. Do not commit the edited copy.
--
-- Run with:  sudo mysql < scripts/setup_mysql.sql

CREATE DATABASE IF NOT EXISTS ktu_attendance CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
CREATE DATABASE IF NOT EXISTS ktu_attendance_test CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;

-- Used by the running app: data access only, no DROP or GRANT.
CREATE USER IF NOT EXISTS 'ktu_app'@'localhost' IDENTIFIED BY 'CHANGE_ME_APP_PASSWORD';
GRANT SELECT, INSERT, UPDATE, DELETE ON ktu_attendance.* TO 'ktu_app'@'localhost';

-- Used only for schema migrations and the test database.
CREATE USER IF NOT EXISTS 'ktu_admin'@'localhost' IDENTIFIED BY 'CHANGE_ME_ADMIN_PASSWORD';
GRANT ALL PRIVILEGES ON ktu_attendance.* TO 'ktu_admin'@'localhost';
GRANT ALL PRIVILEGES ON ktu_attendance_test.* TO 'ktu_admin'@'localhost';

FLUSH PRIVILEGES;
