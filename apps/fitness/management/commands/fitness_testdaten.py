import json
import random
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.dailydash.models import Day
from apps.fitness.models import Exercise, ExerciseCategory, PlannedSet, WorkoutSet

WEEKS = 12

# Wochentag (Mo = 0) -> trainierte Kategorien
SPLIT = {
    0: {ExerciseCategory.BRUST, ExerciseCategory.SCHULTER, ExerciseCategory.TRIZEPS},
    2: {ExerciseCategory.RUECKEN, ExerciseCategory.BIZEPS},
    4: {ExerciseCategory.BEINE, ExerciseCategory.BAUCH},
}
START_WEIGHT = {
    ExerciseCategory.BEINE: 40,
    ExerciseCategory.BRUST: 25,
    ExerciseCategory.RUECKEN: 35,
    ExerciseCategory.SCHULTER: 20,
    ExerciseCategory.BAUCH: 20,
    ExerciseCategory.TRIZEPS: 20,
    ExerciseCategory.BIZEPS: 10,
}
BODYWEIGHT = {"Liegestütze"}


class Command(BaseCommand):
    help = "Legt Trainings-Testdaten an (nur Entwicklung) oder löscht genau diese wieder."

    def add_arguments(self, parser):
        parser.add_argument("username")
        parser.add_argument("--loeschen", action="store_true", help="Die angelegten Testdaten wieder entfernen")

    def handle(self, *args, username, loeschen, **options):
        if not settings.DEBUG:
            raise CommandError("Testdaten gibt es nur mit den Entwicklungs-Einstellungen (DEBUG).")
        user = User.objects.filter(username=username).first()
        if user is None:
            raise CommandError(f"Kein Nutzer '{username}'.")
        # Merkt sich die angelegten Zeilen, damit beim Löschen nie echte Einträge betroffen sind.
        self.manifest = settings.BASE_DIR / "data" / f"fitness-testdaten-{user.pk}.json"
        if loeschen:
            self.delete(user)
        else:
            self.create(user)

    def create(self, user):
        if self.manifest.exists():
            raise CommandError("Testdaten sind schon angelegt. Erst mit --loeschen entfernen.")
        rng = random.Random(7)
        today = timezone.localdate()
        exercises = list(Exercise.objects.filter(user=user, active=True).prefetch_related("categories"))
        codes = {e.pk: {c.code for c in e.categories.all()} for e in exercises}
        set_ids, day_ids = [], []

        with transaction.atomic():
            for offset in range(WEEKS * 7, 0, -1):
                date = today - timedelta(days=offset)
                trained = [e for e in exercises if codes[e.pk] & SPLIT.get(date.weekday(), set())]
                if not trained or rng.random() < 0.08:  # ab und zu fällt ein Training aus
                    continue
                day, created = Day.objects.get_or_create(user=user, date=date)
                if created:
                    day_ids.append(day.pk)
                week = WEEKS - 1 - (offset - 1) // 7
                for exercise in trained:
                    if WorkoutSet.objects.filter(user=user, exercise=exercise, day=day).exists():
                        continue
                    for number, (reps, weight) in enumerate(self.sets(rng, user, exercise, codes, week), start=1):
                        workout_set = WorkoutSet.objects.create(
                            user=user, exercise=exercise, day=day, set_number=number, reps=reps, weight_kg=weight
                        )
                        set_ids.append(workout_set.pk)
            self.manifest.parent.mkdir(exist_ok=True)
            self.manifest.write_text(json.dumps({"sets": set_ids, "days": day_ids}))
        self.stdout.write(f"{len(set_ids)} Sätze angelegt, {len(day_ids)} neue Tage.")

    def sets(self, rng, user, exercise, codes, week):
        if exercise.name in BODYWEIGHT:
            return [(max(5, 10 + week - 2 * i + rng.randint(-1, 1)), None) for i in range(3)]
        planned = PlannedSet.objects.filter(user=user, exercise=exercise, weight_kg__isnull=False).first()
        start = planned.weight_kg if planned else max(START_WEIGHT.get(c, 0) for c in codes[exercise.pk])
        step = Decimal("2.5") if start >= 15 else Decimal("1")
        # Alle drei Wochen mehr Gewicht; direkt danach schafft man weniger Wiederholungen.
        weight = Decimal(start) + step * (week // 3)
        reps = 10 + week % 3
        if rng.random() < 0.12:  # schwächerer Tag
            weight -= step
        result = [(reps, weight)] * 3
        if rng.random() < 0.4:
            result[2] = (reps - 2, weight)
        return result

    def delete(self, user):
        if not self.manifest.exists():
            raise CommandError("Keine angelegten Testdaten gefunden.")
        ids = json.loads(self.manifest.read_text())
        with transaction.atomic():
            sets = WorkoutSet.objects.filter(user=user, pk__in=ids["sets"])
            count = sets.count()
            sets.delete()
            # Tage, in die inzwischen etwas Echtes eingetragen wurde, bleiben stehen.
            for day in Day.objects.filter(user=user, pk__in=ids["days"], journal_text=""):
                if not any(
                    rel.related_model._base_manager.filter(**{rel.field.name: day}).exists()
                    for rel in Day._meta.related_objects
                ):
                    day.delete()
        self.manifest.unlink()
        self.stdout.write(f"{count} Test-Sätze gelöscht.")
