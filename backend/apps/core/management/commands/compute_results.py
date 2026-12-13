"""python manage.py compute_results <term id> [--department CSE]"""

from django.core.management.base import BaseCommand, CommandError

from apps.academics.models import Term
from apps.reports.services.compute import compute_results
from apps.schools.models import Department


class Command(BaseCommand):
    help = "Compute results, ranks, statistics and feedback for one term."

    def add_arguments(self, parser):
        parser.add_argument("term_id", type=int)
        parser.add_argument("--department", help="Department code; default is every department.")

    def handle(self, *args, term_id, department, **options):
        term = Term.objects.filter(pk=term_id).first()
        if term is None:
            raise CommandError(f"No term with id {term_id}.")
        department_id = None
        if department:
            found = Department.objects.filter(school=term.school_id, code__iexact=department).first()
            if found is None:
                raise CommandError(f"No department '{department}'.")
            department_id = found.pk
        count = compute_results(term_id, department_id=department_id)
        self.stdout.write(self.style.SUCCESS(f"Computed {count} results for {term}."))
