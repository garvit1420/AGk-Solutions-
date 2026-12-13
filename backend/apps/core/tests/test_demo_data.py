"""The demo college comes from workbooks, so another folder gives another college."""

import io
import shutil
import tempfile
from pathlib import Path

from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings
from openpyxl import load_workbook

from apps.accounts.models import User
from apps.core.management.commands.seed_demo import DEFAULT_DATA_DIR
from apps.core.models import SchoolSetting
from apps.core.settings_registry import college_name
from apps.documents.starter_templates import context_for, starter_template
from apps.schools.models import ClassLevel, Department, School

TMP = Path(tempfile.mkdtemp(prefix="agk-demo-data-"))


def edit(folder, filename, sheet, change):
    """Rewrites every data row of one sheet; ``change`` returning None drops it."""
    book = load_workbook(folder / filename)
    rows = [list(r) for r in book[sheet].iter_rows(values_only=True)]
    header = rows[0]
    book[sheet].delete_rows(2, len(rows))
    for row in rows[1:]:
        changed = change(dict(zip(header, row)))
        if changed is not None:
            book[sheet].append([changed[column] for column in header])
    book.save(folder / filename)


@override_settings(MEDIA_ROOT=TMP / "media", PRIVATE_MEDIA_ROOT=TMP / "private", DEMO_MODE=True,
                   DEMO_PASSWORD="another-Pass-123")
class DemoDataTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP, ignore_errors=True)

    def folder(self):
        target = Path(tempfile.mkdtemp(dir=TMP))
        shutil.copytree(DEFAULT_DATA_DIR, target, dirs_exist_ok=True)
        return target

    def seed(self, folder, **options):
        call_command("seed_demo", data_dir=str(folder), stdout=io.StringIO(), **options)

    def test_another_folder_builds_another_college(self):
        folder = self.folder()
        renamed = {"code": "northfield", "name": "Northfield Institute", "board": "other", "city": "Pune"}
        edit(folder, "college.xlsx", "college", lambda r: {**r, "value": renamed.get(r["field"], r["value"])})
        edit(folder, "college.xlsx", "settings", lambda r: r)
        book = load_workbook(folder / "college.xlsx")
        book["settings"].append(["college.term_label", '"Trimester"'])
        book.save(folder / "college.xlsx")
        edit(folder, "departments_subjects.xlsx", "departments",
             lambda r: {**r, "name": "Robotics"} if r["code"] == "ME" else r)
        edit(folder, "marks.xlsx", "planted_errors", lambda r: None)
        self.seed(folder, per_section=4)

        school = School.objects.get()
        self.assertEqual((school.code, college_name(school)), ("northfield", "Northfield Institute"))
        self.assertTrue(Department.objects.filter(name="Robotics").exists())
        self.assertTrue(ClassLevel.objects.filter(name="Trimester 3").exists())
        self.assertTrue(User.objects.get(username="student.cse001").check_password("another-Pass-123"))
        card = str(starter_template("id-portrait", context_for(school)))
        self.assertIn("Northfield Institute", card)
        self.assertIn("2026-27", card)
        self.assertNotIn("Sunrise", card)
        self.assertNotIn("{", starter_template("admit-a5", context_for(school))["elements"][2]["text"])

        SchoolSetting.objects.create(school=school, key="college.display_name", value="NIT Pune")
        self.assertEqual(college_name(school), "NIT Pune")

    def test_a_bad_row_names_its_place_and_saves_nothing(self):
        folder = self.folder()
        edit(folder, "students.xlsx", "students",
             lambda r: {**r, "department": "XX"} if r["username"] == "student.cse002" else r)
        with self.assertRaisesMessage(CommandError, "students.xlsx, sheet 'students', row 3: unknown department 'XX'"):
            self.seed(folder)
        self.assertFalse(School.objects.exists())
        self.assertFalse(User.objects.exists())

    def test_a_missing_workbook_or_folder_is_explained(self):
        folder = self.folder()
        (folder / "fees.xlsx").unlink()
        with self.assertRaisesMessage(CommandError, "fees.xlsx is missing"):
            self.seed(folder)
        with self.assertRaisesMessage(CommandError, "is not a folder"):
            self.seed(folder / "nowhere")
