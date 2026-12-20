from datetime import timedelta

from django.db.models import Count
from django.utils import timezone

from apps.fitness.models import WorkoutSet
from apps.habits.models import DailyHabitCheck, Habit

from .models import Day, DayRoutineCheck, RoutineItem

STREAK_LOOKBACK_DAYS = 400


def compute_app_usage_streak(user, today=None):
    today = today or timezone.localdate()
    window_start = today - timedelta(days=STREAK_LOOKBACK_DAYS)

    morning_total = RoutineItem.objects.filter(user=user, timing=RoutineItem.MORNING, active=True).count()
    evening_total = RoutineItem.objects.filter(user=user, timing=RoutineItem.EVENING, active=True).count()
    active_routine_ids = set(RoutineItem.objects.filter(user=user, active=True).values_list("id", flat=True))
    daily_habit_total = Habit.objects.filter(user=user, frequency=Habit.DAILY, active=True).count()
    active_daily_habit_ids = set(
        Habit.objects.filter(user=user, frequency=Habit.DAILY, active=True).values_list("id", flat=True)
    )

    checked_by_date_timing = {}
    for row in (
        DayRoutineCheck.objects.filter(
            day__user=user,
            day__date__range=(window_start, today),
            checked=True,
            routine_item_id__in=active_routine_ids,
        )
        .values("day__date", "routine_item__timing")
        .annotate(n=Count("id"))
    ):
        checked_by_date_timing[(row["day__date"], row["routine_item__timing"])] = row["n"]

    journal_dates = set(
        Day.objects.filter(user=user, date__range=(window_start, today))
        .exclude(journal_text="")
        .values_list("date", flat=True)
    )

    checked_habits_by_date = {}
    for row in (
        DailyHabitCheck.objects.filter(
            day__user=user, day__date__range=(window_start, today), habit_id__in=active_daily_habit_ids
        )
        .values("day__date")
        .annotate(n=Count("id"))
    ):
        checked_habits_by_date[row["day__date"]] = row["n"]

    def day_qualifies(d):
        morning_unchecked = morning_total - checked_by_date_timing.get((d, RoutineItem.MORNING), 0)
        evening_unchecked = evening_total - checked_by_date_timing.get((d, RoutineItem.EVENING), 0)
        daily_unchecked = daily_habit_total - checked_habits_by_date.get(d, 0)
        return morning_unchecked <= 1 and evening_unchecked <= 1 and daily_unchecked <= 1 and d in journal_dates

    length = 0
    d = today - timedelta(days=1)
    while d >= window_start:
        if not day_qualifies(d):
            break
        length += 1
        d -= timedelta(days=1)

    return {"length": length, "today_secured": day_qualifies(today)}


STREAK_FREEZES_PER_WEEK = 2


def compute_sport_streak(user, today=None):
    """Number of workout days in the current, unbroken sport streak.

    Rest days act as streak freezes: up to STREAK_FREEZES_PER_WEEK per ISO
    week (Mon-Sun) neither count toward the streak nor reset it. The first
    rest day beyond that week's allowance ends the streak.

    Walks backward from yesterday; today is still pending (``today_secured``)
    and never uses up a freeze.
    """
    today = today or timezone.localdate()
    window_start = today - timedelta(days=STREAK_LOOKBACK_DAYS)

    workout_dates = set(
        WorkoutSet.objects.filter(user=user, day__date__range=(window_start, today))
        .values_list("day__date", flat=True)
        .distinct()
    )

    length = 0
    freezes_used = {}
    d = today - timedelta(days=1)
    while d >= window_start:
        if d in workout_dates:
            length += 1
        else:
            week_key = d.isocalendar()[:2]
            if freezes_used.get(week_key, 0) >= STREAK_FREEZES_PER_WEEK:
                break
            freezes_used[week_key] = freezes_used.get(week_key, 0) + 1
        d -= timedelta(days=1)

    return {"length": length, "today_secured": today in workout_dates}


def get_streak_context(user, today=None):
    return {
        "app_streak": compute_app_usage_streak(user, today),
        "sport_streak": compute_sport_streak(user, today),
    }
