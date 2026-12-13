from django.db import migrations, models

REMOVED = ("admin", "accountant", "class_teacher", "subject_teacher", "parent")


def deactivate_removed_roles(apps, schema_editor):
    """Accounts are kept, not deleted, so their history stays attributable."""
    User = apps.get_model("accounts", "User")
    User.objects.filter(role__in=REMOVED).update(is_active=False)


class Migration(migrations.Migration):

    dependencies = [("accounts", "0007_alter_user_role")]

    operations = [
        migrations.AlterField(
            model_name="user",
            name="role",
            field=models.CharField(
                blank=True,
                choices=[("principal", "Principal"), ("teacher", "Teacher"), ("student", "Student")],
                max_length=20,
            ),
        ),
        migrations.RunPython(deactivate_removed_roles, migrations.RunPython.noop),
    ]
