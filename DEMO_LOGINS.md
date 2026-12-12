# Demo logins

**Demo data only**, made by `python manage.py seed_demo --reset`. The password is public, so never use it for a real college, and never put real usernames or passwords in this repository.

Password for every login below: `Sunrise@2026`

## Principal

| Username | Name | Use it to |
|---|---|---|
| `sunrise.principal` | Meera Vyas | run the discrepancy check, compute and publish results |

No admin or superuser is seeded. Create one with `python manage.py createsuperuser`.

## Teachers

Each teaches both sections (A and B) of the subjects listed.

| Username | Name | Semester 3 | Semester 5 |
|---|---|---|---|
| `teacher.cse1` | Ramesh Bhati | Data Structures | Computer Networks |
| `teacher.cse2` | Sunita Sharma | Digital Logic | Operating Systems |
| `teacher.cse3` | Anil Joshi | Discrete Mathematics | Database Systems |
| `teacher.ece1` | Kavita Rathore | Network Theory | Control Systems |
| `teacher.ece2` | Mahesh Vyas | Electronic Devices | Analog Communication |
| `teacher.ece3` | Rekha Purohit | Signals and Systems | Microprocessors |
| `teacher.me1` | Suresh Mathur | Engineering Mechanics | Fluid Machinery |
| `teacher.me2` | Neelam Choudhary | Thermodynamics | Heat Transfer |
| `teacher.me3` | Deepak Gehlot | Material Science | Machine Design |

## Students

360 logins: `student.cse001` to `student.cse120`, `student.ece001` to `student.ece120`, `student.me001` to `student.me120`. In each department 001 to 060 are in semester 3 and 061 to 120 in semester 5.

The demo turns on `result.show_unpublished_to_students`, so students see results before they are published.
