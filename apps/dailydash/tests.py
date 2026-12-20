from datetime import date, timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.fitness.models import Exercise, WorkoutSet
from apps.habits.models import DailyHabitCheck, Habit

from .models import Day, DayRoutineCheck, RoutineItem
from .services import get_or_create_day, is_day_editable
from .streaks import compute_app_usage_streak, compute_sport_streak


class GetOrCreateDayTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="alice", password="pw")
        self.today = timezone.localdate()

    def test_idempotent(self):
        day1 = get_or_create_day(self.user, self.today)
        day2 = get_or_create_day(self.user, self.today)
        self.assertEqual(day1.pk, day2.pk)
        self.assertEqual(Day.objects.filter(user=self.user, date=self.today).count(), 1)

    def test_new_routine_item_not_added_retroactively_to_past_day(self):
        past_date = self.today - timedelta(days=10)
        day = get_or_create_day(self.user, past_date)
        self.assertEqual(day.routine_checks.count(), 0)

        RoutineItem.objects.create(user=self.user, name="Liegestütze", timing=RoutineItem.MORNING)

        day_again = get_or_create_day(self.user, past_date)
        self.assertEqual(day_again.routine_checks.count(), 0)

    def test_routine_item_added_for_today_and_future(self):
        RoutineItem.objects.create(user=self.user, name="Wasser trinken", timing=RoutineItem.MORNING)
        day = get_or_create_day(self.user, self.today)
        self.assertEqual(day.routine_checks.count(), 1)


class DashboardViewTests(TestCase):
    def setUp(self):
        self.today = timezone.localdate()

    def test_requires_login(self):
        response = self.client.get(reverse("dailydash:today"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response.url)

    def test_toggle_flips_checked_state(self):
        user = User.objects.create_user(username="bob", password="pw")
        self.client.force_login(user)
        day = get_or_create_day(user, self.today)
        item = RoutineItem.objects.create(user=user, name="Test", timing=RoutineItem.MORNING)
        check = DayRoutineCheck.objects.create(day=day, routine_item=item)
        response = self.client.post(
            reverse("dailydash:routine-check-toggle", kwargs={"date": self.today.isoformat(), "check_id": check.pk})
        )
        self.assertEqual(response.status_code, 200)
        check.refresh_from_db()
        self.assertTrue(check.checked)

    def test_toggle_blocked_for_old_day(self):
        user = User.objects.create_user(username="carla", password="pw")
        self.client.force_login(user)
        old_date = self.today - timedelta(days=3)
        day = get_or_create_day(user, old_date)
        item = RoutineItem.objects.create(user=user, name="Test", timing=RoutineItem.MORNING)
        check = DayRoutineCheck.objects.create(day=day, routine_item=item)
        response = self.client.post(
            reverse("dailydash:routine-check-toggle", kwargs={"date": old_date.isoformat(), "check_id": check.pk})
        )
        self.assertEqual(response.status_code, 403)
        check.refresh_from_db()
        self.assertFalse(check.checked)

    def test_toggle_allowed_for_yesterday(self):
        user = User.objects.create_user(username="dana", password="pw")
        self.client.force_login(user)
        yesterday = self.today - timedelta(days=1)
        day = get_or_create_day(user, yesterday)
        item = RoutineItem.objects.create(user=user, name="Test", timing=RoutineItem.MORNING)
        check = DayRoutineCheck.objects.create(day=day, routine_item=item)
        response = self.client.post(
            reverse("dailydash:routine-check-toggle", kwargs={"date": yesterday.isoformat(), "check_id": check.pk})
        )
        self.assertEqual(response.status_code, 200)
        check.refresh_from_db()
        self.assertTrue(check.checked)

    def test_save_journal_blocked_for_old_day(self):
        user = User.objects.create_user(username="erin", password="pw")
        self.client.force_login(user)
        old_date = self.today - timedelta(days=5)
        day = get_or_create_day(user, old_date)
        response = self.client.post(
            reverse("dailydash:journal-save", kwargs={"date": old_date.isoformat()}),
            {"journal_text": "nachträglich gerettet"},
        )
        self.assertEqual(response.status_code, 403)
        day.refresh_from_db()
        self.assertEqual(day.journal_text, "")

    def test_journal_autosave_trigger_sits_on_textarea(self):
        # Regression: with hx-trigger="... changed ..." on the <form>, htmx
        # compared form.value (always undefined) and never sent the request.
        import re

        user = User.objects.create_user(username="fritz", password="pw")
        self.client.force_login(user)
        html = self.client.get(reverse("dailydash:day-detail", kwargs={"date": self.today.isoformat()})).content.decode()
        textarea = re.search(r'<textarea name="journal_text"[^>]*>', html).group(0)
        self.assertIn("hx-post=", textarea)
        self.assertIn("hx-trigger=", textarea)
        form = re.search(r'<form class="dash-journal"[^>]*>', html).group(0)
        self.assertNotIn("hx-trigger", form)

    def test_save_journal_persists_text(self):
        user = User.objects.create_user(username="greta", password="pw")
        self.client.force_login(user)
        day = get_or_create_day(user, self.today)
        response = self.client.post(
            reverse("dailydash:journal-save", kwargs={"date": self.today.isoformat()}),
            {"journal_text": "Guter Tag"},
        )
        self.assertEqual(response.status_code, 200)
        day.refresh_from_db()
        self.assertEqual(day.journal_text, "Guter Tag")


class IsDayEditableTests(TestCase):
    def setUp(self):
        self.today = timezone.localdate()

    def test_today_editable(self):
        self.assertTrue(is_day_editable(self.today))

    def test_yesterday_editable(self):
        self.assertTrue(is_day_editable(self.today - timedelta(days=1)))

    def test_two_days_ago_not_editable(self):
        self.assertFalse(is_day_editable(self.today - timedelta(days=2)))


class AppUsageStreakTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="finn", password="pw")
        self.today = timezone.localdate()
        self.morning = RoutineItem.objects.create(user=self.user, name="M1", timing=RoutineItem.MORNING)
        self.evening = RoutineItem.objects.create(user=self.user, name="E1", timing=RoutineItem.EVENING)
        self.habit = Habit.objects.create(user=self.user, name="H1", frequency=Habit.DAILY)

    def _make_qualifying_day(self, date):
        day = get_or_create_day(self.user, date)
        day.journal_text = "Tagebucheintrag"
        day.save()
        DayRoutineCheck.objects.update_or_create(
            day=day, routine_item=self.morning, defaults={"checked": True}
        )
        DayRoutineCheck.objects.update_or_create(
            day=day, routine_item=self.evening, defaults={"checked": True}
        )
        DailyHabitCheck.objects.get_or_create(day=day, habit=self.habit)
        return day

    def test_consecutive_qualifying_days_counted(self):
        for i in range(1, 4):
            self._make_qualifying_day(self.today - timedelta(days=i))
        result = compute_app_usage_streak(self.user, today=self.today)
        self.assertEqual(result["length"], 3)
        self.assertFalse(result["today_secured"])

    def test_empty_journal_breaks_streak(self):
        self._make_qualifying_day(self.today - timedelta(days=1))
        day = self._make_qualifying_day(self.today - timedelta(days=2))
        day.journal_text = ""
        day.save()
        self._make_qualifying_day(self.today - timedelta(days=3))
        result = compute_app_usage_streak(self.user, today=self.today)
        self.assertEqual(result["length"], 1)

    def test_one_unchecked_routine_item_tolerated(self):
        date = self.today - timedelta(days=1)
        day = self._make_qualifying_day(date)
        DayRoutineCheck.objects.filter(day=day, routine_item=self.morning).update(checked=False)
        result = compute_app_usage_streak(self.user, today=self.today)
        self.assertEqual(result["length"], 1)

    def test_two_unchecked_routine_items_breaks_streak(self):
        date = self.today - timedelta(days=1)
        day = self._make_qualifying_day(date)
        RoutineItem.objects.create(user=self.user, name="M2", timing=RoutineItem.MORNING)
        DayRoutineCheck.objects.filter(day=day, routine_item=self.morning).update(checked=False)
        result = compute_app_usage_streak(self.user, today=self.today)
        self.assertEqual(result["length"], 0)

    def test_no_active_items_treated_as_satisfied(self):
        self.morning.delete()
        self.evening.delete()
        self.habit.delete()
        date = self.today - timedelta(days=1)
        day = get_or_create_day(self.user, date)
        day.journal_text = "Nur Tagebuch"
        day.save()
        result = compute_app_usage_streak(self.user, today=self.today)
        self.assertEqual(result["length"], 1)

    def test_weekly_habit_ignored(self):
        date = self.today - timedelta(days=1)
        self._make_qualifying_day(date)
        Habit.objects.create(user=self.user, name="Weekly", frequency=Habit.WEEKLY)
        result = compute_app_usage_streak(self.user, today=self.today)
        self.assertEqual(result["length"], 1)

    def test_today_in_progress_does_not_count_but_is_tracked_separately(self):
        self._make_qualifying_day(self.today - timedelta(days=1))
        self._make_qualifying_day(self.today)
        result = compute_app_usage_streak(self.user, today=self.today)
        self.assertEqual(result["length"], 1)
        self.assertTrue(result["today_secured"])


class SportStreakTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="alice", password="pw")
        self.today = timezone.localdate()
        self.exercise = Exercise.objects.create(user=self.user, name="Liegestütze")

    def _log_workout(self, date):
        day = get_or_create_day(self.user, date)
        WorkoutSet.objects.create(user=self.user, exercise=self.exercise, day=day, set_number=1, reps=10)

    # Fixed dates so week boundaries are deterministic: 2026-12-23 is a Wednesday.
    WED = date(2026, 12, 23)

    def streak(self, today):
        return compute_sport_streak(self.user, today=today)

    def test_no_workouts_means_no_streak(self):
        self.assertEqual(self.streak(self.WED)["length"], 0)

    def test_first_ever_workout_today_does_not_backdate_streak(self):
        self._log_workout(self.WED)
        result = self.streak(self.WED)
        self.assertEqual(result["length"], 0)
        self.assertTrue(result["today_secured"])

    def test_consecutive_workouts_count(self):
        for offset in (1, 2, 3):
            self._log_workout(self.WED - timedelta(days=offset))
        self.assertEqual(self.streak(self.WED)["length"], 3)

    def test_rest_day_between_workouts_keeps_streak_but_does_not_count(self):
        self._log_workout(self.WED - timedelta(days=3))
        self._log_workout(self.WED - timedelta(days=1))
        self.assertEqual(self.streak(self.WED)["length"], 2)

    def test_rest_days_after_last_workout_do_not_grow_the_streak(self):
        # Last workout on Sunday; Mon + Tue resting. Previously this showed 3.
        self._log_workout(self.WED - timedelta(days=3))
        self.assertEqual(self.streak(self.WED)["length"], 1)

    def test_last_workout_more_than_four_days_ago_resets_streak(self):
        # Today Sun 2026-12-20, last workout Wed 12-16 after a run of training days.
        # Sat + Fri use this week's two freezes, Thu would be a third one -> reset.
        for d in (13, 14, 15, 16):
            self._log_workout(date(2026, 12, d))
        self.assertEqual(self.streak(date(2026, 12, 20))["length"], 0)

    def test_freezes_are_per_week_not_per_run(self):
        # Workout Fri 12-18. Today Tue 12-22: Mon uses one freeze of the new week,
        # Sun + Sat the two freezes of the old week. The streak survives with 1.
        self._log_workout(date(2026, 12, 18))
        self.assertEqual(self.streak(date(2026, 12, 22))["length"], 1)

    def test_freeze_does_not_count_toward_streak(self):
        # Mon, Tue, Thu trained; Wed is a freeze. Streak = 3 training days.
        for d in (14, 15, 17):
            self._log_workout(date(2026, 12, d))
        self.assertEqual(self.streak(date(2026, 12, 18))["length"], 3)

    def test_weekly_rest_quota(self):
        # Week of Mon 2026-12-14: rest Mon, Wed, Fri (3 rest days, never 2 in a row).
        for d in (15, 17, 19, 20):
            self._log_workout(date(2026, 12, d))
        # Today Mon 21. Walking back: Sun 20 + Sat 19 trained, Fri 18 rest (1), Thu 17 trained,
        # Wed 16 rest (2), Tue 15 trained, Mon 14 rest -> third rest day that week, streak breaks.
        self.assertEqual(self.streak(date(2026, 12, 21))["length"], 4)

    def test_long_inactivity_gives_no_streak(self):
        for offset in range(10, 20):
            self._log_workout(self.WED - timedelta(days=offset))
        self.assertEqual(self.streak(self.WED)["length"], 0)


class DayJournalAPITests(TestCase):
    def setUp(self):
        from rest_framework.test import APIClient

        self.user = User.objects.create_user(username="jana", password="pw")
        self.api = APIClient()
        self.api.force_authenticate(user=self.user)
        self.today = timezone.localdate()

    def url(self, d):
        return f"/api/v1/days/{d.isoformat()}/"

    def test_patch_today_saves_journal(self):
        get_or_create_day(self.user, self.today)
        response = self.api.patch(self.url(self.today), {"journal_text": "Diktiert"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["journal_text"], "Diktiert")
        self.assertEqual(Day.objects.get(user=self.user, date=self.today).journal_text, "Diktiert")

    def test_patch_yesterday_creates_missing_day(self):
        yesterday = self.today - timedelta(days=1)
        response = self.api.patch(self.url(yesterday), {"journal_text": "Nachgetragen"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Day.objects.get(user=self.user, date=yesterday).journal_text, "Nachgetragen")

    def test_patch_old_day_forbidden(self):
        old = self.today - timedelta(days=3)
        get_or_create_day(self.user, old)
        response = self.api.patch(self.url(old), {"journal_text": "zu spät"}, format="json")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(Day.objects.get(user=self.user, date=old).journal_text, "")

    def test_patch_future_day_forbidden(self):
        response = self.api.patch(self.url(self.today + timedelta(days=1)), {"journal_text": "x"}, format="json")
        self.assertEqual(response.status_code, 403)

    def test_patch_cannot_change_date(self):
        day = get_or_create_day(self.user, self.today)
        other = self.today - timedelta(days=10)
        response = self.api.patch(self.url(self.today), {"date": other.isoformat(), "journal_text": "a"}, format="json")
        self.assertEqual(response.status_code, 200)
        day.refresh_from_db()
        self.assertEqual(day.date, self.today)

    def test_get_other_users_day_404(self):
        other = User.objects.create_user(username="otto", password="pw")
        get_or_create_day(other, self.today)
        self.assertEqual(self.api.get(self.url(self.today)).status_code, 404)
