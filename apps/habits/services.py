from apps.dailydash.services import get_or_create_day

from .models import DailyHabitCheck, Habit, WeeklyHabitCheck


def get_habit_tracker_context(user, date):
    iso_year, iso_week, _ = date.isocalendar()
    day = get_or_create_day(user, date)

    habits = Habit.objects.filter(user=user, active=True)
    daily_habits = []
    weekly_habits = []
    for habit in habits:
        if habit.frequency == Habit.DAILY:
            checked = DailyHabitCheck.objects.filter(habit=habit, day=day).exists()
            daily_habits.append({"habit": habit, "checked": checked})
        else:
            checked = WeeklyHabitCheck.objects.filter(habit=habit, iso_year=iso_year, iso_week=iso_week).exists()
            weekly_habits.append({"habit": habit, "checked": checked})

    return {
        "daily_habits": daily_habits,
        "weekly_habits": weekly_habits,
        "today": date.isoformat(),
        "iso_year": iso_year,
        "iso_week": iso_week,
    }
