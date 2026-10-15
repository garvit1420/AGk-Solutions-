# Automated Result Tabulation and Discrepancy Resolution System

A multi-tenant web platform that automates school examination result
processing: it ingests marks from spreadsheets, cross-verifies them against
exam attendance and fee eligibility, flags every discrepancy for a human to
resolve, and generates report cards only once the data is clean.

Minor project, 7th semester CSE, MBM University Jodhpur.
Team: Avnee Dadhich, Garvit Chourasia, Kuldeep Singh.

## The pipeline

```
Fee status  ->  Eligibility  ->  Exam attendance  ->  Marks upload
                                      |
                                      v
                            Discrepancy engine
                                      |
                                      v
                       Resolution dashboard (staff)
                                      |
                                      v
                        Report cards + PTM sheets
```

Each stage is checked against the one before it. Because exam attendance is
recorded independently of marks, the engine can detect errors that no single
spreadsheet could reveal on its own — a student with marks who never sat the
paper, or a student who sat it but whose marks were never uploaded.

## Repository layout

```
backend/     Django + Django REST Framework. All data, rules and security.
frontend/    React + TypeScript. The screens; talks to the backend only via /api.
```

The two folders are independent: each has its own dependencies, its own
`.gitignore`, and is started on its own. All business logic lives in the
backend — the frontend only displays data and sends requests.

| Layer | Technology |
|---|---|
| Frontend | React 19, TypeScript (strict), Vite, Tailwind CSS, shadcn/ui, TanStack Query, React Router |
| API | Django REST Framework |
| Backend | Django 5.2, Python 3.13 |
| Database | SQLite in development, PostgreSQL in production |

## First-time setup

You need Python 3.13 and Node 22.

**Backend**

```powershell
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt

copy .env.example .env
# Generate a secret key and paste it into .env as SECRET_KEY:
python -c "from django.core.management.utils import get_random_secret_key as k; print(k())"

python manage.py migrate
python manage.py createsuperuser
```

**Frontend**

```powershell
cd frontend
npm install
```

The superuser belongs to no school, so it can use the Django admin but not the
React app. To sign in to the app, create a School in the admin, then a user
attached to it with a role. Usernames are namespaced by school code, e.g.
`sunrise.principal`.

## Running it

There are two ways to run the system.

### Development — backend and frontend started separately

Use this while writing code. The frontend reloads instantly on every save.

```powershell
# Terminal 1
cd backend
.venv\Scripts\activate
python manage.py runserver

# Terminal 2
cd frontend
npm run dev
```

Open **http://127.0.0.1:5173**. Vite forwards every `/api` request to Django
on port 8000, so the browser sees a single origin and cookies work without
any CORS setup.

### Full system — backend only

Use this for demos, the viva, and production. Django serves the React app,
the API and the admin from one process.

```powershell
cd frontend
npm run build                 # once, and again after any frontend change

cd ..\backend
.venv\Scripts\activate
python manage.py runserver
```

Open **http://127.0.0.1:8000**. If you forget to build, the page tells you to.

| URL | Served by |
|---|---|
| `/`, `/login`, `/students`, ... | The React app (`frontend/dist/index.html`) |
| `/assets/...` | The React app's JS, CSS and fonts, via WhiteNoise |
| `/api/...` | Django REST Framework |
| `/admin/` | Django admin — a staff tool for entering and inspecting data |

To use PostgreSQL instead of SQLite, change one line in `backend/.env`; no
code changes are needed:

```
DATABASE_URL=postgres://user:password@127.0.0.1:5432/agk_results
```

## Code layout

| Path | Contains |
|---|---|
| `backend/config/settings/` | `base.py`, `dev.py`, `prod.py` |
| `backend/apps/core/` | Tenancy primitives (`TenantModel`, `TenantQuerySet`, `school_of`); serving the React app |
| `backend/apps/api/` | Auth endpoints, permissions, tenant-scoped viewset and serializer bases, URL router |
| `backend/apps/accounts/` | Custom user model and the six roles |
| `backend/apps/schools/` | School, academic year, class, section, student, enrolment |
| `backend/apps/academics/` | Subjects, exam schemes, terms, components, grade scales, teacher assignments |
| `backend/apps/fees/` | Fee demands, payments, exam eligibility |
| `backend/apps/exams/` | Exams, exam attendance, marks, monthly attendance |
| `backend/apps/ingestion/` | Spreadsheet upload and column mapping |
| `backend/apps/validation/` | Discrepancy rules and findings |
| `backend/apps/reports/` | Computed term and subject results |
| `backend/apps/audit/` | Append-only audit trail |
| `frontend/src/lib/api.ts` | The only module that talks to the server |
| `frontend/src/features/` | One folder per feature: `auth`, `dashboard`, `students`, ... |
| `frontend/src/components/ui/` | shadcn/ui components (generated; edit freely) |

Each Django app keeps its own `serializers.py` and `api.py`, so the three of us
can work on different apps without merge conflicts. New endpoints are
registered in `backend/apps/api/urls.py`.

## How configuration replaces code

A school's assessment system is data, not Python. Supporting a new board means
seeding rows, not editing logic:

```
ExamScheme ("CBSE 2025-26, Classes 9-10")
  └─ Term ("Term 1", 50% of the final result)
      └─ AssessmentComponent ("Periodic Test", max 10)
                             ("Half Yearly Exam", max 80)

GradeScale ("CBSE 2025-26")
  └─ GradeBand (91-100 -> A1), (81-90 -> A2), ...
```

## Security design

Student records are sensitive. The following are deliberate and should not be
loosened without discussion. Most have a test in `backend/apps/api/tests/` or
`backend/apps/core/tests/` that fails if they regress.

**Tenant isolation.** One database with a `school` foreign key on every
tenant-owned row. `TenantQuerySet.for_school()` returns an empty queryset when
no school is given — it fails closed, so a bug that loses the school context
leaks nothing rather than everything.

**The active school comes only from the logged-in user.** `school_of(request)`
reads it from the authenticated user and never from a URL, query parameter,
header or request body, because those are attacker-controlled.

**Every API viewset is scoped.** `TenantScopedViewSet` narrows the queryset to
the user's school, so another school's record returns 404 even when its id is
guessed, and stamps the school onto new rows so a `school` field in the payload
is ignored.

**Related fields are scoped too.** By default DRF would accept *any* id for a
foreign key. `TenantScopedSerializer` limits each one to the user's own school,
so an enrolment cannot be created pointing at another school's student.

**Fail-closed defaults.** The API requires login unless a view explicitly opts
out. Write access is role-checked (`backend/apps/api/permissions.py`).

**Session cookies, not tokens.** The session cookie is `HttpOnly`, so no
JavaScript can read it, and it can be revoked server-side. The frontend writes
nothing to `localStorage` or `sessionStorage`. CSRF is enforced on every unsafe
request, including the login endpoint itself, which DRF leaves unprotected by
default.

**Content Security Policy.** When Django serves the app, the page may only run
scripts from this server — no inline scripts, no `eval`, no third-party hosts.
This is the main defence left against XSS once tokens are out of reach.

**Login hardening.** Rate limited to 10 attempts a minute; identical errors for
a wrong username and a wrong password; failed attempts written to the audit
log; session key rotated on login.

**No destructive deletes.** Students and enrolments cannot be deleted through
the API, because that would cascade into marks history. They are deactivated.

**Uploads are treated as untrusted.** Size limit, extension allowlist, and a
magic-byte check, so a renamed file cannot be stored as a spreadsheet.

**Invariants live in the database.** Constraints enforce that an absent student
has no marks, grade bands do not overlap, an eligibility override has a written
reason, and a discrepancy cannot be closed without a note — regardless of which
code path writes the row.

**Frontend.** The post-login redirect only accepts in-app paths (no open
redirect). Logging out clears every cached response, because school computers
are shared between staff.

**Passwords.** Argon2 hashing, 10-character minimum, Django's full validator set.

**Append-only audit log.** `AuditLog.save()` refuses to modify an existing row.

`python manage.py check --deploy` passes with zero warnings under
`config.settings.prod`.

## Checks

```powershell
cd backend
python manage.py test            # tenancy, API security and app-serving tests

cd ..\frontend
npx tsc -b                       # type-check
npm run lint
npm run build
```

## Demo data

```powershell
cd backend
python manage.py seed_demo --reset
```

Builds **Sunrise Public School**: Classes 1–10, sections A–D, 1,200 students,
about 70 teachers, fees, Term 1 exams (Periodic Test + Half Yearly) with
attendance and marks, and monthly attendance — plus **53 deliberately planted
errors** covering every rule. The discrepancy screen compares what the engine
finds against that list ("Planted 53 · Found 53 · Not planted 0").

All demo logins use the password `Sunrise@2026`:

| Username | Role |
|---|---|
| `sunrise.principal` | Principal: everything, eligibility overrides, publishing |
| `sunrise.admin` | School admin |
| `sunrise.accountant` | Fees |
| `sunrise.ct7a` | Class teacher of 7-A (pattern: `ct<class><section>`) |
| `sunrise.math1` | Mathematics teacher (pattern: `<subject code><n>`) |

## The discrepancy rules

| Code | Rule | Severity |
|---|---|---|
| R01 | Exam paper not uploaded | Blocker |
| R02 | Present in exam but no marks | Blocker |
| R03 | Marks without an exam attendance record | Blocker |
| R04 | Marks belong to a student of another section | Blocker |
| R05 | Marks outside 0–maximum | Blocker |
| R07 | Absent in exam but has marks | Blocker |
| R08 | Present but marked AB | Blocker |
| R09 | Blocked for fees but sat the exam without an override | Blocker |
| R10 | Daily attendance below the school minimum | Warning |
| R12 | Zero marks while present | Warning |
| R13 | One subject far below the student's other subjects | Warning |
| R14 | Marks identical, roll by roll, to another section | Warning |
| R15 | Every student has the same marks | Warning |
| R16 | Absent from every paper of the term | Info |

Rules live in `backend/apps/validation/rules.py`; adding one is a single
decorated function. Findings persist across runs: fixing the data
auto-resolves a finding on the next run, a finding marked fixed but still
present reopens, and a dismissed finding stays dismissed.

## Status

Built:

- Fees and exam eligibility: per-class fee gate (RTE-aware), principal
  overrides with a written reason, demo payments, reminder emails, fee upload
- Exams: Excel template per paper, all-or-nothing upload, inline corrections,
  pending-teacher list
- Discrepancy engine (14 rules) and resolution dashboard with an audit trail
- Results: computation, publishing gated on zero open blockers, marks locked
  after publishing
- Annual result: each subject weighted across Term 1 and Term 2, promotion
  decision (promoted / compartment / detained). Classes up to the school's
  no-detention limit (default 8, per the RTE Act) are always promoted, with
  failed subjects listed for remedial classes. A student barred for unpaid
  fees is shown as incomplete, never as failed
- Printable term and annual report cards, PTM sheets and admit cards
  (Print → Save as PDF)
- Demo data generator: Term 1 with planted errors, Term 2 clean
- Whole system runnable from the backend alone, with the built React app

Not yet built:

- Co-scholastic grades and class-teacher remarks entry
- SMS/WhatsApp notifications (email only)
- Column-mapping for sheets in a school's own layout (the template is fixed)
