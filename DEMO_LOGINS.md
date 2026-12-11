# Demo logins (Sunrise Public School)

**Demo data only.** This is the fake school made by `python manage.py seed_demo --reset`. Its password is already public in the README, so it is safe to keep here.
**Never put a real school's usernames or passwords in this repository.**

- Password for every login below: `Sunrise@2026`
- Open the app and sign in with the username in the first column.
- Start it with `python manage.py runserver` (backend) and `npm run dev` (frontend), then open http://localhost:5173
- Re-running `seed_demo --reset` rebuilds this school and these logins.

## School office

| Username | Role | Name | Use it to |
|---|---|---|---|
| `sunrise.principal` | Principal | Meera Vyas | see everything, override fees, publish report cards |
| `sunrise.admin` | School Admin | Rajesh Purohit | upload students, school setup, parent logins, fees |
| `sunrise.accountant` | Accountant | Sunita Bhati | record and view fees only |

## Class teachers (10), one per section

Open **Class report cards** to see the whole class's marks, make report cards and write remarks. Each section has exactly one class teacher. Each of them also teaches a subject in three other classes (never their own), so **My classes** and **Exams & marks** work for them too.

| Username | Name | Class teacher of | Also teaches |
|---|---|---|---|
| `sunrise.aniljoshi` | Anil Joshi | 2-A | Computer (3A), Mathematics (4A), English (5A) |
| `sunrise.ashajain` | Asha Jain | 5-B | Hindi (1B), Computer (2B), Mathematics (3B) |
| `sunrise.deepakgehlot` | Deepak Gehlot | 5-A | English (1A), Science (2A), Hindi (3A) |
| `sunrise.kavitarathore` | Kavita Rathore | 2-B | English (3B), Science (4B), Hindi (5B) |
| `sunrise.maheshvyas` | Mahesh Vyas | 3-A | Mathematics (1A), Hindi (4A), Computer (5A) |
| `sunrise.neelamchoudhary` | Neelam Choudhary | 4-B | Mathematics (1B), English (2B), Computer (5B) |
| `sunrise.rameshbhati` | Ramesh Bhati | 1-A | Mathematics (2A), English (3A), Science (4A) |
| `sunrise.rekhapurohit` | Rekha Purohit | 3-B | Science (1B), Mathematics (4B), English (5B) |
| `sunrise.sunitasharma` | Sunita Sharma | 1-B | Science (2B), Hindi (3B), Computer (4B) |
| `sunrise.sureshmathur` | Suresh Mathur | 4-A | Hindi (1A), Computer (2A), Science (5A) |

## Subject teachers (5)

Open **Exams & marks** to enter marks for the sections listed. **My classes** shows what each one teaches.

| Username | Name | Subject | Sections |
|---|---|---|---|
| `sunrise.gopalsaini` | Gopal Saini | Mathematics | 2B, 3A, 5A, 5B |
| `sunrise.manjuparihar` | Manju Parihar | Hindi | 2A, 2B, 4B, 5A |
| `sunrise.pushpasoni` | Pushpa Soni | Computer | 1A, 1B, 3B, 4A |
| `sunrise.rajendrabishnoi` | Rajendra Bishnoi | English | 1B, 2A, 4A, 4B |
| `sunrise.vikramshekhawat` | Vikram Shekhawat | Science | 1A, 3A, 3B, 5B |

## Parents

There are no parent logins in the demo until you create them, and their passwords are random and shown only once. To get one: sign in as `sunrise.principal` (or `sunrise.admin`), open **Students**, press **Create parent logins**, and use the username and temporary password it shows (download the CSV). The parent sets a new password on first sign-in.

Students have no login of their own. They use their parent's.
