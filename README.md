# AGK Results

**A web app that helps schools produce correct exam results.** Teachers enter
marks, the software checks them for mistakes, and once everything is clean it
prints report cards. One installation can serve many schools, and each school
only ever sees its own data.

Minor project, 7th semester CSE, MBM University Jodhpur.
Team: Avnee Dadhich, Garvit Chourasia, Kuldeep Singh.

---

## What problem does it solve?

In most schools, results are made by hand in Excel: marks from many teachers are
copied into one sheet, totals are added, and mistakes slip through onto report
cards. This software replaces that with a pipeline where **every step is checked
against the one before it**:

```
Student list  ->  Fees  ->  Exam eligibility  ->  Marks entry
                                                      |
                                                      v
   Report cards  <-  Results  <-  Fix problems  <-  Automatic checks
```

For example, the checks catch: a student marked **absent** who still has marks,
marks higher than the paper's maximum, a student **blocked for unpaid fees** who
sat the exam anyway, a whole column of marks copied into the wrong class, and
teachers who have not uploaded yet. Results cannot be published until every
serious problem is fixed.

## What it can do

- **Onboard a school**: import its student list from Excel and its photos from a
  ZIP; print **ID cards** (front and back, 10 to an A4 sheet)
- **Fees and eligibility**: record payments, block exams for unpaid fees (older
  classes) or withhold the report card (younger classes, as the RTE Act requires),
  principal can override with a written reason
- **Marks**: teachers download an Excel sheet for their subject, fill it in and
  upload it; a sheet with any bad row is rejected whole, with the row number
- **14 automatic checks** and a screen to fix or explain each problem
- **Results**: term results, a yearly result with a promotion decision, report
  cards, parent-teacher-meeting sheets and admit cards (print or save as PDF)
- **Per-school look**: each school gets its own colour, logo, and ID card and
  report card design
- **Audit log**: who changed what, when, and why

## Set it up (about 10 minutes)

You need **Python 3.13** and **Node 22**. Open two terminals in this folder.

**1. Backend** (Windows PowerShell shown; on Mac/Linux use `source .venv/bin/activate` and `cp`)

```powershell
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt

copy .env.example .env
python -c "from django.core.management.utils import get_random_secret_key as k; print(k())"
```

Open the new `backend\.env` file and paste that long text after `SECRET_KEY=`.
Then:

```powershell
python manage.py migrate
python manage.py seed_demo --reset      # a ready-made demo school, takes ~20 seconds
python manage.py runserver
```

**2. Frontend** (second terminal)

```powershell
cd frontend
npm install
npm run dev
```

**3. Open http://127.0.0.1:5173 and log in:**

| Username | Password | Role |
|---|---|---|
| `sunrise.principal` | `Sunrise@2026` | Principal (can do everything) |
| `sunrise.accountant` | `Sunrise@2026` | Fees only |
| `sunrise.ct7a` | `Sunrise@2026` | Class teacher of 7-A |
| `sunrise.math1` | `Sunrise@2026` | Maths teacher (sees only their own subject) |

The demo school has 1,200 students and **53 mistakes planted on purpose**. Open
**Discrepancy check**, press **Run discrepancy check**, and it should report
*planted 53, found 53*.

## Use it for a real school

Instead of the demo, create the school and import its own data:

```powershell
python manage.py create_school --name "Sunrise Public School" --code sunrise --year 2026-27 --city Jodhpur --state Rajasthan
```

It asks for the principal's password. Log in as `sunrise.principal`, go to
**Students**, download the Excel template, fill in the school's students and
upload it. Then upload the photos ZIP (each file named by admission number, like
`SPS-0001.jpg`) and print the ID cards.

To change a school's colour, logo or card design later, open
http://127.0.0.1:8000/admin/ (log in with a superuser from
`python manage.py createsuperuser`) and edit the school's **Appearance** section.

## Who can do what

| Role | Can do |
|---|---|
| Principal | Everything, including fee overrides and publishing results |
| Admin | School setup, imports, computing results |
| Accountant | Fees |
| Class teacher | Fix problems in their class |
| Subject teacher | Upload marks for their own subjects only |

## Run it as one program (for a demo)

```powershell
cd frontend
npm run build
cd ..\backend
python manage.py runserver
```

Now http://127.0.0.1:8000 serves the app, the API and the admin together, so the
frontend does not need to run separately.

## How the code is organised

```
backend/    Django + Django REST Framework: the data, the rules, the security
frontend/   React + TypeScript: the screens
```

| Folder | What is in it |
|---|---|
| `backend/apps/schools` | Schools, students, classes; importing; photos; ID card data |
| `backend/apps/fees` | Fees and exam eligibility |
| `backend/apps/exams` | Marks, exam attendance, monthly attendance |
| `backend/apps/validation` | The 14 checks (`rules.py`) and how they run (`engine.py`) |
| `backend/apps/reports` | Term and yearly results |
| `backend/apps/audit` | The audit log |
| `frontend/src/features` | One folder per screen |
| `frontend/src/features/print/templates` | Each school's ID card and report card designs |

Built with Django 5.2, Django REST Framework, React 19, TypeScript, Vite,
Tailwind CSS and shadcn/ui. It uses SQLite while developing and PostgreSQL in
production (change one line, `DATABASE_URL` in `backend/.env`).

## Giving a school its own design

A school picks a design in its settings. To add a new one:

1. Add it to `ID_CARD_TEMPLATES` or `REPORT_CARD_TEMPLATES` in
   `backend/apps/schools/themes.py`.
2. Write the matching component in `frontend/src/features/print/templates/` and
   register it there (`idCardTemplates.ts`, or add a case in `ReportHeader.tsx`).

## Security, in short

Student records are sensitive, so these are deliberate:

- **Schools are walled off.** The school always comes from the logged-in user,
  never from the URL or request, and every query is filtered by it.
- **Login uses a secure session cookie** that scripts cannot read; nothing is
  kept in browser storage. Passwords are hashed with Argon2.
- **Photos and uploaded sheets are never public files.** They are served only to
  logged-in staff of the same school, and deleted when the student or school is.
- **Uploads are treated as untrusted**: size limits, real file-type checks, and
  photos are re-encoded (which also strips camera location data).
- **Important rules live in the database**, such as "an absent student has no
  marks" and "an override needs a written reason".

## Common problems

| Problem | Fix |
|---|---|
| `ModuleNotFoundError` or `manage.py` cannot import Django | Activate the virtual environment first (`.venv\Scripts\activate`) |
| Login says it cannot reach the server | The backend is not running; start `python manage.py runserver` |
| "SECRET_KEY" error on start | You skipped pasting the key into `backend\.env` |
| Page says the build is missing (port 8000) | Run `npm run build` in `frontend`, or use the dev server on port 5173 |
| Fees, Exams, Results pages say the exam scheme is not set up | A new school has no exam terms yet; use the demo (`seed_demo --reset`) or set them up in the admin |
| Port already in use | Another copy is running; close it, or stop the process using port 8000 or 5173 |

## Not built yet

Planned next, in this order: importing teachers and their classes from Excel;
daily attendance entry by class teachers; a parent portal with real fee payment
(Razorpay); report cards sent to parents on WhatsApp.

## Tests

```powershell
cd backend
python manage.py test

cd ..\frontend
npx tsc -b
npm run lint
```
