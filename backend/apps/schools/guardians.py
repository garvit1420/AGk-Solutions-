"""Creating student logins from the student records.

Each new login gets a random password, shown once to the person who created it.
The login is also linked to its student through a GuardianLink, which is what
the fee screens read.
"""

from django.contrib.auth import get_user_model

from django.utils.text import slugify

from apps.accounts.constants import Role
from apps.accounts.passwords import random_password

from .models import Enrolment, GuardianLink, Student

User = get_user_model()

# Hashing a password is deliberately slow, so one request makes a bounded number
# of logins. The summary says how many are left; run it again for the rest.
MAX_LOGINS_PER_RUN = 100

# --- Student logins ---------------------------------------------------------
# A student signs in as themselves: the username is "<school>.<student name>"
# with a random password that only the office can reset. The login is linked to
# its student record (Student.user) and, for the fee screens, by GuardianLink.


def _students_without_login(school):
    with_login = GuardianLink.objects.filter(school=school, user__role=Role.STUDENT).values(
        "student_id"
    )
    return Student.objects.filter(school=school, is_active=True, user__isnull=True).exclude(
        id__in=with_login
    )


def student_summary(school):
    active = Student.objects.filter(school=school, is_active=True)
    waiting = _students_without_login(school).count()
    return {
        "students": active.count(),
        "linked": active.count() - waiting,
        "waiting_for_login": waiting,
        "no_phone": 0,
        "per_run": MAX_LOGINS_PER_RUN,
    }


def _free_username(school, student):
    """The student's name, made unique: Aarav Sharma, then Aarav Sharma + admission no."""
    for candidate in (student.full_name, f"{student.full_name} {student.admission_number}"):
        short = slugify(candidate)
        if short and not User.objects.filter(username=f"{school.code}.{short}").exists():
            return candidate
    return None


def create_student_logins(school):
    """Returns ``{username, password, guardian, phone, children, is_new}`` rows.

    ``guardian`` holds the student's name and ``phone`` their roll number.
    """
    logins = []
    batch = _students_without_login(school).order_by("first_name", "last_name", "id")
    roll_of = dict(
        Enrolment.objects.filter(
            school=school, academic_year__is_current=True, status=Enrolment.Status.ACTIVE
        ).values_list("student_id", "roll_number")
    )
    for student in batch[:MAX_LOGINS_PER_RUN]:
        name = _free_username(school, student)
        if name is None:
            continue  # a name with no usable letters or digits
        roll = roll_of.get(student.id)
        password = random_password()
        user = User.objects.create_staff_user(
            school=school,
            role=Role.STUDENT,
            short_username=name,
            password=password,
            first_name=student.first_name[:150],
            last_name=student.last_name[:150],
        )
        student.user = user
        student.save(update_fields=["user"])
        GuardianLink.objects.get_or_create(school=school, user=user, student=student)
        logins.append(
            {
                "username": user.username,
                "password": password,
                "guardian": student.full_name,
                "phone": str(roll) if roll else "-",
                "children": [student.full_name],
                "is_new": True,
            }
        )
    return logins
