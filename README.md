# AGK Results

**A web app that helps schools produce correct, error-free exam results.** Teachers enter marks, a 14-rule discrepancy engine catches mistakes and cross-checks eligibility, and once verified, staff can compute term/annual results, apply RTE Act-compliant promotion rules, and generate print-ready report cards and admit cards. One installation serves multiple schools with complete data isolation.

Minor project, 7th semester B.Tech CSE, MBM University Jodhpur.  
**Team**: Er. Avnee Dadhich, Er. Garvit Chourasia, Er. Kuldeep Rajpurohit.

---

## 1. What Problem Does It Solve?

In most schools, results are processed manually using spreadsheets: marks from multiple teachers are copy-pasted across workbooks, manual totals lead to errors, and discrepancies slip unnoticed onto printed report cards. 

**AGK Results** replaces manual spreadsheet consolidation with an automated, sequential pipeline where **every step is checked against the one before it**:

```
[1. Student List & Onboarding]
             │
             ▼
[2. Fees & Eligibility Gate] (RTE compliance, Principal override)
             │
             ▼
[3. Exam Marks & Attendance] (Excel download/upload or web sheet)
             │
             ▼
[4. Discrepancy Engine] (14 automated checks: planted vs detected)
             │
             ▼
[5. Results & Promotion] (Term 1, Term 2, Annual weighted promotion)
             │
             ▼
[6. Print & Publishing] (Report cards, Annual cards, Admit cards, PTM sheets)
```

The system ensures that **results cannot be published until all blocking discrepancies are investigated and resolved**.

---

## 2. Core Features & Capabilities

- **Pipeline Dashboard & Analytics**:
  - Live pipeline tracker showing progress across fees, exams, discrepancies, and results.
  - Interactive charts: Grade distribution, Open discrepancies by rule, Class-wise score averages, and Annual promotion breakdown.
  - Quick term switching (Term 1 / Term 2) with instant context updates across all views.

- **Fees & Exam Eligibility Gate (Step 1)**:
  - Automated eligibility calculation based on outstanding fees.
  - **RTE Act Compliance**: Students in primary/elementary classes (Classes 1–8) are never barred from taking exams; their report cards are withheld instead.
  - **Principal Override**: Principal can grant exam eligibility to blocked students with a mandatory written audit reason.
  - One-click demo fee payments and receipt recording.

- **Exams & Marks Ingestion (Step 2)**:
  - Download pre-formatted subject-wise Excel marksheet templates.
  - Upload marks via Excel spreadsheet with instant row-level error reporting, or edit directly in the web sheet.
  - Tracks teacher submission status: identifies pending papers and teachers who have not uploaded.
  - Per-teacher view: Subject teachers can only view and upload their assigned subjects.

- **Automated Discrepancy Engine (Step 3)**:
  - 14 strict validation rules running across completeness, validity, cross-referencing, and statistical anomalies:
    - `R01`: Exam paper not uploaded yet *(Blocker)*
    - `R02`: Student present but marks missing *(Blocker)*
    - `R03`: Marks entered without attendance record *(Blocker)*
    - `R04`: Student enrolled in different section *(Blocker)*
    - `R05`: Marks exceed paper maximum or below 0 *(Blocker)*
    - `R07`: Student marked absent on roll but has marks *(Blocker)*
    - `R08`: Student marked present on roll but given 'AB' in marks *(Blocker)*
    - `R09`: Ineligible student sat exam without override *(Blocker)*
    - `R10`: Monthly attendance below minimum threshold *(Warning)*
    - `R12`: Zero marks while marked present *(Warning)*
    - `R13`: Single subject performance far below student's average *(Warning)*
    - `R14`: Identical mark pattern across sections *(Warning)*
    - `R15`: Identical mark for every student in class *(Warning)*
    - `R16`: Student absent from all scheduled exams *(Info)*
  - Class teachers and administrators can resolve discrepancies with explanatory notes.

- **Results & Promotion Decisions (Step 4)**:
  - **Term Results**: Compute totals, percentages, grades, and pass/fail/incomplete statuses per term.
  - **Annual Weighted Results**: Combine Term 1 and Term 2 according to school weightings (e.g., 50% + 50%).
  - **Configurable Promotion Rules**:
    - Automatic promotion up to no-detention limit (Class 8 default, RTE Act) with remedial subject tracking.
    - Above cut-off: Passing criteria, compartment eligibility (failing up to $N$ subjects), or detention.
    - Students barred for fees marked as `Incomplete` rather than failed.

- **Print-Ready Documents**:
  - Term Report Cards and Annual Report Cards.
  - Admit Cards for exam entry with roll numbers and student details.
  - Parent-Teacher Meeting (PTM) broadsheets with section-wide marks overview.

- **Multi-Tenancy & School Onboarding**:
  - Strict school data isolation based on authenticated session context.
  - Student directory with live debounced search and pagination.
  - Excel student onboarding (Principal/Admin): download a template, upload the filled sheet. Every row is validated and a sheet with any bad row is rejected whole. Missing classes and sections are created automatically.

- **Parent Portal & Online Fee Payment**:
  - Principal/Admin create parent logins in one click from the guardian phone numbers already on file (siblings share one login). Each login gets a random temporary password, shown once, which the parent must change at first sign-in.
  - Parents see only their own children: fee breakdown, what is due, exam eligibility, and payment receipts. They can pay all or part of the outstanding fees; payment clears the student's fee block immediately.
  - Parents also see their child's **published** term and annual results and can open and print the full marksheet. Drafts are never shown, and a result withheld for unpaid fees is listed as "on hold" with the reason, without any marks.
  - Principal, Admin and Accountant get a **live fee-payment feed** on the Dashboard and the Fees page ("Aarav (7-A) paid ₹5,000, fees fully paid"), refreshed every 15 seconds.
  - **Payments are simulated.** The built-in gateway approves every payment and moves no real money; such receipts are flagged *Demo* and the portal says so. **Razorpay is built in**: set `PAYMENT_GATEWAY=razorpay`, `RAZORPAY_KEY_ID` and `RAZORPAY_KEY_SECRET` in `backend/.env`. The server creates the order, the parent pays in Razorpay's popup, and the payment is recorded only after the server verifies Razorpay's signature and re-reads the order. Other providers plug in at `backend/apps/fees/gateway.py`.

### School Setup & Teacher Self-Service

- **School setup** (principal/admin, `/setup`): four repeatable steps that take a new school from an empty database to marks entry with no Django admin: the academic year, subjects per class, the exam structure (terms, weights and exams such as "Half Yearly, 80 marks", with a default CBSE-style grade scale), and a one-click creation of every exam paper (one per section, subject and exam). Existing rows are skipped, never duplicated. Co-scholastic subjects get no marks papers. Run step 4 again after adding a section or subject.
- **My classes** (`/my-classes`): teachers choose the section and subject they teach. A section-subject pair has exactly one teacher, enforced by a database constraint, so a second teacher is told who already has it. A teacher can undo a mistaken choice until marks exist for it; after that only the principal or an admin can release it. Choosing a class is what authorises mark entry for it.
- **Class report cards** (class teacher, `/my-class`): every subject's marks for the teacher's own section side by side, with who teaches each subject and how many students' marks are in. The class teacher builds draft report cards for their section only (published ones never change), writes a remark per child (kept when the cards are rebuilt, locked once published), and opens each card. Publishing stays with the principal.


### Document Studio: ID cards, admit cards and results from any data

The Dashboard opens with **"What to build today?"** (principal, admin and class teachers; also under *Document studio* in the sidebar, `/documents`). Each document project is a named workspace that keeps its design, uploaded information, links, field connections and generated drafts, so a batch can be reopened, duplicated for another class, or regenerated after a file changes.

- **Design** (`/studio/:id`): a canvas at real print size (millimetres) with text, image, photo, shape, fixed and repeating table elements. Start from a ready template, a blank page, or **import a Word (.docx) or PDF file**: Word paragraphs, tables and images become editable elements and `«merge fields»` / `{{fields}}` become variables; a PDF keeps its exact look as the page background and its text is detected so a click turns any of it into a field. Every element is *static* (the same on each document), *variable* (from your information), or *computed* (total, percentage, grade, pass/fail, rank and more, using the school's grade scale). A card can have a **back side** (address, date of birth, contact details, instructions), and a background image can be faded with *Image opacity*.
- **Data & links**: upload Excel/CSV files, **tables in PDF files**, photographs (images or a .zip) or use the school's own records (students, published results, subject marks, timetable, eligibility). Each source keeps its name, columns, row numbers and a preview, and can be downloaded as Excel to check or correct it. Pre-numbered rows with nothing but a serial number are not counted (the source says which, and can keep them). You then say how the files relate, e.g. *Students · Roll No is the same as Maths marks · Student ID*, choosing one or several matching records per document. Records are joined **only** through these links, never by row order or similar-looking names; matching column pairs are offered as suggestions you confirm.
- **Generate & drafts**: one document per record of the primary source. A document is *blocked* when its identifier is blank or repeated or several records match it, *incomplete* when a required field has no value (left blank, never guessed), and *needs review* for lesser problems. Each value shows where it came from (source, row, column). Drafts are browsed, approved, printed one per page or tiled on A4 (two-sided cards: duplex sheets with mirrored backs, or front beside back to fold), or exported to Excel. Approving result drafts does not publish them; publication stays on the Results page.
- **Discrepancy review boundary**: the engine for checking generated documents is a separate component. `backend/apps/documents/engine/review.py` defines the contract (`DiscrepancyReviewer`, `ReviewContext` with sources, links, linked records and provenance), and reviewers are registered with `DOCUMENT_DISCREPANCY_REVIEWERS`. Until one is registered, the drafts say plainly that they have been checked by generation safeguards only, not reviewed for discrepancies.
- **PDF tables**: ruled tables are read exactly; tables without borders are judged from text alignment and marked for checking. Scanned pages need the Tesseract program on the server (`sudo apt install tesseract-ocr`), and OCR results must be verified.
- **Not yet built**: extracting tables from Word files as *data sources* (the upload is accepted and marked "not supported yet"; export the table to Excel instead), and links that continue on from a many-per-document source. Word import in "exact appearance" mode needs LibreOffice (`soffice`) on the server; the editable mode does not.

The pipeline itself (`backend/apps/documents/engine/`) is plain Python with no Django or UI dependency: plan the joins → resolve each object's records → evaluate computed fields → render template values → review.
---

## 3. Technology Stack

- **Backend**:
  - Python 3.12+ / 3.13
  - Django 5.2 & Django REST Framework (DRF)
  - Database: SQLite (local development) / PostgreSQL (production with `psycopg`)
  - Session Security: `HttpOnly`, `SameSite=Lax` session cookies with Argon2 password hashing
  - Static Asset Serving: WhiteNoise with compressed manifest storage
- **Frontend**:
  - React 19 & TypeScript
  - Vite & Tailwind CSS v4
  - Routing: React Router v7 with route-level lazy loading
  - State & Server Sync: TanStack React Query v5
  - Icons & UI: Lucide React & Radix / shadcn/ui components

---

## 4. Local Development Setup

### Prerequisites
- **Python 3.12 or 3.13**
- **Node.js 20 or 22**

### Step 1: Backend Setup

In your first terminal:

```bash
# Navigate to backend
cd backend

# Create and activate virtual environment
python3 -m venv .venv
source .venv/bin/activate       # On Windows: .venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Configure environment variables
cp .env.example .env
```

Generate a random secret key and set it in `backend/.env`:
```bash
python -c "from django.core.management.utils import get_random_secret_key as k; print(k())"
```

Apply database migrations and populate the demo school:
```bash
python manage.py migrate
python manage.py seed_demo --reset
python manage.py runserver
```

> **Demo Seed Data**: Creates **Sunrise Public School** with 300 students across Classes 1–5 (sections A and B), 5 subject teachers (English, Hindi, Mathematics, Science and Computer), with each section's single class teacher also teaching a subject in three other classes, fee records, Term 1 & Term 2 exams, and **53 planted errors** in Term 1 to test the discrepancy engine. For the large version (1,200 students, Classes 1–10, four sections each) run `python manage.py seed_demo --reset --classes 10 --sections 4`. Every demo login is listed in [DEMO_LOGINS.md](DEMO_LOGINS.md).

### Step 2: Frontend Setup

In a second terminal:

```bash
# Navigate to frontend
cd frontend

# Install packages and start dev server
npm install
npm run dev
```

Open **http://127.0.0.1:5173** in your browser.

---

## 5. Demo Accounts & Evaluation Workflow

All demo accounts share the password: `Sunrise@2026`

| Username | Role | Scope of Access |
|---|---|---|
| `sunrise.principal` | Principal | Full access: fee overrides, run discrepancy checks, publish results |
| `sunrise.accountant` | Accountant | Fees and payment recording only |
| `sunrise.maheshvyas` | Class Teacher (3-A) | Attendance, section marks, and discrepancy resolution for Class 3-A |
| `sunrise.gopalsaini` | Subject Teacher | Marks entry for assigned Mathematics papers only |

### Evaluation Quick-Test Flow
1. **Login** as `sunrise.principal`.
2. **Dashboard**: View high-level metrics, grade distribution, and open blockers.
3. **Discrepancy Check**: Navigate to **Discrepancy check** and click **Run discrepancy check**.
   - Notice that it flags **"Planted 53 · Found 53"**.
   - Filter by rule or section, open any discrepancy, and review or resolve it.
4. **Fees**: View students blocked for fees; test the **Override** option with a reason.
5. **Results**:
   - Check **Term results** for any section.
   - Switch to **Annual result & promotion** to view weighted promotion decisions (Promoted, Compartment, Detained).
   - Click **Print report card** or **Admit cards** to view print-ready layouts.

---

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

## 8. Project Architecture & Directory Layout

```
.
├── backend/
│   ├── apps/
│   │   ├── academics/    # Exam schemes, grade scales, subjects
│   │   ├── accounts/     # User roles (Principal, Teacher, Accountant) & auth
│   │   ├── api/          # Unified DRF router and viewset endpoints
│   │   ├── audit/        # Audit trails (who modified marks/overrides & why)
│   │   ├── core/         # SPA root view, demo seed management commands
│   │   ├── documents/    # Document studio: projects, sources, generation engine, template import
│   │   ├── exams/        # Marks, attendance, Excel template parser & generator
│   │   ├── fees/         # Fee structures, payment records, eligibility engine
│   │   ├── ingestion/    # Spreadsheet parsing and validation utilities
│   │   ├── reports/      # Term & Annual result calculation and promotion logic
│   │   ├── schools/      # Multi-tenant School, ClassLevel, Section, Student models
│   │   └── validation/   # 14 discrepancy rules and evaluation engine
│   ├── config/           # Django settings (base, dev, prod) and URL routing
│   └── manage.py
├── frontend/
│   ├── src/
│   │   ├── components/   # AppShell, Sidebar, charts, UploadBox, UI elements
│   │   ├── features/
│   │   │   ├── auth/         # Login screen and authentication guards
│   │   │   ├── dashboard/    # KPI cards, pipeline tracker, and analytics charts
│   │   │   ├── documents/    # Document studio: home, builder, data & links, drafts, print
│   │   │   ├── exams/        # Marksheet uploads, grid editor, teacher progress
│   │   │   ├── fees/         # Fee registers and principal override dialogues
│   │   │   ├── print/        # Report cards, PTM sheets, admit card layouts
│   │   │   ├── results/      # Term & Annual results with promotion tabs
│   │   │   ├── students/     # Student search, section directory
│   │   │   └── validation/   # Discrepancy inspection and resolution interface
│   │   ├── lib/          # API client, formatting helpers
│   │   └── types/        # TypeScript data contracts matching DRF serializers
│   └── vite.config.ts
└── README.md
```

---

## 9. Testing & Quality Verification

Run automated test suites and linters:

```bash
# Backend unit & regression tests
cd backend
python manage.py test

# Frontend type checks and code formatting
cd ../frontend
npx tsc -b
npm run lint
```
