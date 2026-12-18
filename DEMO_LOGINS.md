# Demo logins

**Demo data only.** These are the logins in the current demo database: one college, Sunrise Institute of Technology, with three branches (CSE, ECE, Civil) and semesters 1 to 4. The password is public, so never use it for a real college, and never put real usernames or passwords in this repository.

`python manage.py seed_demo --reset` does **not** recreate this data. The sample workbooks in `backend/fixtures/demo_data/` still have the old structure, and `--reset` would replace the current data with it.

Password for every login below: `Sunrise@2026`.

## Principal

| Username | Name | Use it to |
|---|---|---|
| `sunrise.principal` | Meera Vyas | assign teachers, run the discrepancy check, compute and publish results |

## Teachers

The subjects below are the Even Semester (2026-27), the current academic year. A teacher's papers list shows the current year only. The principal can change these on the Teaching assignments page.

| Username | Name | Semester 2 | Semester 4 |
|---|---|---|---|
| `teacher.cse1` | Ramesh Bhati (exam cell) | none | Computer Networks |
| `teacher.cse2` | Sunita Sharma | Data Structures, Digital Logic, Discrete Mathematics | none |
| `teacher.cse3` | Anil Joshi | none | Database Systems |
| `teacher.ece1` | Kavita Rathore | Network Theory | Control Systems |
| `teacher.ece2` | Mahesh Vyas | Electronic Devices | Analog Communication |
| `teacher.ece3` | Rekha Purohit | Signals and Systems | Microprocessors |
| `teacher.ce1` | Suresh Mathur | Surveying | Fluid Mechanics |
| `teacher.ce2` | Neelam Choudhary | Strength of Materials | Structural Analysis |
| `teacher.ce3` | Deepak Gehlot | Building Materials | Geotechnical Engineering |

## Students

360 logins: `student.cse001` to `student.cse120`, `student.ece001` to `student.ece120`, `student.ce001` to `student.ce120` (`ce` is Civil). In each branch 001 to 060 are in semester 2 and 061 to 120 in semester 4.

The demo turns on `result.show_unpublished_to_students`, so students see results before they are published.

## AI feedback

Feedback for Data Structures, Midterm 1. `teacher.cse2` must release it first (My subjects, the paper, AI analysis); then each student sees their own on the Feedback page.

| Username | Name | Roll | Test sheet |
|---|---|---|---|
| `student.cse001` | Aadhya Tak | 1 | strong answers |
| `student.cse002` | Aarav Saini | 2 | correct but very short |
| `student.cse003` | Ananya Choudhary | 3 | wrong concepts |
| `student.cse004` | Anika Mathur | 4 | question 2 not attempted |
| `student.cse005` | Anika Mehta | 5 | weak |

## What to try

| Login | Where | What is there |
|---|---|---|
| `student.cse001` | My results, Profile and marksheet | published semester 1 (pass), semester 2 not published yet |
| `student.cse001` | Queries | a submitted discrepancy query |
| `student.cse002` | My results, Queries | a backlog, a query under review and a profile correction |
| `student.cse003` | My results | an incomplete semester 1 |
| `student.ce001`, `ce002`, `ce003` | Fees | paid, part paid, unpaid (the pattern repeats every three rolls) |
| `teacher.cse1` | Queries, Student photos | the exam-cell view of all queries |

Odd Semester (2025-26) results (semesters 1 and 3) are published. Even Semester (2026-27) results (semesters 2 and 4) are drafts.

Some uploaded files (query proofs, a scanned answer sheet) are not in this copy of the data, so opening them fails.
