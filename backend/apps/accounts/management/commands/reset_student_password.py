from django.core.management.base import BaseCommand, CommandError

from apps.accounts.models import User
from apps.accounts.passwords import reset_student_password


class Command(BaseCommand):
    help = "Give a student a new random password and print it once."

    def add_arguments(self, parser):
        parser.add_argument("username")

    def handle(self, *args, username, **options):
        user = User.objects.filter(username=username).first()
        if user is None:
            raise CommandError(f"No user called {username}.")
        try:
            password = reset_student_password(user)
        except ValueError as exc:
            raise CommandError(str(exc)) from None
        self.stdout.write(f"New password for {username}: {password}")
