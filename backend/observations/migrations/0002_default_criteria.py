"""The standard checklist (owner, 2026-11-29: «Tayyor mezonlar») — the
administration may change it later in the panel."""

from django.db import migrations

DEFAULT = [
    "Dars maqsadi aniq qo'yilgan va o'quvchilarga yetkazilgan",
    "Dars tuzilmasi mantiqiy, bosqichlar izchil",
    "O'quvchilarning faolligi va ishtiroki",
    "Metodika va interfaol usullar",
    "Vaqtdan unumli foydalanish",
    "Jihozlar, tajriba va ko'rgazmalilik",
    "Baholash va qayta aloqa",
    "Darsni yakunlash va xulosa",
]


def seed(apps, schema_editor):
    Criterion = apps.get_model('observations', 'Criterion')
    if not Criterion.objects.exists():
        Criterion.objects.bulk_create([Criterion(text=t, order=i) for i, t in enumerate(DEFAULT)])


class Migration(migrations.Migration):
    dependencies = [('observations', '0001_initial')]

    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
