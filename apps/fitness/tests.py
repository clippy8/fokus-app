import tempfile
from datetime import date, timedelta
from io import StringIO
from pathlib import Path

from django.contrib.auth.models import User
from django.core.management import CommandError, call_command
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from apps.dailydash.models import Day
from apps.dailydash.services import get_or_create_day
from apps.dailydash.streaks import compute_sport_streak
from apps.dokumente.models import Dokument

from .models import Exercise, ExerciseCategory, FoodLogEntry, WorkoutSet


class ExerciseTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="alice", password="pw")
        self.client.force_login(self.user)
        self.brust = ExerciseCategory.objects.get(code=ExerciseCategory.BRUST)
        self.trizeps = ExerciseCategory.objects.get(code=ExerciseCategory.TRIZEPS)

    def test_exercise_can_have_multiple_categories(self):
        exercise = Exercise.objects.create(user=self.user, name="Bankdrücken")
        exercise.categories.set([self.brust, self.trizeps])
        self.assertEqual(exercise.categories.count(), 2)

    def test_deactivate_keeps_exercise_and_history(self):
        exercise = Exercise.objects.create(user=self.user, name="Liegestütze")
        day = get_or_create_day(self.user, timezone.localdate())
        WorkoutSet.objects.create(user=self.user, exercise=exercise, day=day, set_number=1, reps=10)

        response = self.client.post(reverse("fitness:exercise-deactivate", kwargs={"pk": exercise.pk}))
        self.assertEqual(response.status_code, 302)
        exercise.refresh_from_db()
        self.assertFalse(exercise.active)
        self.assertTrue(WorkoutSet.objects.filter(exercise=exercise).exists())


class ExerciseHistoryTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="hist", password="pw")
        self.client.force_login(self.user)
        self.exercise = Exercise.objects.create(user=self.user, name="Beinpresse", is_global=True)
        self.url = reverse("fitness:exercise-history", kwargs={"pk": self.exercise.pk})
        self.today = timezone.localdate()

    def add_sets(self, date, sets, user=None):
        user = user or self.user
        day = get_or_create_day(user, date)
        for number, (reps, weight) in enumerate(sets, start=1):
            WorkoutSet.objects.create(
                user=user, exercise=self.exercise, day=day, set_number=number, reps=reps, weight_kg=weight
            )

    def test_volume_per_day_with_change(self):
        self.add_sets(self.today - timedelta(days=3), [(12, 40), (10, 40), (10, None)])
        self.add_sets(self.today, [(12, 50)] * 3)
        other = User.objects.create_user(username="other", password="pw")
        self.add_sets(self.today, [(99, 99)], user=other)

        response = self.client.get(self.url)
        newest, oldest = response.context["history"]["days"]
        self.assertEqual(newest["volume_kg"], 1800)
        self.assertEqual(newest["change"], 920)
        self.assertEqual([g["count"] for g in newest["groups"]], [3])
        self.assertEqual(oldest["volume_kg"], 880)
        self.assertEqual(len(oldest["groups"]), 3)
        self.assertIsNone(oldest["change"])
        self.assertTrue(newest["is_best"])
        self.assertEqual(oldest["percent_of_best"], 49)
        self.assertEqual(response.context["history"]["max_weight_kg"], 50)
        self.assertContains(response, "1.800 kg")
        self.assertContains(response, "+920 kg")

    def test_without_weight_compares_reps(self):
        self.add_sets(self.today, [(15, None), (12, None)])
        response = self.client.get(self.url)
        self.assertEqual(response.context["history"]["chart"][0]["value"], 27)
        self.assertContains(response, "27 Wdh.")

    def test_empty_history(self):
        self.assertContains(self.client.get(self.url), "Noch keine Sätze")


@override_settings(DEBUG=True)
class FitnessTestdatenCommandTests(TestCase):
    def test_delete_removes_only_created_rows(self):
        user = User.objects.create_user(username="demo", password="pw")
        exercise = Exercise.objects.create(user=user, name="Latzug")
        exercise.categories.add(ExerciseCategory.objects.get(code=ExerciseCategory.RUECKEN))
        # A real workout on a day that the test data would otherwise use, too.
        real_days = [get_or_create_day(user, timezone.localdate() - timedelta(days=n)) for n in range(1, 8)]
        real = [
            WorkoutSet.objects.create(user=user, exercise=exercise, day=day, set_number=1, reps=7)
            for day in real_days
        ]
        with tempfile.TemporaryDirectory() as folder, override_settings(BASE_DIR=Path(folder)):
            call_command("fitness_testdaten", "demo", stdout=StringIO())
            self.assertGreater(WorkoutSet.objects.count(), len(real))
            with self.assertRaises(CommandError):
                call_command("fitness_testdaten", "demo", stdout=StringIO())
            call_command("fitness_testdaten", "demo", "--loeschen", stdout=StringIO())
        self.assertCountEqual(WorkoutSet.objects.values_list("pk", flat=True), [s.pk for s in real])
        self.assertCountEqual(Day.objects.values_list("pk", flat=True), [d.pk for d in real_days])


class WorkoutSetTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="bob", password="pw")
        self.exercise = Exercise.objects.create(user=self.user, name="Latzug")
        self.day = get_or_create_day(self.user, timezone.localdate())

    def test_duplicate_set_number_rejected(self):
        WorkoutSet.objects.create(user=self.user, exercise=self.exercise, day=self.day, set_number=1, reps=10)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                WorkoutSet.objects.create(
                    user=self.user, exercise=self.exercise, day=self.day, set_number=1, reps=8
                )

    def test_bodyweight_exercise_allows_null_weight(self):
        workout_set = WorkoutSet.objects.create(
            user=self.user, exercise=self.exercise, day=self.day, set_number=1, reps=12, weight_kg=None
        )
        self.assertIsNone(workout_set.weight_kg)


class WorkoutDayViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="carol", password="pw")
        self.client.force_login(self.user)
        self.beine = ExerciseCategory.objects.get(code=ExerciseCategory.BEINE)
        self.brust = ExerciseCategory.objects.get(code=ExerciseCategory.BRUST)
        self.leg_press = Exercise.objects.create(user=self.user, name="Beinpresse", equipment_number="12")
        self.leg_press.categories.add(self.beine)
        self.bench = Exercise.objects.create(user=self.user, name="Bankdrücken", equipment_number="7")
        self.bench.categories.add(self.brust)
        self.today = timezone.localdate().isoformat()
        self.url = reverse("fitness:workout-day", kwargs={"date": self.today})

    def test_no_category_selected_shows_no_exercises(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Beinpresse")

    def test_category_filter_shows_matching_exercise_only(self):
        response = self.client.get(self.url, {"categories": [self.beine.id]})
        self.assertContains(response, "Beinpresse")
        self.assertNotContains(response, "Bankdrücken")

    def test_posting_sets_creates_workout_sets(self):
        data = {
            "categories": [str(self.beine.id)],
            "exercises": [str(self.leg_press.id)],
            f"ex{self.leg_press.id}-TOTAL_FORMS": "1",
            f"ex{self.leg_press.id}-INITIAL_FORMS": "0",
            f"ex{self.leg_press.id}-MIN_NUM_FORMS": "0",
            f"ex{self.leg_press.id}-MAX_NUM_FORMS": "1000",
            f"ex{self.leg_press.id}-0-reps": "10",
            f"ex{self.leg_press.id}-0-weight_kg": "50",
        }
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 302)
        day = get_or_create_day(self.user, timezone.localdate())
        workout_set = WorkoutSet.objects.get(user=self.user, exercise=self.leg_press, day=day)
        self.assertEqual(workout_set.set_number, 1)
        self.assertEqual(workout_set.reps, 10)

        # a second POST adds another set without clobbering the first
        data[f"ex{self.leg_press.id}-0-weight_kg"] = "55"
        data[f"ex{self.leg_press.id}-0-reps"] = "9"
        data[f"ex{self.leg_press.id}-TOTAL_FORMS"] = "1"
        self.client.post(self.url, data)
        self.assertEqual(WorkoutSet.objects.filter(exercise=self.leg_press, day=day).count(), 2)

    def test_post_blocked_for_old_day(self):
        old_date = (timezone.localdate() - timedelta(days=3)).isoformat()
        url = reverse("fitness:workout-day", kwargs={"date": old_date})
        data = {
            "categories": [str(self.beine.id)],
            "exercises": [str(self.leg_press.id)],
            f"ex{self.leg_press.id}-TOTAL_FORMS": "1",
            f"ex{self.leg_press.id}-INITIAL_FORMS": "0",
            f"ex{self.leg_press.id}-MIN_NUM_FORMS": "0",
            f"ex{self.leg_press.id}-MAX_NUM_FORMS": "1000",
            f"ex{self.leg_press.id}-0-reps": "10",
            f"ex{self.leg_press.id}-0-weight_kg": "50",
        }
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(WorkoutSet.objects.filter(user=self.user, exercise=self.leg_press).exists())

    def test_group_delete_blocked_for_old_day(self):
        old_date = timezone.localdate() - timedelta(days=3)
        day = get_or_create_day(self.user, old_date)
        workout_set = WorkoutSet.objects.create(user=self.user, exercise=self.leg_press, day=day, set_number=1, reps=10)
        response = self.client.post(
            reverse("fitness:workout-group-delete", kwargs={"date": old_date.isoformat(), "exercise_id": self.leg_press.id})
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(WorkoutSet.objects.filter(pk=workout_set.pk).exists())

    def test_group_delete_allowed_for_yesterday(self):
        yesterday = timezone.localdate() - timedelta(days=1)
        day = get_or_create_day(self.user, yesterday)
        workout_set = WorkoutSet.objects.create(user=self.user, exercise=self.leg_press, day=day, set_number=1, reps=10)
        response = self.client.post(
            reverse("fitness:workout-group-delete", kwargs={"date": yesterday.isoformat(), "exercise_id": self.leg_press.id})
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(WorkoutSet.objects.filter(pk=workout_set.pk).exists())


class SportStreakTests(TestCase):
    """
    today = Wed 2026-11-25 (ISO week 48). Walking backward from yesterday:
    Tue 11-24 (w48), Mon 11-23 (w48), Sun 11-22 (w47), Sat 11-21 (w47), Fri 11-20 (w47), ...
    so each scenario below crosses exactly one ISO-week boundary (w48 -> w47) within a few days.
    """

    def setUp(self):
        self.user = User.objects.create_user(username="grace", password="pw")
        self.exercise = Exercise.objects.create(user=self.user, name="Kniebeuge")
        self.today = date(2026, 11, 25)

    def _log_workout(self, d):
        day = get_or_create_day(self.user, d)
        WorkoutSet.objects.create(user=self.user, exercise=self.exercise, day=day, set_number=1, reps=5)

    def test_no_activity_ever_gives_zero_streak(self):
        # A rest-day "Joker" only protects an otherwise-active streak - with zero workout
        # history at all there is nothing to protect, so the streak must be 0, not a phantom
        # value from unused weekly allowances.
        result = compute_sport_streak(self.user, today=self.today)
        self.assertEqual(result["length"], 0)
        self.assertFalse(result["today_secured"])

    def test_stale_old_activity_does_not_create_phantom_streak(self):
        # A single workout 60 days ago is far too stale to anchor any Joker for the days
        # right before "today" - the streak must read 0, not quietly resurrect itself.
        self._log_workout(self.today - timedelta(days=60))
        result = compute_sport_streak(self.user, today=self.today)
        self.assertEqual(result["length"], 0)

    def test_rest_days_keep_streak_alive_without_counting(self):
        # Only Sun 11-22 (w47) has a workout; Mon/Tue (w48) are rest days. They keep the
        # streak alive but must not inflate it: one workout means a streak of 1, not 3.
        self._log_workout(self.today - timedelta(days=3))
        result = compute_sport_streak(self.user, today=self.today)
        self.assertEqual(result["length"], 1)

    def test_consecutive_workout_days_across_week_boundary(self):
        # Tue, Mon (w48) are real workouts. Mon is the user's first-ever workout, so the walk
        # stops there instead of spending w47's jokers on days before any activity existed.
        self._log_workout(self.today - timedelta(days=1))
        self._log_workout(self.today - timedelta(days=2))
        result = compute_sport_streak(self.user, today=self.today)
        self.assertEqual(result["length"], 2)

    def test_today_secured_reflects_workout_set_today(self):
        self._log_workout(self.today)
        result = compute_sport_streak(self.user, today=self.today)
        self.assertTrue(result["today_secured"])

    def test_today_not_required_for_confirmed_length(self):
        self._log_workout(self.today - timedelta(days=1))
        self._log_workout(self.today - timedelta(days=2))
        self._log_workout(self.today - timedelta(days=3))
        result = compute_sport_streak(self.user, today=self.today)
        # Tue, Mon, Sun are real workouts; Sun is the first-ever one, so the streak ends there.
        self.assertEqual(result["length"], 3)
        self.assertFalse(result["today_secured"])


class RecipeAndFoodLogTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="dave", password="pw")
        self.client.force_login(self.user)
        self.today = timezone.localdate().isoformat()

    def test_food_entry_independent_of_recipe_values(self):
        recipe = Dokument.objects.create(
            user=self.user,
            type=Dokument.REZEPT,
            title="Shake",
            calories_kcal_per_100g=200,
            protein_g_per_100g="30.0",
        )
        response = self.client.post(
            reverse("fitness:food-entry-add", kwargs={"date": self.today}),
            {"name": "Protein Shake", "recipe": recipe.pk, "amount_g": 500, "calories_kcal": 250, "protein_g": "35.0"},
        )
        self.assertEqual(response.status_code, 302)
        entry = FoodLogEntry.objects.get(user=self.user, name="Protein Shake")
        self.assertEqual(entry.amount_g, 500)
        self.assertEqual(entry.calories_kcal, 250)
        self.assertEqual(recipe.calories_kcal_per_100g, 200)

    def test_food_day_totals_ignore_none_entries(self):
        day = get_or_create_day(self.user, timezone.localdate())
        FoodLogEntry.objects.create(user=self.user, day=day, name="A", calories_kcal=300, protein_g="20.0")
        FoodLogEntry.objects.create(user=self.user, day=day, name="B", calories_kcal=150, protein_g="10.0")
        FoodLogEntry.objects.create(user=self.user, day=day, name="C", calories_kcal=None, protein_g="5.0")

        response = self.client.get(reverse("fitness:food-day", kwargs={"date": self.today}))
        self.assertEqual(response.context["totals"]["total_calories"], 450)
        self.assertEqual(float(response.context["totals"]["total_protein"]), 35.0)

    def test_food_entry_delete(self):
        day = get_or_create_day(self.user, timezone.localdate())
        entry = FoodLogEntry.objects.create(user=self.user, day=day, name="Snack", calories_kcal=100)
        response = self.client.post(reverse("fitness:food-entry-delete", kwargs={"pk": entry.pk}))
        self.assertEqual(response.status_code, 302)
        self.assertFalse(FoodLogEntry.objects.filter(pk=entry.pk).exists())


class FitnessApiTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="eve", password="pw")
        self.other_user = User.objects.create_user(username="frank", password="pw")
        self.client.force_authenticate(user=self.user)

    def test_unauthenticated_request_rejected(self):
        self.client.force_authenticate(user=None)
        response = self.client.get("/api/v1/exercises/")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_user_only_sees_own_exercises(self):
        Exercise.objects.create(user=self.other_user, name="Fremde Übung")
        Exercise.objects.create(user=self.user, name="Eigene Übung")
        response = self.client.get("/api/v1/exercises/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        names = [e["name"] for e in response.data]
        self.assertEqual(names, ["Eigene Übung"])

    def test_exercise_create_and_retrieve(self):
        response = self.client.post("/api/v1/exercises/", {"name": "Latzug"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        exercise_id = response.data["id"]
        response = self.client.get(f"/api/v1/exercises/{exercise_id}/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["name"], "Latzug")
