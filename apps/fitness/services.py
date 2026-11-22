from django.db.models import Sum

from apps.dailydash.services import get_or_create_day

from .models import FoodLogEntry, WorkoutSet


def get_food_day_context(user, date):
    day = get_or_create_day(user, date)
    entries = FoodLogEntry.objects.filter(user=user, day=day).select_related("recipe")
    totals = entries.aggregate(total_calories=Sum("calories_kcal"), total_protein=Sum("protein_g"))
    return {"day": day, "entries": entries, "totals": totals}


def get_workout_day_summary(user, date):
    day = get_or_create_day(user, date)
    counts = {}
    order = []
    for workout_set in (
        WorkoutSet.objects.filter(user=user, day=day)
        .select_related("exercise")
        .order_by("exercise__name", "set_number")
    ):
        name = workout_set.exercise.name
        if name not in counts:
            counts[name] = 0
            order.append(name)
        counts[name] += 1
    return [f"{name} ({counts[name]}x)" for name in order]
