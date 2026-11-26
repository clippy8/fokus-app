from collections import defaultdict
from datetime import timedelta

from django.db.models import Sum

from apps.dailydash.models import Day
from apps.dailydash.services import get_or_create_day

from .isoweek_utils import week_date_range
from .models import BodyMeasurement, FoodLogEntry, WorkoutSet

WEEKDAY_ABBR = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]


def get_food_day_context(user, date):
    day = get_or_create_day(user, date)
    entries = FoodLogEntry.objects.filter(user=user, day=day).select_related("recipe")
    totals = entries.aggregate(total_calories=Sum("calories_kcal"), total_protein=Sum("protein_g"))
    return {"day": day, "entries": entries, "totals": totals}


def get_workout_day_summary(user, date):
    day = get_or_create_day(user, date)
    counts = {}
    exercise_ids = {}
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
            exercise_ids[name] = workout_set.exercise_id
        counts[name] += 1
    return [{"label": f"{name} ({counts[name]}x)", "exercise_id": exercise_ids[name]} for name in order]


def get_fitness_week_data(user, iso_year, iso_week):
    start, end = week_date_range(iso_year, iso_week)
    days = Day.objects.filter(user=user, date__range=(start, end))

    week_days = [start + timedelta(days=i) for i in range(7)]
    week_day_labels = [f"{WEEKDAY_ABBR[i]} {d.strftime('%d.%m.')}" for i, d in enumerate(week_days)]

    food_by_date = defaultdict(list)
    for entry in (
        FoodLogEntry.objects.filter(user=user, day__in=days)
        .select_related("day")
        .order_by("day__date", "created_at")
    ):
        food_by_date[entry.day.date].append({"pk": entry.pk, "label": entry.name})

    workout_counts_by_date = defaultdict(dict)
    workout_exercise_ids_by_date = defaultdict(dict)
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
            workout_exercise_ids_by_date[d][name] = workout_set.exercise_id
        workout_counts_by_date[d][name] += 1

    fitness_week = [
        {"label": "Essen", "kind": "food", "cells": [food_by_date.get(d, []) for d in week_days]},
        {
            "label": "Sport",
            "kind": "workout",
            "cells": [
                [
                    {
                        "label": f"{name} ({workout_counts_by_date[d][name]}x)",
                        "date": d.isoformat(),
                        "exercise_id": workout_exercise_ids_by_date[d][name],
                    }
                    for name in workout_order_by_date.get(d, [])
                ]
                for d in week_days
            ],
        },
    ]

    return {
        "week_start": start,
        "week_end": end,
        "week_day_labels": week_day_labels,
        "fitness_week": fitness_week,
    }


def get_weight_history(user):
    measurements = (
        BodyMeasurement.objects.filter(user=user, weight_kg__isnull=False)
        .order_by("date")
        .values_list("date", "weight_kg")
    )
    return [{"date": d.strftime("%d.%m.%Y"), "value": float(w)} for d, w in measurements]


def get_body_composition_history(user):
    measurements = BodyMeasurement.objects.filter(user=user).order_by("date")
    body_fat_percent = []
    skeletal_muscle_mass_kg = []
    water_ratio_percent = []
    for m in measurements:
        label = m.date.strftime("%d.%m.%Y")
        if m.body_fat_percent is not None:
            body_fat_percent.append({"date": label, "value": float(m.body_fat_percent)})
        if m.skeletal_muscle_mass_kg is not None:
            skeletal_muscle_mass_kg.append({"date": label, "value": float(m.skeletal_muscle_mass_kg)})
        if m.water_ratio_percent is not None:
            water_ratio_percent.append({"date": label, "value": float(m.water_ratio_percent)})
    return {
        "body_fat_percent": body_fat_percent,
        "skeletal_muscle_mass_kg": skeletal_muscle_mass_kg,
        "water_ratio_percent": water_ratio_percent,
    }
