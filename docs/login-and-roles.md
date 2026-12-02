# Login and roles (Stage 4)

Covers FR1 (authentication), FR2 (user accounts) and part of FR14 (audit) from the plan.

## Who can do what

| Page | Address | Admin | Lecturer | Not logged in |
| --- | --- | --- | --- | --- |
| Log in | `/login` | yes | yes | yes |
| Dashboard | `/dashboard` | yes | yes (own courses only) | sent to login |
| Change own password | `/account/password` | yes | yes | sent to login |
| Users list | `/admin/users/` | yes | refused (403) | sent to login |
| Add user | `/admin/users/new` | yes | refused | sent to login |
| Deactivate / activate | `/admin/users/<id>/active` (POST) | yes | refused | sent to login |
| Reset a password | `/admin/users/<id>/password` | yes | refused | sent to login |
| Health check | `/health` | public, shows no data | | |

Students never log in.

## Login rules

- Email is not case sensitive. Wrong email and wrong password give the same message, so nobody can test which emails have accounts.
- 5 wrong passwords in a row lock the account for 15 minutes. A correct login resets the count. An admin password reset also unlocks.
- Deactivated accounts cannot log in. If an admin deactivates someone who is logged in, they are logged out on their next click.
- An admin cannot deactivate their own account, and the last active admin cannot be deactivated.
- Passwords: at least 10 characters, stored only as a scrypt hash.

## Session and form protection

- A fresh session is started at login (stops "session fixation").
- 30 minutes without activity logs you out. Cookies are HttpOnly and SameSite=Lax (and Secure once HTTPS is on).
- Every form carries a hidden CSRF token. A form sent without it is refused with error 400.
- Logout only works as a button (POST), so a link or image on another site cannot log you out.
- After login, `?next=` only follows addresses inside this app.

## Audit log entries

`login.success`, `login.failed`, `login.locked`, `login.blocked`, `logout`, `user.created`, `user.activated`,
`user.deactivated`, `user.password_reset`, `user.password_changed`. Passwords are never written.

## Files

| File | Job |
| --- | --- |
| `app/auth/__init__.py` | Creates the `auth` blueprint (a group of pages). |
| `app/auth/service.py` | The login rules: lockout, inactive check, audit rows. No web code, so it is easy to test. |
| `app/auth/routes.py` | Login, logout and change-password pages. |
| `app/auth/forms.py` | The forms and their checks (reuses `app/validation.py`). |
| `app/auth/decorators.py` | `@role_required(Role.ADMIN, ...)`, put on every page. |
| `app/blueprints/users.py` | Admin user pages. |
| `app/blueprints/main.py` | Start page (sends you to login or dashboard), dashboard, health check. |
| `app/templates/` | `base.html` (top bar, messages), `auth/`, `users/`, `dashboard.html`, `error.html`. |
| `app/static/js/confirm.js` | Asks "Deactivate ...?" before the button works. |
| `tests/test_auth.py` | 40 tests, including one that tries every page with no login and with the wrong role. |

## How to check it yourself

```bash
cd ~/Desktop/Facial_Attendance_System
source .venv/bin/activate
python -m pytest            # expect 152 passed
python run.py               # then open http://127.0.0.1:5000
```

1. Log in with the admin account you created in Stage 3.
2. Users, then Add user: make a lecturer.
3. Open a private window, log in as the lecturer, and type `/admin/users/` in the address bar. You should see "You do not have permission".
4. Type a wrong password 5 times for the lecturer. The 6th try says the account is locked.
5. As admin, Reset password for the lecturer. That unlocks it.
