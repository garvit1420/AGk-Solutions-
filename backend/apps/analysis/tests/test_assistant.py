"""The student study assistant: privacy, isolation, limits and fallback."""

from decimal import Decimal
from unittest import mock

from django.db import connection
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITransactionTestCase

from apps.analysis.assistant.chat import FAILED_TAG, RULE_TAG
from apps.analysis.assistant.context import build_student_study_context
from apps.analysis.llm import provider as providers
from apps.analysis.llm.provider import FakeProvider, ProviderError
from apps.analysis.models import StudentWeakness, StudyAnalysis, StudyChatMessage
from apps.core.models import SchoolSetting
from apps.exams.tests.college import build_college
from apps.reports.models import SubjectResult, TermResult
from apps.schools.models import Enrolment

CHAT = "/api/me/assistant/chat/"
MESSAGES = "/api/me/assistant/messages/"


@override_settings(AI_API_KEY="", AI_BASE_URL="")
class AssistantTests(APITransactionTestCase):
    """Transactional, because the chat view runs outside the request transaction."""

    def configure(self, **values):
        for key, value in values.items():
            SchoolSetting.objects.update_or_create(school=self.school, key=key, defaults={"value": value})

    def setUp(self):
        build_college(self)
        self.configure(**{"ai.provider": "ollama", "ai.model": "test-model"})
        self.asha, self.bina = self.students[0], self.students[1]
        self.asha.first_name, self.asha.last_name = "Zephyrine", "Quillfeather"
        self.asha.enrollment_no, self.asha.admission_number = "ENR-778899", "ADM-556677"
        self.asha.save()
        Enrolment.objects.filter(student=self.asha).update(roll_number=48213)

        self.result = TermResult.objects.create(
            school=self.school, academic_year=self.year, term=self.term,
            enrolment=Enrolment.objects.get(student=self.asha),
            status=TermResult.Status.PUBLISHED, published_at=timezone.now(),
            sgpa=Decimal("5"), cgpa=Decimal("5"),
        )
        for subject, marks, status, point in ((self.ds, 22, "backlog", 0), (self.dl, 81, "pass", 9)):
            SubjectResult.objects.create(
                school=self.school, term_result=self.result, subject=subject, marks_obtained=marks,
                marks_max=100, status=status, grade_point=point, credits=4,
            )

        self.fake = FakeProvider()
        patcher = mock.patch.object(providers, "get_provider", return_value=self.fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.login(self.asha)

    def login(self, student):
        self.client.force_authenticate(student.user)

    def ask(self, text="What should I study first?"):
        return self.client.post(CHAT, {"message": text}, format="json")

    def prompt(self):
        call = self.fake.calls[-1]
        return call["system"] + call["user"]

    def analysis(self, topic, status):
        return StudyAnalysis.objects.create(
            school=self.school, student=self.asha, subject=self.ds, status=status,
            teacher_note="Zephyrine, see me.",
            result_json={"improvement_areas": [{"topic": topic, "why": "w", "what_to_practice": "p"}]},
        )

    def test_chat_works_end_to_end_and_is_saved(self):
        response = self.ask()
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()["reply"]["content"], FakeProvider.DEFAULTS["AssistantReply"]["reply"])
        self.assertEqual((response.json()["remaining"], response.json()["ai_active"]), (14, True))
        listed = self.client.get(MESSAGES).json()
        self.assertEqual([m["role"] for m in listed["results"]], ["user", "assistant"])

    def test_the_model_is_asked_outside_any_transaction(self):
        seen = []
        self.fake.replies["AssistantReply"] = lambda user: (
            seen.append(connection.in_atomic_block) or {"reply": "ok"}
        )
        self.ask()
        self.assertEqual(seen, [False])

    def test_nothing_identifying_reaches_the_provider(self):
        StudentWeakness.objects.create(
            school=self.school, student=self.asha, subject=self.ds,
            topic="Quillfeather's trees", last_seen_at=timezone.now(),
        )
        self.analysis("Recursion for ENR-778899", StudyAnalysis.Status.RELEASED)
        self.ask("I am Zephyrine Quillfeather, roll 48213, enrolment ENR-778899, a@b.com, 9876543210.")
        self.ask("And now?")  # the first question is replayed as history
        for secret in ("Zephyrine", "Quillfeather", "48213", "ENR-778899", "ADM-556677",
                       "student.cse001", "a@b.com", "9876543210"):
            self.assertNotIn(secret, self.prompt())
        self.assertIn("Data Structures", self.prompt())

    def test_only_released_feedback_is_used(self):
        self.analysis("Hashing", StudyAnalysis.Status.DONE)
        self.assertEqual(build_student_study_context(self.asha)["released_feedback"], [])
        self.analysis("Heaps", StudyAnalysis.Status.RELEASED)
        StudentWeakness.objects.create(
            school=self.school, student=self.asha, subject=self.ds, topic="Graphs",
            last_seen_at=timezone.now(),
        )
        self.ask()
        self.assertIn("Heaps", self.prompt())
        self.assertIn("Graphs", self.prompt())
        self.assertNotIn("Hashing", self.prompt())

    def test_unpublished_results_are_left_out(self):
        TermResult.objects.filter(pk=self.result.pk).update(status=TermResult.Status.DRAFT)
        context = build_student_study_context(self.asha)
        self.assertEqual((context["semesters"], context["sgpa"]), ([], None))

    def test_one_student_cannot_read_or_clear_another(self):
        self.ask("Private question")
        self.login(self.bina)
        self.assertEqual(self.client.get(MESSAGES).json()["results"], [])
        self.assertEqual(self.client.delete(MESSAGES).status_code, 204)
        self.login(self.asha)
        self.assertEqual(self.client.get(MESSAGES).json()["results"][0]["content"], "Private question")

    def test_only_students_may_use_it(self):
        self.client.force_authenticate(self.teacher)
        self.assertEqual(self.client.get(MESSAGES).status_code, 403)
        self.assertEqual(self.ask().status_code, 403)

    def test_disabled_provider_gives_the_rule_based_summary(self):
        self.configure(**{"ai.provider": "disabled"})
        body = self.ask().json()
        self.assertFalse(body["ai_active"])
        text = body["reply"]["content"]
        self.assertTrue(text.startswith(RULE_TAG), text)
        self.assertLess(text.index("backlog in Data Structures"), text.index("Strengthen Digital Logic"))
        self.assertEqual(self.fake.calls, [])

    def test_a_failing_provider_falls_back(self):
        self.fake.replies["AssistantReply"] = ProviderError("down")
        response = self.ask()
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.json()["reply"]["content"].startswith(FAILED_TAG))

    def test_daily_limit_holds_even_after_clearing(self):
        self.configure(**{"ai.student_chat_daily_limit": 2})
        self.assertEqual([self.ask().status_code for _ in range(2)], [201, 201])
        self.assertEqual(self.ask().status_code, 429)
        self.client.delete(MESSAGES)
        listed = self.client.get(MESSAGES).json()
        self.assertEqual((listed["results"], listed["remaining"]), ([], 0))
        self.assertEqual(self.ask().status_code, 429)
        self.assertEqual(set(StudyChatMessage.objects.values_list("content", flat=True)), {""})

    def test_message_length_is_limited(self):
        self.assertEqual(self.ask("x" * 1001).status_code, 400)
        self.assertEqual(self.ask("").status_code, 400)
