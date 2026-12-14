# AGK Results

**Exam results for a college: checked marks, ranks and feedback, and a student portal.** Teachers enter marks, a discrepancy engine catches mistakes, results are computed with ranks and percentiles, and students see where they stand, raise queries, pay fees and download a provisional marksheet. Teachers can run an AI reading of answer sheets and release the feedback after checking it.

Minor project, 7th semester B.Tech CSE, MBM University Jodhpur.  
**Team**: Er. Avnee Dadhich, Er. Garvit Chourasia, Er. Kuldeep Rajpurohit.

---

## 1. How it works

```
Marks entry  ->  Discrepancy check  ->  Compute results  ->  Publish  ->  Student dashboard
(teacher)        (principal/staff)      (rank, feedback)     (principal)
```

Results cannot be published while a blocking discrepancy is open. Publishing re-runs the check first.

- **Marks**: one row or many at once, or an Excel template. Changing a saved mark needs a reason and is kept in a history.
- **Results**: percentage, grade, department and college rank, percentile, mean, standard deviation, variance, z-score, topper marks and written feedback that the teacher can edit.
- **Discrepancy rules**: eight are on by default. Attendance and fee rules return when those features are switched on.
- **Study analysis**: an AI estimate of weak topics, run by the teacher on the paper page, edited if needed and then released to students. It never changes marks.
- **Student portal**: semester marks with SGPA/CGPA and backlogs, statistics, fees (Razorpay test mode or a simulated gateway), queries (discrepancy, re-evaluation, answer sheet viewing, profile correction), released feedback, and a provisional marksheet PDF that anyone can check at `/verify/<code>/`.

## Student study assistant

The student Feedback page has a chat assistant. It sends the configured provider only the student's published marks and released feedback, with names, roll and enrolment numbers, email and phone removed. It uses the same `ai.provider`, `ai.model`, `ai.allow_external`, `AI_API_KEY` and `AI_BASE_URL` as study analysis. When those are not set up, it answers with a rule-based summary. `ai.student_chat_daily_limit` (default 15) caps messages per student per day.

## 2. Roles

| Role | Signs in to |
|---|---|
| Teacher | My subjects, marks entry, AI analysis, scanned copies, queries and results for the sections they teach |
| Exam-cell teacher | All queries, answer sheet approvals and student photos (set `is_exam_cell` in `/admin/`) |
| Student | Own results, fees, queries, feedback, profile and marksheet. Students cannot change their password |
| Principal | Everything in the office screens, including publishing |
| Django superuser | `/admin/` and `/api/settings/` |

## 3. Technology

Python 3.12 or 3.13, Django 5.2, Django REST Framework, SQLite (PostgreSQL in production), PyMuPDF, Pydantic, Jinja2. React 19, TypeScript, Vite, Tailwind CSS v4, TanStack Query, Base UI.

## 4. Run it locally

Backend (Python 3.12+):

```bash
cd backend
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # then set SECRET_KEY
python -c "from django.core.management.utils import get_random_secret_key as k; print(k())"
python manage.py migrate
python manage.py seed_demo --reset    # DEMO_MODE=True in .env gives the password in DEMO_LOGINS.md
python manage.py createsuperuser   # only if you need /admin/ or settings
python manage.py runserver
```

Frontend (Node.js 20.19+ or 22.12+), in a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open http://127.0.0.1:5173.

The demo is one college with 3 departments, semesters 3 and 5 with a published earlier semester each, 360 students, 9 teachers, fees, a few queries and 27 planted errors. Logins are in [DEMO_LOGINS.md](DEMO_LOGINS.md).

Without `DEMO_MODE=True` every login gets its own random password, written once to `backend/demo_credentials.csv` (not committed). To give a student a new one:

```bash
python manage.py reset_student_password <username>
```

### Demo data and your own college

The demo college is read from the workbooks in `backend/fixtures/demo_data/`; nothing about it is in the code.

| Workbook | Sheets |
|---|---|
| `college.xlsx` | college, sessions, grade_scale, papers, settings (`value` is JSON) |
| `departments_subjects.xlsx` | departments, subjects, sections |
| `teachers.xlsx` | staff, teachers, assignments |
| `students.xlsx` | students, enrolments |
| `marks.xlsx` | exams, marks (`AB` for absent), planted_errors |
| `fees.xlsx` | demands, payments |
| `activity.xlsx` | queries, answer_sheets |

Copy the folder, edit it and run:

```bash
python manage.py seed_demo --reset --data-dir path/to/your/workbooks
```

A college that does not use semesters can set `college.term_label` to "Year" or "Trimester". The `schools` app and `School` model keep their internal names; everything people read says college.

Keep the sheet and column names. A wrong row stops the seed with its file, sheet and row number, and nothing is saved. `--per-section 12` loads only roll numbers 1 to 12 of each section (all the sample errors are on those). `seed_demo` is for demo data: it makes every account new.

To recompute results after marks change:

```bash
python manage.py compute_results <term_id> [--department CSE]
```

## 5. Settings

Environment variables (`backend/.env`, never committed): `FEATURE_FEES`, `FEATURE_ATTENDANCE` (both off), `AI_API_KEY`, `AI_BASE_URL`, `ANALYSIS_MODE`, `PRIVATE_MEDIA_ROOT`. See `backend/.env.example`.

Also: `TIME_ZONE`, `DEMO_PASSWORD`, `DEMO_MODE`, `PAYMENT_GATEWAY` with `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET` and `RAZORPAY_WEBHOOK_SECRET`, `PUBLIC_BASE_URL`, `MARKSHEET_SIGN_P12` and `MARKSHEET_SIGN_PASSWORD`.

The frontend has one optional build setting, `VITE_LOGIN_FOOTER` (see `frontend/.env.example`).

College settings (grade bands, pass mark, rules, fees, query window, AI limits, display name, and `college.term_label` for "Semester", "Year" and so on) are changed by a superuser in `/admin/` or with `PATCH /api/settings/`.

### Online fee payment

`PAYMENT_GATEWAY=simulated` (the default) takes no money. For Razorpay test mode set it to `razorpay`, put `rzp_test_` keys in `backend/.env`, and in the Razorpay dashboard add a webhook for `payment.captured` pointing at `https://<your-site>/api/payments/razorpay/webhook/` with the same secret as `RAZORPAY_WEBHOOK_SECRET`. The webhook records a payment even if the student closes the browser.

### Marksheets

Set `PUBLIC_BASE_URL` so the printed address and QR code point at your site. The PDF is signed only if `MARKSHEET_SIGN_P12` (a PKCS#12 certificate) and its password are set; a self-signed certificate shows as untrusted in PDF readers.

### Turning on study analysis

It is off until configured.

1. Set `ai.provider` to `ollama`, `openai_compatible` or `gemini`, and `ai.model` to a model that reads images.
2. Set `AI_BASE_URL` and, if the service needs it, `AI_API_KEY` in `backend/.env`.
3. For anything other than Ollama on the same machine, set `ai.allow_external` to true. **Students' uploaded documents are then sent to that service.**

**OCR (for models that read only text).** Install [Tesseract](https://github.com/UB-Mannheim/tesseract/wiki) on the server and turn on the college setting `ai.ocr`. Pages are then read on the server and the model is sent the text, not the images. Tesseract reads printed pages well and handwriting poorly. Set `TESSERACT_CMD` if the program is not on the PATH.

Teachers upload the files; students cannot. Uploads are stored outside the public media folder and deleted after the run unless `analysis.keep_files` or `copy_view.enabled` is on. Names, roll numbers and departments are not put in prompts, though anything written on the pages themselves is sent with them. Sample files are in `backend/fixtures/analysis_samples/`.

## 6. Single-Service Mode (Production & Demo)

To serve both frontend and backend through a single port (8000) using WhiteNoise without needing a separate Vite dev server:

```bash
# Build the frontend bundle
cd frontend
npm run build

# Run the backend
cd ../backend
python manage.py runserver
```

Open **http://127.0.0.1:8000/** to view the unified web application.

---

## 7. Deployment Guide (Free Hosting)

Because AGK Results is configured to serve the React SPA directly from Django via WhiteNoise, the entire project can be hosted as a **single unified Web Service on free platforms like Render**:

### Deploying on Render (Free Web Service)

1. Add a production WSGI server (`gunicorn`) to `backend/requirements.txt`:
   ```text
   gunicorn==23.0.0
   ```
2. Create a new **Web Service** on [Render](https://render.com) connected to your repository.
3. Configure settings:
   - **Environment**: `Python 3`
   - **Build Command**:
     ```bash
     cd frontend && npm install && npm run build && cd ../backend && pip install -r requirements.txt && python manage.py migrate && python manage.py seed_demo --reset
     ```
   - **Start Command**:
     ```bash
     cd backend && gunicorn config.wsgi:application
     ```
4. Set Environment Variables in Render:
   - `DJANGO_SETTINGS_MODULE`: `config.settings.prod`
   - `SECRET_KEY`: `<generated-random-secret-key>`
   - `ALLOWED_HOSTS`: `.onrender.com`
   - `CSRF_TRUSTED_ORIGINS`: `https://<your-service-name>.onrender.com`
   - `DATABASE_URL`: `sqlite:///db.sqlite3` (or attach a free PostgreSQL instance from Render/Neon)

---

## 8. Layout

```
backend/apps/     academics, accounts, analysis, api, audit, core, exams,
                  fees, ingestion, queries, reports, schools, validation
frontend/src/     components, features, lib, styles/tokens.css, types
```

Colours and type sizes live in `frontend/src/styles/tokens.css`.

## 9. Checks

```bash
cd backend && python manage.py test
cd frontend && npm run lint && npm run build
```
