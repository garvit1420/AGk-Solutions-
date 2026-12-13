# AGK Results: Student Portal Code Plan

Repo: garvit1420/AGk-Solutions- (main at commit 71edc4a, 13 Dec 2026). Django 5.2 + DRF, React 19 + TypeScript + Vite + Tailwind v4.
Read GitHub freely. Never run `git commit`, `git push` or anything that writes to GitHub. Leave changes uncommitted. After each task print the files changed, a branch name and a commit message.
Run `python manage.py test`, `npm run lint` and `npm run build` after every task. Add new keys only to `.env.example`, never to `.env`.
Before editing any area, read its current code and tests. Field names below are targets; reuse an existing field or table when one already does the job.

This plan extends `AGK-CODE-PLAN.md`. Where the two disagree, this file wins for the student role.

---

## 0. What the student role can and cannot do

| Action | Student |
|---|---|
| View own results, tabulation, stats, profile | yes (read) |
| Download own provisional marksheet PDF | yes |
| Pay fees (Razorpay) | yes |
| Raise discrepancy, re-evaluation, copy-view, profile-correction query + upload proof | yes |
| View AI feedback released by a teacher | yes (read) |
| Upload question paper or answer sheet for AI analysis | **no** (teacher only) |
| Change own password | **no** |
| Edit marks, profile, or anything else | no |

Rules for every student endpoint: filter by `request.user.student`; no student id in any URL; another student's object returns 404.

---

## 1. Student account policy (no password change)

Reason: parents use the student login to pay fees and see performance, so the student must not be able to lock them out.

### 1.1 Backend
- `ChangePasswordView` (`apps/api/views.py`, route `auth/change-password/`): return 403 with a clear message when `request.user.role == "student"`.
- Student users never get `must_change_password=True`. Fix the student login creation (`StudentLoginCreateView` in `apps/schools/api.py`) and `seed_demo`. Check the guard in `apps/api/permissions.py` (the `must_change_password` branch) still works for teachers.
- Student login creation must generate a **random password per student** (`secrets`, 10 characters, letters and digits without look-alike characters) and return a one-time CSV (username, password) in the response. Never store the plain password and never derive it from the roll number.
- Password reset by an admin only: management command `reset_student_password <username>` that prints a new random password once, plus the Django admin action "Reset password". Audit-log every reset.
- Demo seed keeps the fixed demo password only when `DEMO_MODE=true` (new setting, default false in `.env.example`, true in the demo seed command output).
- Keep the login throttle. Add a lock-out after N failed attempts per username (`auth.max_failed_logins`, default 5, lock for 15 minutes) so roll-number guessing does not work.

### 1.2 Frontend
- Remove "Change password" from the student portal nav (`PortalShell` and `StudentShell`). Redirect `/change-password` to `/student` for students.
- Remove the forced change-password screen for students.

### 1.3 Tests
Student POST to change-password is 403; teacher change-password still works; created student logins have unique random passwords and `must_change_password=False`; lock-out after repeated failures; reset command works and writes an audit row.

---

## 2. Razorpay payment in the student role

### 2.1 What already exists (verify by reading, do not rewrite)
- `apps/fees/gateway.py`: `RazorpayGateway.create_order`, `verify` (HMAC check + re-read of the order), `SimulatedGateway`, `get_gateway()` by `PAYMENT_GATEWAY`.
- `apps/fees/parent_api.py`: `PayView`, `VerifyPaymentView`, `ChildrenView`, guarded by `IsParent` and `gated("fees", ...)`.
- `frontend/src/lib/razorpay.ts` and a fees page under `/parent/fees`.
- Fees are tied to `Enrolment` (`FeeDemand.enrolment`). The college seed runs with `fee_gate_enabled=False` and `feature.fees=false`.

First task: read these, then answer in a comment at the top of the task: does `IsParent` accept the student role, and do college students have an `Enrolment` and `FeeDemand` rows? If not, choose one:
- (a) create an `Enrolment` per college student in the seed, or
- (b) add a nullable `student` FK on `FeeDemand` and `PaymentReceipt` with a migration, and make services accept either. Prefer (b) if the college model no longer uses enrolments.

### 2.2 New student-facing API (do not reuse the `parent/` paths)

```
GET  /api/me/fees/                    demands, outstanding, receipts, gateway info (key id, test/live flag)
POST /api/me/fees/pay/                {demand_ids? , amount?}  -> creates a GatewayOrder, returns checkout payload
POST /api/me/fees/verify/             {order_id, payment_id, signature} -> records payment
POST /api/payments/razorpay/webhook/  Razorpay -> server, no login, signature in header
GET  /api/me/fees/receipts/<id>/pdf/  receipt PDF
```

Permission: `IsStudent`. All wrapped in `gated("fees", ...)`.

### 2.3 Rules (implement exactly)
- New table `GatewayOrder(id, student_id, order_id UNIQUE, amount_paise INT, status ENUM(created, paid, failed), payment_id UNIQUE NULL, created_at, paid_at NULL)`. Created when `pay/` makes the Razorpay order, so the server, not the browser, knows which student an order belongs to.
- `pay/`: amount in integer paise; `0 < amount <= outstanding`; partial payments only if `fees.allow_partial=true`; the order is created for the amount the server computes; the client cannot set the student.
- `verify/`: look up `GatewayOrder` by `order_id` and require `student == request.user.student` (404 otherwise); check the signature; re-read the order from Razorpay and use **its** amount and status; record the payment and receipt in one `transaction.atomic()`; if `payment_id` already recorded, return the existing receipt (idempotent).
- Webhook: verify `X-Razorpay-Signature` with `RAZORPAY_WEBHOOK_SECRET`; handle `payment.captured` and `order.paid`; record the payment the same way if not already recorded; always answer 200 for events already processed; ignore unknown events. This covers a student closing the tab after paying.
- Payments never block results: new setting `fees.block_results=false` (default). The old exam-eligibility gate stays off.
- Every state change goes to the audit log (student id, order id, amount, status). Never log keys or signatures.
- Keep `PAYMENT_GATEWAY=simulated` as the default. For Razorpay use only `rzp_test_` keys in development. Add to `.env.example`: `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET` with empty values.
- `GET /api/me/fees/` returns `is_test` (key id starts with `rzp_test_`) so the UI shows a "Test mode: no real money" banner.

### 2.4 Frontend
- Student route `/student/fees`: outstanding card, list of demands with due dates, amount input (if partial allowed), "Pay with Razorpay" button, receipts list with PDF download, empty and error states.
- Flow: call `pay/`, open Razorpay Checkout with the returned order, on success call `verify/`, then refresh. If the popup is closed, show "Payment not completed" and do nothing. If verify fails, show "We could not confirm your payment. If money was deducted it will be confirmed automatically" (the webhook handles it).
- Nav item "Fees" in `StudentShell` when `features.fees` is on.

### 2.5 Tests (mock the HTTP calls; no network)
Bad signature rejected; order of another student returns 404; amount tampering ignored (amount comes from Razorpay's order); amount above outstanding is 400; duplicate verify returns the same receipt and does not double-count; webhook replay is idempotent; webhook with bad signature is 400; webhook records a payment when the browser never called verify; partial payment disabled rejects partial amounts; student without fees feature gets 404.

---

## 3. Study analysis: teacher uploads, student only reads feedback

Current state: students create analyses (`apps/analysis/views.py`, class `StudentView`). Change the ownership.

### 3.1 Data model changes
- `StudyAnalysis`: add `created_by_teacher` FK (non-null for new rows), `paper` FK (required), `released_at` NULL, `released_by_teacher` NULL. Keep `student` FK. New status value `released` after the teacher approves.
- New `AnalysisBatch(id, paper_id, teacher_id, status, total, done, failed, created_at)` so one teacher action covers a whole class.
- `StudyUpload` kinds stay: `question_paper` (one per batch, shared) and `answer_sheet` (one per student). If the repo stores uploads per analysis, store the question paper once per batch and link it.
- `student_weakness` is updated only when an analysis is released.

### 3.2 Teacher endpoints (`IsTeacher` + `CanMarkPaper`)

```
POST /api/papers/<id>/analysis-batches/          multipart: question_paper (1 file) + answer_sheets[] (many)
                                                  + roll_numbers[] (same order) OR file names like <roll_no>.pdf
GET  /api/papers/<id>/analysis-batches/          list with progress
GET  /api/analysis-batches/<id>/                 per-student status, errors
GET  /api/analyses/<id>/                         full result for review
PATCH /api/analyses/<id>/                        teacher edits improvement_areas text before release
POST /api/analyses/<id>/release/                 student can now see it
POST /api/analysis-batches/<id>/release/         release all `done` items
POST /api/analysis-batches/<id>/cancel/
GET  /api/papers/<id>/analysis-summary/          class-level weak topics (counts across students)
```

Rules: roll numbers must belong to students in the paper's roster (reject the whole request listing bad rows); file validation as in `files.py` (magic bytes, size, pages); runs go through the existing runner with at most 2 workers; `analysis.max_llm_calls` and `analysis.run_timeout_s` apply per student analysis; the daily cap becomes `analysis.daily_cap_per_teacher`.

### 3.3 Student endpoints (`IsStudent`, read only)

```
GET /api/me/feedback/            released analyses, newest first (no files, no other students)
GET /api/me/feedback/<id>/       improvement areas, per-question table, repeated weak topics
GET /api/me/weaknesses/?subject=<id>
```

Remove student POST, DELETE and cancel routes and the upload UI. Student sees "AI estimate, not your teacher's marks", plus the teacher's note if the teacher edited it.

### 3.4 Frontend
- Teacher: on the paper page add an "AI analysis" tab: upload question paper, drag many answer sheets, map each file to a roll number (auto from file name, editable), progress per student, review screen with edit and release, and the class-level weak-topic chart.
- Student: replace the "Study analysis" upload page with "Feedback" (list + detail + recurring weak topics). No upload controls anywhere in the student bundle.

### 3.5 Tests
Student POST to the old routes is 404/403; teacher outside the paper's assignment is 403; roll number not in roster rejects the batch; unreleased analysis is invisible to the student; released analysis appears; student A cannot read student B's feedback; class summary counts match a fixture; `FakeProvider` end-to-end for a batch of 3 students; files deleted after the batch unless copy view is enabled (Section 6.4).

### 3.6 Better use of free AI (decision for the agent and the team)

Priority order for the demo, because AI has to be used somewhere:
1. **Teacher-run answer-sheet analysis + class-level weak topics** (this section). Highest value: one upload gives each student a study plan and gives the teacher a "what the class got wrong" report.
2. **AI triage and draft reply for student queries** (Section 6.5). Text only, no images, so it is cheap and works on a small local model.
3. Optional: AI-polished wording of the existing rule-based result feedback. Lowest priority; the rule-based text is already correct and deterministic.

Free provider options, in `apps/analysis/llm/provider.py` settings:
- **Local Ollama**: free and private, runs on the team laptop; vision models read handwriting poorly, so use it for typed answers and for query triage.
- **Gemini API free tier**: the free tier exists, but Google's pricing page lists "Used to improve our products: Yes" for free and "No" for paid. So on the free tier, send only synthetic or anonymised sample sheets, never real student sheets. Check the current free limits in Google AI Studio before the demo.
- Keep `ai.provider=disabled` as the default and keep `ai.allow_external=false` until someone turns it on deliberately.

---

## 4. Tabulation sheet: internal, external, practical, grade, SGPA/CGPA, backlog, semester filter

### 4.1 Data model
- `Subject`: add `credits` (DECIMAL 3,1, default 3) and `kind` ENUM(theory, practical, project) if not present.
- `Paper`: add `component` ENUM(internal, external, practical). Seed and Excel/bulk entry must set it. A subject can have one paper per component with its own `max_marks`.
- `GradeBand`: add `grade_point` (DECIMAL 3,1) and `is_fail` (BOOLEAN). Default 10-point scale is a seed choice; keep it editable in the admin and read it from the grade scale, not from code.
- `SubjectResult(student, term/semester, subject, internal, external, practical, total, max_total, percentage, grade, grade_point, credits, status ENUM(pass, backlog, incomplete), attempt SMALLINT default 1)`. If the repo already has `SubjectResult`, extend it instead of adding a table.
- `SemesterResult(student, semester, sgpa, credits_total, credits_earned, result_status ENUM(pass, backlog, incomplete), cgpa_after)`.
- Settings keys: `grading.component_min_percent` (internal, external, practical, defaults equal today's passing rule), `grading.total_min_percent` (default 33 to keep old tests), `grading.backlog_counts_in_sgpa=true`.

### 4.2 Calculation (`reports/services/compute.py`)
- `total = internal + external + practical` (components that exist for the subject). A missing component makes the subject `incomplete`.
- Subject passes only if every component meets its minimum and `percentage >= grading.total_min_percent`; otherwise `backlog`.
- Grade and grade point from the grade scale by percentage; a failed subject gets the fail band (grade point 0).
- `SGPA = sum(credits_i * gp_i) / sum(credits_i)` over the semester's subjects (backlog subjects included at gp 0 when the setting is true).
- `CGPA = sum(credits * gp) / sum(credits)` over all semesters' latest attempt of each subject.
- Backlog list: subjects whose latest attempt is a backlog. A later passing attempt (supplementary paper) clears it; keep `attempt` history.
- All of this runs inside the existing result computation transaction; recomputation is idempotent.

### 4.3 API
```
GET /api/me/semesters/                  [{semester, status, sgpa, published}]
GET /api/me/tabulation/?semester=<n>    subjects with internal/external/practical/total/max/grade/gp/credits/status,
                                        sgpa, cgpa, credits earned, backlog list, result status
```
Past semesters and the current one use the same endpoint. Unpublished semesters follow the existing `result.show_unpublished_to_students` setting.

### 4.4 Frontend
`/student` becomes the tabulation page: profile header (Section 7), semester switcher (tabs or select, default latest published), subject table with the columns above, a status badge per row (Pass or Backlog), SGPA and CGPA cards, backlog panel, and a "Report discrepancy" button on every row (Section 5). The existing statistics (rank, percentile, distribution) move to a second tab on the same page.

### 4.5 Tests
Hand-computed fixture: two semesters, one backlog; SGPA, CGPA, credits earned and pass/backlog statuses match; a failed component fails the subject even when the total passes; a missing component gives `incomplete`; a cleared backlog on attempt 2 updates CGPA; semester endpoint returns only the student's own rows.

---

## 5. Queries: discrepancy, re-evaluation, copy view, profile correction, with live tracker

### 5.1 Data model (one table for all four kinds)

```
result_query(id, student_id, kind ENUM(discrepancy, reevaluation, copy_view, profile_correction),
             subject_result_id NULL, mark_id NULL,
             category VARCHAR(30), description VARCHAR(1000),
             status ENUM(submitted, under_review, resolved, rejected),
             assigned_teacher_id NULL, reviewer_remark VARCHAR(500) NULL,
             created_at, updated_at, resolved_at NULL)

query_proof(id, query_id, file, original_name, mime, size_bytes, uploaded_at)

query_event(id, query_id, from_status NULL, to_status, by_user_id, remark VARCHAR(500), at)   -- append only
```

Categories: for `discrepancy`: `totaling_error`, `absent_marked`, `wrong_subject`, `marks_not_entered`, `other`. For `reevaluation`: `scrutiny`, `recheck_totaling`. For `copy_view`: `view_answer_sheet`. For `profile_correction`: `name_spelling`, `roll_or_enrollment`, `photo`, `other`.

### 5.2 Student endpoints (`IsStudent`)

```
POST /api/me/queries/                 multipart: kind, category, subject_result_id?, description, proofs[] (0 to 3 files)
GET  /api/me/queries/                 list with current status
GET  /api/me/queries/<id>/            detail + event timeline (status changes with remarks)
POST /api/me/queries/<id>/withdraw/   only while `submitted`
```

Rules:
- Only for the student's own subject result; published results only.
- Window: `queries.window_days` (default 7) after the semester result is published; otherwise 400.
- One open query per (student, subject_result, kind).
- Proof files: PDF, PNG, JPEG by magic bytes, at most 5 MB each, 3 per query; stored outside static serving; served only through an authenticated endpoint to the owner and reviewers.
- `reevaluation` can carry a fee: setting `queries.reevaluation_fee_paise` (default 0). If above 0, creating the query creates a `GatewayOrder` (Section 2) and the query stays hidden from reviewers until payment is verified.
- `copy_view` is accepted only if `copy_view.enabled=true`.

### 5.3 Reviewer endpoints (`IsTeacher`)

```
GET   /api/queries/?status=&kind=&subject=        inbox (teacher sees queries for subjects they teach; exam-cell teacher sees all)
GET   /api/queries/<id>/
POST  /api/queries/<id>/status/        {to_status: under_review|resolved|rejected, remark (required for resolved/rejected)}
POST  /api/queries/<id>/resolve-with-marks/   {new_marks, remark}   -> uses the marks service, reason "Query #<id>: <remark>"
```

- Add `Teacher.is_exam_cell` (BOOLEAN, set in Django admin). Subject teachers handle `discrepancy` and `reevaluation` for their own papers; exam-cell teachers can act on any query and are the only ones who can approve `copy_view` and `profile_correction`.
- Status transitions are validated (`submitted -> under_review -> resolved|rejected`; `submitted -> rejected` allowed). Every transition writes a `query_event` in the same transaction.
- `resolve-with-marks` must call `apps/exams/services/marks.py` so a `MarkRevision` is written, then recompute only that student's results (add `compute_results(student_id=...)` if missing) and set `result.stale` handling as already implemented.
- Teachers cannot read or act on queries outside their assignment (404).

### 5.4 Frontend
- Student: "Report discrepancy" button on each tabulation row opens a modal (category select, description, proof upload with previews, submit). `/student/queries` lists all queries with a status badge and a timeline view (Submitted, Under review, Resolved or Rejected, with time and remark). Poll every 30 seconds while the page is open. Re-evaluation and copy-view buttons sit in the same row menu.
- Teacher: `/teacher/queries` inbox with filters, detail page with proofs, student's current marks, history, and action buttons; "Resolve with new marks" opens a confirm dialog with old and new values.

### 5.5 Copy view (when allowed)
- The answer sheet comes from the teacher's analysis batch upload (Section 3) or a separate "scanned copy" upload on the paper page.
- When an exam-cell teacher approves a `copy_view` query, create `CopyGrant(query, student, paper, expires_at = now + copy_view.days_available)`.
- `GET /api/me/copies/<grant_id>/pages/<n>/` streams the page image with a visible watermark (roll number and date) while the grant is valid; no direct file URL, no download button, `Cache-Control: no-store`.
- Files needed for copy view are kept even when `analysis.keep_files=false`; keep only those that have a grant or a copy-view setting enabled for the paper.

### 5.6 AI triage (optional, after the rest works)
- On query creation, a text-only call (no images, no name or roll number) classifies the description into one of the categories, flags likely duplicates, and writes a one-line summary for the reviewer. Output is a suggestion shown to the reviewer; it never changes status or marks. Disabled when `ai.provider=disabled`.

### 5.7 Tests
Student creates, lists and withdraws own query; another student gets 404; file type and size rejected; window closed is 400; duplicate open query is 400; reviewer outside assignment gets 404; transitions validated and every one writes a `query_event`; resolve-with-marks writes a `MarkRevision`, updates SGPA and the tabulation; reevaluation with a fee stays hidden until payment verified; copy grant expires; copy pages need a valid grant and carry no-store; student cannot upload analyses (Section 3).

---

## 6. Profile check and official downloads

### 6.1 Student profile
- `Student`: add `enrollment_no` (UNIQUE per school) and `photo` (ImageField, private storage). Only teachers with `is_exam_cell` can upload or change the photo (Django admin or a small teacher page); students cannot.
- `GET /api/me/profile/`: name, roll number, enrollment number, department/branch, semester, photo URL (authenticated endpoint, not a public URL). Always shown at the top of the student pages. A "Something wrong? Raise a correction" link creates a `profile_correction` query (Section 5).

### 6.2 Provisional marksheet PDF
```
GET /api/me/marksheet/<semester>/pdf/
GET /verify/<code>/                  public, no login, rate limited
```
- Allowed only for published semesters. If the underlying result is stale, recompute first or return 409.
- Content: college name, "PROVISIONAL MARKSHEET" watermark, profile block with photo, subject table (internal, external, practical, total, grade, grade point, credits, status), SGPA and CGPA, backlog list, issue date, verification code, QR code to `/verify/<code>/`.
- Model `MarksheetIssue(id, student_id, semester, code UNIQUE, payload_hash CHAR(64), issued_at, revoked BOOLEAN)`. `code` is random and unguessable (at least 12 characters). `payload_hash` is the SHA-256 of the canonical JSON of the marks printed on the sheet.
- `/verify/<code>/` returns: valid or revoked, semester, issue date, SGPA and the last 3 characters of the roll number. It does not return the name, marks or photo.
- Generate the PDF with a pure-Python library (ReportLab) unless the `documents` app already renders marksheets server-side to PDF; read `apps/documents/engine` first and reuse it if it can produce a PDF from a stored template. Do not add system packages.
- **Digital signature:** optional. If `MARKSHEET_SIGN_P12` and `MARKSHEET_SIGN_PASSWORD` are set in the environment, sign with pyHanko; otherwise do not claim the PDF is digitally signed and show "Verify at <url>" only. A self-signed certificate will show as untrusted in PDF readers; say so in the README.
- Rate limit downloads (`throttle_scope = "marksheet"`); audit-log each issue.

### 6.3 Tests
Student cannot download another student's marksheet or an unpublished semester; PDF endpoint returns `application/pdf` and contains the SGPA text; verification returns valid for a real code and 404 for a random one; revoked code shows revoked; changing a mark after issue changes the next payload hash but keeps the old issue verifiable; verify endpoint exposes no name or marks.

---

## 7. Student portal layout

Navigation: My results (tabulation, stats tab) | Fees | Queries | Feedback | Profile and marksheet. No "Change password" and no upload anywhere.
Every page shows the profile header (name, roll number, enrollment number, branch, photo) and the semester switcher where relevant.
Add Figma frames before coding: `S1 Results (tabulation)`, `S2 Fees`, `S3 Queries list and timeline`, `S4 Raise query modal`, `S5 Feedback`, `S6 Profile and marksheet`, and for teachers `T3 Queries inbox`, `T4 Analysis batch`. Use the tokens in `frontend/src/styles/tokens.css`; every page needs loading, empty, error and permission-denied states and must work at phone width (parents will use phones).

---

## 8. New settings keys (`apps/core/settings_registry.py`)

```
fees.allow_partial=true, fees.block_results=false
grading.component_min_percent={internal:..., external:..., practical:...}   # defaults equal today's rule
grading.total_min_percent=33
grading.backlog_counts_in_sgpa=true
queries.window_days=7, queries.reevaluation_fee_paise=0
copy_view.enabled=false, copy_view.days_available=3
auth.max_failed_logins=5
analysis.daily_cap_per_teacher=5
```

---

## 9. Seed data additions (`seed_demo`)

- Subjects with credits; papers with `component` (internal 30, external 70, and a practical paper of 50 for lab subjects); a grade scale with grade points.
- Two semesters of results per student (earlier semester published), a few backlog subjects, a few students with missing components.
- Fee demands for every student (some paid, some partly paid, some unpaid) and, for demo, `PAYMENT_GATEWAY=simulated`.
- `enrollment_no` for every student; photos not seeded (use initials avatar when `photo` is empty).
- A few `result_query` rows in each status with events and a proof, so the tracker and the teacher inbox are not empty.
- One teacher with `is_exam_cell=true`.
- Student logins: random passwords written to a git-ignored `demo_credentials.csv`; with `DEMO_MODE=true` use the fixed demo password and list the accounts in `DEMO_LOGINS.md`.

---

## 10. Task cards (one per agent session, in this order)

| ID | Task | Depends on | Done when |
|---|---|---|---|
| S01 | Student account policy (Section 1) | none | Tests in 1.3 pass; no change-password UI for students |
| S02 | Grading data model and compute: credits, components, grade points, SGPA/CGPA, backlog (4.1, 4.2) | none | Fixture test in 4.5 passes |
| S03 | Tabulation API and page with semester filter (4.3, 4.4) | S02 | Student sees all columns, SGPA/CGPA, backlog; own data only |
| S04 | Read fees and Razorpay code, resolve the enrolment question, `GatewayOrder`, student fees API and webhook (2.1 to 2.3) | S01 | Tests in 2.5 pass with mocked HTTP |
| S05 | Student fees page with Razorpay checkout (2.4) | S04 | Test-mode payment completes end to end on the dev server and the receipt shows |
| S06 | Query models, student endpoints, reviewer endpoints, resolve-with-marks (5.1 to 5.3) | S02, S03 | Tests in 5.7 pass |
| S07 | Student queries UI: modal, list, timeline (5.4) | S06, S03 | A query moves from Submitted to Resolved in the UI |
| S08 | Teacher queries inbox and actions (5.4) | S06 | Inbox filters, status change, resolve with marks work |
| S09 | Teacher-run analysis batches, release flow, class summary; remove student uploads (Section 3.1 to 3.3) | none | Tests in 3.5 pass with `FakeProvider` |
| S10 | Teacher analysis UI and student feedback page (3.4) | S09 | Teacher uploads for a class; student sees only released feedback |
| S11 | Profile fields, marksheet PDF, verification endpoint (Section 6) | S03 | Tests in 6.3 pass; PDF opens and QR verifies |
| S12 | Copy view grants (5.5) and optional AI triage (5.6) | S06, S09 | Copy grant expires; triage disabled when provider is disabled |
| S13 | Seed data (Section 9), Figma frames wired, final cleanup (remove leftovers such as the `notepad .env` line, unused code), update `DEMO_LOGINS.md` and `README.md` | all | Fresh-clone check: `seed_demo --reset`, tests, lint, build |

---

## 11. Risks the agent must keep in mind

- A student account without password change is shared with parents. Random passwords and the lock-out in Section 1 are the protection; never print passwords in logs.
- Payments: never trust the browser for amount or student; the webhook is the safety net; never log keys; keep test keys only in `.env`.
- Student photos and answer sheets are personal data: private storage, authenticated endpoints only, watermark on copy view, delete files when no longer needed.
- Do not call a PDF "digitally signed" unless it really carries a signature.
- The marks service is the only write path for marks, including query resolution.
