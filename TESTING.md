# Testing report

Tested on the `main` branch after the student portal and Razorpay changes (commit 3c413fb).

**Environment:** Windows 11, Python 3.13, Node.js v26.15.0, SQLite. Payment gateway left on `simulated`; no real payment keys were used.

## Automated results

| Check | Command | Result |
|---|---|---|
| Backend unit and API tests | `python manage.py test` | 221 tests ran, all passed (22.3 s) |
| Database migrations | `python manage.py migrate` | Applied accounts.0003 and audit.0007 without errors |
| Demo data | `python manage.py seed_demo --reset` | 300 students, 10 sections, 53 planted errors |
| Frontend lint | `npm run lint` | 0 errors, 2 warnings (react-refresh, in button.tsx and badge.tsx) |
| Frontend type check and build | `npm run build` | Passed |

## Notes

- The warnings printed during the backend run come from tests that send invalid requests on purpose, for example wrong logins and forbidden access.
- `npm install` reports 16 dependency vulnerabilities (1 critical). They have not been reviewed yet.
- `backend/.env` contains a stray line `notepad .env` that causes an "Invalid line" message. It does not affect the tests.

## Not yet tested

- Manual check in the browser: student login, demo payment, and student access to staff pages.
- Razorpay checkout with `rzp_test_` keys.
