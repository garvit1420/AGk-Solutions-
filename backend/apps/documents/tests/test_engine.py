"""The generation engine on plain data: no database, no Django."""

from datetime import date
from decimal import Decimal

from django.test import SimpleTestCase

from apps.documents.engine import ComputedField, PipelineSpec, Relationship, SourceTable, run_pipeline
from apps.documents.engine.keys import normalise_key
from apps.documents.engine.model import Column
from apps.documents.engine.review import Evidence, Finding

BANDS = [(Decimal("91"), "A1"), (Decimal("81"), "A2"), (Decimal("71"), "B1"), (Decimal("61"), "B2"),
         (Decimal("33"), "D"), (Decimal("0"), "E")]


def table(sid, name, labels, rows):
    keys = [lbl.lower().replace(" ", "") for lbl in labels]
    records = [{"_row": i + 2, **dict(zip(keys, r))} for i, r in enumerate(rows)]
    return SourceTable(sid, name, [Column(k, lbl) for k, lbl in zip(keys, labels)], records)


def text(eid, bind=None, role="variable", required=True, **extra):
    return {"id": eid, "type": "text", "name": eid, "role": role, "bind": bind, "required": required,
            "x": 0, "y": 0, "w": 10, "h": 5, **extra}


def spec(sources, template, relationships=(), computed=(), primary="1", **kw):
    return PipelineSpec(
        sources={s.id: s for s in sources}, primary=primary, relationships=list(relationships),
        computed=list(computed), template={"page": {"width": 54, "height": 85.6}, "elements": template},
        grade_bands=BANDS, pass_percent=Decimal("33"), today=date(2026, 12, 12), **kw,
    )


STUDENTS = table("1", "Student Records", ["Roll Number", "Name"],
                 [[101, "Aarav Sharma"], [102, "Diya Verma"], [103, "Kabir Singh"]])
# Different column names, different order, roll numbers stored as text.
EXTRA = table("2", "Student Details", ["Registration No", "Branch", "Semester"],
              [["103", "Mechanical", "7"], ["101", "Computer Science", "7"], ["102", "Civil", "5"]])
LINK = Relationship("r1", "1", "rollnumber", "2", "registrationno")


class IdCardScenarioTests(SimpleTestCase):
    template = [text("name", "1.name"), text("roll", "1.rollnumber", prefix="Roll: "), text("branch", "2.branch"),
                text("sem", "2.semester"), {"id": "inst", "type": "text", "role": "static", "text": "Sunrise"}]

    def test_one_document_per_student_with_values_matched_by_relationship_not_row_order(self):
        result = run_pipeline(spec([STUDENTS, EXTRA], self.template, [LINK]))
        self.assertTrue(result.generated)
        self.assertEqual(result.summary()["total"], 3)
        self.assertEqual(result.summary()["ready"], 3)
        by_name = {d.values["name"]["text"]: d for d in result.drafts}
        self.assertEqual(by_name["Aarav Sharma"].values["branch"]["text"], "Computer Science")
        self.assertEqual(by_name["Kabir Singh"].values["branch"]["text"], "Mechanical")
        self.assertEqual(by_name["Diya Verma"].values["roll"]["text"], "Roll: 102")
        # Provenance points at the exact row of the second file.
        self.assertEqual(by_name["Aarav Sharma"].attributes["2.branch"]["provenance"][0]["row"], 3)
        self.assertNotIn("inst", by_name["Aarav Sharma"].values)  # static content comes from the template

    def test_without_a_relationship_the_second_source_is_never_matched_by_position(self):
        result = run_pipeline(spec([STUDENTS, EXTRA], self.template, []))
        self.assertFalse(result.can_generate)
        self.assertTrue(any("not connected to the primary source" in i.message for i in result.config_issues))

    def test_missing_related_record_makes_the_document_incomplete(self):
        extra = table("2", "Student Details", ["Registration No", "Branch", "Semester"],
                      [["101", "Computer Science", "7"], ["102", "Civil", "5"], ["999", "Unknown", "1"]])
        result = run_pipeline(spec([STUDENTS, extra], self.template, [LINK]))
        kabir = next(d for d in result.drafts if d.values["name"]["text"] == "Kabir Singh")
        self.assertEqual(kabir.status, "incomplete")
        self.assertEqual(kabir.values["branch"]["text"], "")
        self.assertTrue(any(i.code == "link_missing" for i in kabir.issues))
        self.assertEqual(result.unmatched[0]["rows"], [4])  # the 999 row matched nobody

    def test_duplicate_and_missing_identifiers_block_their_documents(self):
        students = table("1", "Student Records", ["Roll Number", "Name"],
                         [[101, "Aarav"], [101, "Aarav again"], [None, "No roll"], [102, "Diya"]])
        result = run_pipeline(spec([students, EXTRA], self.template, [LINK]))
        statuses = [d.status for d in result.drafts]
        self.assertEqual(statuses, ["blocked", "blocked", "blocked", "ready"])
        self.assertIn("identity_duplicate", [i.code for i in result.drafts[0].issues])
        self.assertIn("identity_missing", [i.code for i in result.drafts[2].issues])
        # A shared identifier makes the linked record's owner unclear: nothing is attached.
        self.assertEqual(result.drafts[0].values["branch"]["text"], "")
        self.assertEqual(result.drafts[0].links["2"]["status"], "unreachable")
        self.assertTrue(result.drafts[3].values["branch"]["text"])

    def test_ambiguous_match_is_not_resolved_arbitrarily(self):
        extra = table("2", "Student Details", ["Registration No", "Branch", "Semester"],
                      [["101", "Computer Science", "7"], ["101", "Electrical", "7"], ["102", "Civil", "5"],
                       ["103", "Mechanical", "7"]])
        result = run_pipeline(spec([STUDENTS, extra], self.template, [LINK]))
        aarav = result.drafts[0]
        self.assertEqual(aarav.status, "blocked")
        self.assertEqual(aarav.values["branch"]["text"], "")
        self.assertEqual(aarav.values["branch"]["status"], "ambiguous")

    def test_unmapped_required_field_stops_generation(self):
        template = self.template + [text("photo", None)]
        result = run_pipeline(spec([STUDENTS, EXTRA], template, [LINK]))
        self.assertFalse(result.generated)
        self.assertTrue(any(i.code == "unbound" and i.element == "photo" for i in result.config_issues))
        self.assertEqual(result.completeness["bound"], 4)
        self.assertEqual(result.completeness["total"], 5)

    def test_optional_unmapped_field_is_only_a_warning(self):
        template = self.template + [text("motto", None, required=False)]
        result = run_pipeline(spec([STUDENTS, EXTRA], template, [LINK]))
        self.assertTrue(result.generated)
        # Reported once, as a design warning, rather than on every document.
        self.assertTrue(any(i.code == "unbound" and i.severity == "warning" for i in result.config_issues))
        self.assertEqual(result.drafts[0].status, "ready")
        self.assertEqual(result.drafts[0].values["motto"]["status"], "unbound")

    def test_binding_to_a_removed_column_is_reported(self):
        template = [text("name", "1.fullname")]
        result = run_pipeline(spec([STUDENTS], template))
        self.assertFalse(result.can_generate)
        self.assertIn("no longer exists", result.config_issues[0].message)

    def test_merge_tokens_and_system_values(self):
        template = [text("line", None, tokens={"Name": "1.name", "Roll": "1.rollnumber"},
                         text="{{Name}} ({{Roll}})"), text("serial", "sys.serial")]
        result = run_pipeline(spec([STUDENTS], template))
        self.assertEqual(result.drafts[1].values["line"]["text"], "Diya Verma (102)")
        self.assertEqual(result.drafts[1].values["serial"]["text"], "2")


class ResultScenarioTests(SimpleTestCase):
    students = table("1", "Students", ["Roll", "Name"], [[1, "Aarav"], [2, "Diya"], [3, "Kabir"]])
    maths = table("2", "Mathematics Marks", ["Student ID", "Obtained Marks"], [[3, 40], [1, 95], [2, "AB"]])
    vision = table("3", "Computer Vision Marks", ["Registration Number", "Score"], [["2", 70], ["1", 88]])
    rels = [Relationship("r1", "1", "roll", "2", "studentid"), Relationship("r2", "1", "roll", "3", "registrationnumber")]
    computed = [
        ComputedField("total", "Total", "sum", ["2.obtainedmarks", "3.score"]),
        ComputedField("pct", "Percentage", "percent", ["calc.total"], {"max": 200}),
        ComputedField("grade", "Grade", "grade", ["calc.pct"]),
        ComputedField("result", "Result", "result", ["2.obtainedmarks", "3.score"], {"max": 100}),
        ComputedField("rank", "Rank", "rank", ["calc.total"]),
    ]
    template = [text("name", "1.name"), text("maths", "2.obtainedmarks"), text("cv", "3.score"),
                text("total", "calc.total", role="computed"), text("pct", "calc.pct", role="computed", suffix="%"),
                text("grade", "calc.grade", role="computed"), text("result", "calc.result", role="computed"),
                text("rank", "calc.rank", role="computed")]

    def run_results(self):
        return run_pipeline(spec([self.students, self.maths, self.vision], self.template, self.rels, self.computed))

    def test_subject_marks_from_separate_sources_are_combined_and_computed(self):
        aarav = self.run_results().drafts[0]
        self.assertEqual(aarav.status, "ready")
        self.assertEqual(aarav.values["total"]["text"], "183")
        self.assertEqual(aarav.values["pct"]["text"], "91.5%")
        self.assertEqual(aarav.values["grade"]["text"], "A1")
        self.assertEqual(aarav.values["result"]["text"], "PASS")
        self.assertEqual(aarav.values["rank"]["text"], "1")

    def test_absent_counts_as_zero_like_the_school_result_computation(self):
        diya = self.run_results().drafts[1]
        self.assertEqual(diya.values["total"]["text"], "70")
        self.assertEqual(diya.values["result"]["text"], "FAIL")

    def test_missing_subject_marks_leave_the_total_uncomputed(self):
        kabir = self.run_results().drafts[2]  # no Computer Vision record
        self.assertEqual(kabir.status, "incomplete")
        self.assertEqual(kabir.values["total"]["text"], "")
        self.assertEqual(kabir.values["grade"]["status"], "unresolved")
        self.assertEqual(kabir.values["rank"]["status"], "unresolved")

    def test_collection_source_fills_a_repeating_table_and_sums(self):
        long = table("4", "All Marks", ["Roll", "Subject", "Marks"],
                     [[1, "Maths", 90], [2, "Maths", 60], [1, "Science", 80], [1, "English", 70]])
        rel = Relationship("r1", "1", "roll", "4", "roll", cardinality="many")
        tbl = {"id": "marks", "type": "table", "role": "repeating", "x": 0, "y": 0, "w": 10, "h": 10,
               "table": {"mode": "repeat", "collection": {"source": "4", "scope": "related"},
                         "columns": [{"id": "a", "bind": "subject"}, {"id": "b", "bind": "marks"}]}}
        computed = [ComputedField("total", "Total", "sum", ["4.marks"]),
                    ComputedField("n", "Subjects", "count", [], {"source": "4"})]
        result = run_pipeline(spec([self.students, long], [tbl, text("t", "calc.total", role="computed"),
                                                           text("n", "calc.n", role="computed")], [rel], computed))
        aarav, diya, kabir = result.drafts
        self.assertEqual(aarav.values["marks"]["rows"], [["Maths", "90"], ["Science", "80"], ["English", "70"]])
        self.assertEqual(aarav.values["t"]["text"], "240")
        self.assertEqual(aarav.values["n"]["text"], "3")
        self.assertEqual(diya.values["t"]["text"], "60")
        self.assertEqual(kabir.values["marks"]["rows"], [])
        self.assertEqual(kabir.values["t"]["status"], "unresolved")


class KeyTests(SimpleTestCase):
    def test_normalized_treats_number_formats_alike(self):
        self.assertEqual(normalise_key(101), normalise_key("101"))
        self.assertEqual(normalise_key(101.0), normalise_key(" 101.0 "))
        self.assertNotEqual(normalise_key("0101"), normalise_key("101"))
        self.assertEqual(normalise_key("Aarav  SHARMA"), normalise_key("aarav sharma"))

    def test_loose_ignores_punctuation_and_leading_zeros(self):
        self.assertEqual(normalise_key("CS-0101", "loose"), normalise_key("cs 101", "loose"))
        self.assertIsNone(normalise_key("   ", "loose"))

    def test_exact_keeps_case(self):
        self.assertNotEqual(normalise_key("Ab", "exact"), normalise_key("ab", "exact"))


class ReviewHookTests(SimpleTestCase):
    template = [text("name", "1.name"), text("branch", "2.branch")]

    def test_without_reviewers_the_review_is_reported_as_not_connected(self):
        result = run_pipeline(spec([STUDENTS, EXTRA], self.template, [LINK]))
        self.assertEqual(result.review.state, "not_connected")
        self.assertEqual(result.drafts[0].status, "ready")

    def test_reviewer_receives_linked_records_and_its_findings_mark_documents(self):
        seen = {}

        class Reviewer:
            name = "test-engine"

            def review(self, context):
                seen["records"] = context.objects[0].records
                return [Finding("name_conflict", "blocker", "Names differ", object_index=2,
                                evidence=[Evidence("1", 3, "name", "Diya Verma")])]

        result = run_pipeline(spec([STUDENTS, EXTRA], self.template, [LINK]), [Reviewer()])
        self.assertEqual(result.review.state, "completed")
        self.assertEqual(seen["records"]["2"]["branch"], "Computer Science")
        self.assertEqual(result.drafts[1].status, "blocked")
        self.assertEqual(result.drafts[1].findings[0].engine, "test-engine")

    def test_a_failing_reviewer_is_not_reported_as_a_clean_review(self):
        class Broken:
            name = "broken"

            def review(self, context):
                raise RuntimeError("boom")

        with self.assertLogs("apps.documents", "ERROR"):
            result = run_pipeline(spec([STUDENTS, EXTRA], self.template, [LINK]), [Broken()])
        self.assertEqual(result.review.state, "failed")
