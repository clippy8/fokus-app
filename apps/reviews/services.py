from collections import defaultdict
from datetime import timedelta

from django.utils import timezone

from apps.dailydash.models import Day
from apps.dokumente.models import Dokument
from apps.fitness.models import FoodLogEntry, WorkoutSet
from apps.goals.models import Jahresziel, Meilenstein, Projekt
from apps.goals.services import build_timeline_context
from apps.habits.models import DailyHabitCheck, Habit, WeeklyHabitCheck

from .isoweek_utils import previous_iso_week, week_date_range
from .models import WeeklyReview

WEEKDAY_ABBR = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]


def get_or_create_review(user, iso_year, iso_week):
    review, _ = WeeklyReview.objects.get_or_create(user=user, iso_year=iso_year, iso_week=iso_week)
    return review


def get_or_create_current_review(user):
    iso_year, iso_week, _ = timezone.localdate().isocalendar()
    return get_or_create_review(user, iso_year, iso_week), iso_year, iso_week


def get_current_week_top_priority(user, date):
    iso_year, iso_week, _ = date.isocalendar()
    review = (
        WeeklyReview.objects.filter(user=user, iso_year=iso_year, iso_week=iso_week)
        .select_related("weekly_goal_projekt")
        .first()
    )
    return review.weekly_goal_projekt if review else None


def aggregate_week_data(user, iso_year, iso_week, review):
    start, end = week_date_range(iso_year, iso_week)
    days = Day.objects.filter(user=user, date__range=(start, end))

    week_days = [start + timedelta(days=i) for i in range(7)]
    week_day_labels = [f"{WEEKDAY_ABBR[i]} {d.strftime('%d.%m.')}" for i, d in enumerate(week_days)]

    daily_summary = []
    for habit in Habit.objects.filter(user=user, frequency=Habit.DAILY):
        checked_dates = set(
            DailyHabitCheck.objects.filter(habit=habit, day__in=days).values_list("day__date", flat=True)
        )
        daily_summary.append({"habit": habit, "checks": [d in checked_dates for d in week_days]})

    weekly_summary = []
    for habit in Habit.objects.filter(user=user, frequency=Habit.WEEKLY):
        checked = WeeklyHabitCheck.objects.filter(habit=habit, iso_year=iso_year, iso_week=iso_week).exists()
        weekly_summary.append({"habit": habit, "checked": checked})

    notizen = Dokument.objects.filter(user=user, type=Dokument.NOTIZ, archiviert=False)

    confirmed_jahresziel_ids = set(review.confirmed_jahresziele.values_list("id", flat=True))
    confirmed_meilenstein_ids = set(review.confirmed_meilensteine.values_list("id", flat=True))
    confirmed_projekt_ids = set(review.confirmed_projekte.values_list("id", flat=True))

    jahresziele_rows = [
        {"obj": z, "confirmed": z.id in confirmed_jahresziel_ids}
        for z in Jahresziel.objects.filter(user=user, archived=False)
    ]
    meilensteine_rows = [
        {"obj": m, "confirmed": m.id in confirmed_meilenstein_ids}
        for m in Meilenstein.objects.filter(jahresziel__user=user, jahresziel__archived=False).select_related(
            "jahresziel"
        )
    ]
    projekte_rows = [
        {"obj": p, "confirmed": p.id in confirmed_projekt_ids}
        for p in Projekt.objects.filter(meilenstein__jahresziel__user=user)
        .exclude(status=Projekt.ABANDONED)
        .select_related("meilenstein", "meilenstein__jahresziel")
        .order_by("end_date", "id")
    ]

    prev_year, prev_week = previous_iso_week(iso_year, iso_week)
    last_week_review = WeeklyReview.objects.filter(user=user, iso_year=prev_year, iso_week=prev_week).first()

    active_projekte_for_goal = (
        Projekt.objects.filter(meilenstein__jahresziel__user=user)
        .exclude(status__in=[Projekt.COMPLETED, Projekt.ABANDONED])
        .select_related("meilenstein", "meilenstein__jahresziel")
        .order_by("title")
    )

    food_by_date = defaultdict(list)
    for entry in FoodLogEntry.objects.filter(user=user, day__in=days).select_related("day").order_by("day__date", "created_at"):
        food_by_date[entry.day.date].append(entry.name)

    workout_counts_by_date = defaultdict(dict)
    workout_order_by_date = defaultdict(list)
    for workout_set in (
        WorkoutSet.objects.filter(user=user, day__in=days)
        .select_related("day", "exercise")
        .order_by("day__date", "exercise__name", "set_number")
    ):
        d = workout_set.day.date
        name = workout_set.exercise.name
        if name not in workout_counts_by_date[d]:
            workout_counts_by_date[d][name] = 0
            workout_order_by_date[d].append(name)
        workout_counts_by_date[d][name] += 1

    fitness_week = {
        "food": [food_by_date.get(d, []) for d in week_days],
        "workout": [
            [f"{name} ({workout_counts_by_date[d][name]}x)" for name in workout_order_by_date.get(d, [])]
            for d in week_days
        ],
    }

    return {
        "week_start": start,
        "week_end": end,
        "week_day_labels": week_day_labels,
        "daily_summary": daily_summary,
        "weekly_summary": weekly_summary,
        "fitness_week": fitness_week,
        "notizen": notizen,
        "jahresziele_rows": jahresziele_rows,
        "meilensteine_rows": meilensteine_rows,
        "projekte_rows": projekte_rows,
        "timeline": build_timeline_context(user),
        "prev_iso_year": prev_year,
        "prev_iso_week": prev_week,
        "last_week_review": last_week_review,
        "active_projekte_for_goal": active_projekte_for_goal,
    }
