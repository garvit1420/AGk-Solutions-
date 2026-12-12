# AGK Results

**Exam results for a college: checked marks, ranks and feedback, and AI study help.** Teachers enter marks, a discrepancy engine catches mistakes, results are computed with ranks and percentiles, and students see where they stand. A student can also upload a question paper and answer sheet to get an estimate of what to work on.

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
- **Study analysis**: an AI estimate of weak topics and what to practise. It never changes marks.

## 2. Roles

| Role | Signs in to |
|---|---|
| Teacher | My papers, marks entry, results and feedback for the sections they teach |
| Student | Own results, subject detail, study analysis |
| Principal | Everything in the office screens, including publishing |
| School Admin | Setup, students and office screens |
| Class Teacher, Subject Teacher | Office screens limited to their own section or subjects (school model) |
| Accountant, Parent | Fees; only useful with `FEATURE_FEES=True` |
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
python manage.py seed_demo --reset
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

The demo is one college with 3 departments, semesters 3 and 5, 360 students, 9 teachers and 27 planted errors. `--per-section N` changes the class size (default 30). Logins are in [DEMO_LOGINS.md](DEMO_LOGINS.md).

To recompute results after marks change:

```bash
python manage.py compute_results <term_id> [--department CSE]
```

## 5. Settings

Environment variables (`backend/.env`, never committed): `FEATURE_FEES`, `FEATURE_ATTENDANCE` (both off), `AI_API_KEY`, `AI_BASE_URL`, `ANALYSIS_MODE`, `PRIVATE_MEDIA_ROOT`. See `backend/.env.example`.

College settings (grade bands, pass mark, rules, AI limits, display name) are changed by a superuser in `/admin/` or with `PATCH /api/settings/`.

### Turning on study analysis

It is off until configured.

1. Set `ai.provider` to `ollama`, `openai_compatible` or `gemini`, and `ai.model` to a model that reads images.
2. Set `AI_BASE_URL` and, if the service needs it, `AI_API_KEY` in `backend/.env`.
3. For anything other than Ollama on the same machine, set `ai.allow_external` to true. **Students' uploaded documents are then sent to that service.**

Uploads are stored outside the public media folder and deleted after the run unless `analysis.keep_files` is on. Names, roll numbers and departments are not put in prompts, though anything written on the pages themselves is sent with them. Sample files are in `backend/fixtures/analysis_samples/`.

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
                  fees, ingestion, reports, schools, validation
frontend/src/     components, features, lib, styles/tokens.css, types
```

Colours and type sizes live in `frontend/src/styles/tokens.css`.

## 9. Checks

```bash
cd backend && python manage.py test
cd frontend && npm run lint && npm run build
```
