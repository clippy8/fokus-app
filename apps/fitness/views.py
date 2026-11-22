from datetime import date as date_cls
from datetime import timedelta
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.forms import modelformset_factory
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.dailydash.services import get_or_create_day

from .forms import (
    BodyMeasurementForm,
    ExerciseForm,
    FoodLogEntryForm,
    PlannedSetFormSet,
    RecipeForm,
    WorkoutSetEntryForm,
    WorkoutSetFormSet,
)
from .models import (
    BodyMeasurement,
    Exercise,
    ExerciseCategory,
    ExerciseMuscleGroup,
    FoodLogEntry,
    PlannedSet,
    Recipe,
    WorkoutSet,
)
from .services import get_food_day_context


@login_required
def fitness_index(request):
    today = timezone.localdate().isoformat()
    return render(request, "fitness/fitness_index.html", {"today": today})


@login_required
def exercise_list(request):
    exercises = (
        Exercise.objects.filter(user=request.user)
        .prefetch_related("categories", "muscle_group_links__muscle_group")
        .annotate(planned_count=Count("planned_sets", distinct=True))
    )
    for exercise in exercises:
        links = list(exercise.muscle_group_links.all())
        exercise.primary_muscle_codes = [
            link.muscle_group.code for link in links if link.role == ExerciseMuscleGroup.PRIMARY
        ]
        exercise.secondary_muscle_codes = [
            link.muscle_group.code for link in links if link.role == ExerciseMuscleGroup.SECONDARY
        ]
    active_exercises = [e for e in exercises if e.active]
    inactive_exercises = [e for e in exercises if not e.active]
    context = {
        "active_exercises": active_exercises,
        "inactive_exercises": inactive_exercises,
    }
    return render(request, "fitness/exercise_list.html", context)


def _save_planned_set_formset(formset, exercise):
    formset.instance = exercise
    for f in formset.deleted_forms:
        if f.instance.pk:
            f.instance.delete()
    surviving_forms = [
        f
        for f in formset.forms
        if f not in formset.deleted_forms and f.cleaned_data and f.cleaned_data.get("reps") is not None
    ]
    # Renumber via a temporary offset first to avoid colliding with the unique_together
    # constraint on (exercise, set_number) while reordering existing rows.
    for offset_index, f in enumerate(surviving_forms, start=1):
        instance = f.instance
        instance.exercise = exercise
        instance.set_number = 1000 + offset_index
        instance.save()
    for final_index, f in enumerate(surviving_forms, start=1):
        instance = f.instance
        instance.set_number = final_index
        instance.save()


@login_required
def exercise_add(request):
    exercise = Exercise(user=request.user)
    if request.method == "POST":
        form = ExerciseForm(request.POST, request.FILES, instance=exercise)
        formset = PlannedSetFormSet(request.POST, instance=exercise, prefix="plannedsets")
        if form.is_valid() and formset.is_valid():
            exercise = form.save()
            form.save_muscle_groups(exercise)
            _save_planned_set_formset(formset, exercise)
            return redirect("fitness:exercise-list")
    else:
        form = ExerciseForm()
        formset = PlannedSetFormSet(instance=exercise, prefix="plannedsets")
    return render(request, "fitness/exercise_form.html", {"form": form, "planned_set_formset": formset})


@login_required
def exercise_edit(request, pk):
    exercise = get_object_or_404(Exercise, pk=pk, user=request.user)
    if request.method == "POST":
        form = ExerciseForm(request.POST, request.FILES, instance=exercise)
        formset = PlannedSetFormSet(request.POST, instance=exercise, prefix="plannedsets")
        if form.is_valid() and formset.is_valid():
            form.save()
            form.save_muscle_groups(exercise)
            _save_planned_set_formset(formset, exercise)
            return redirect("fitness:exercise-list")
    else:
        form = ExerciseForm(instance=exercise)
        formset = PlannedSetFormSet(instance=exercise, prefix="plannedsets")
    return render(
        request,
        "fitness/exercise_form.html",
        {"form": form, "exercise": exercise, "planned_set_formset": formset},
    )


@require_POST
@login_required
def exercise_deactivate(request, pk):
    exercise = get_object_or_404(Exercise, pk=pk, user=request.user)
    exercise.active = False
    exercise.save()
    messages.success(request, f"Übung '{exercise.name}' deaktiviert.")
    return redirect("fitness:exercise-list")


@login_required
def exercise_history(request, pk):
    exercise = get_object_or_404(Exercise, pk=pk, user=request.user)
    sets = WorkoutSet.objects.filter(exercise=exercise, user=request.user).select_related("day")
    return render(request, "fitness/exercise_history.html", {"exercise": exercise, "sets": sets})


@login_required
def workout_day(request, date):
    parsed_date = date_cls.fromisoformat(date)
    day = get_or_create_day(request.user, parsed_date)
    all_categories = ExerciseCategory.objects.all()

    params = request.POST if request.method == "POST" else request.GET
    selected_category_ids = params.getlist("categories")
    selected_exercise_ids = params.getlist("exercises")

    exercises_qs = Exercise.objects.filter(user=request.user, active=True)
    if selected_category_ids:
        exercises_qs = exercises_qs.filter(categories__id__in=selected_category_ids).distinct()
    exercises_qs = exercises_qs.order_by("name")

    selected_exercises = list(exercises_qs.filter(id__in=selected_exercise_ids)) if selected_exercise_ids else []

    formsets = {}
    for exercise in selected_exercises:
        qs = WorkoutSet.objects.filter(user=request.user, exercise=exercise, day=day).order_by("set_number")
        if request.method == "POST":
            formsets[exercise.id] = WorkoutSetFormSet(request.POST, prefix=f"ex{exercise.id}", queryset=qs)
            continue
        if qs.exists():
            formsets[exercise.id] = WorkoutSetFormSet(prefix=f"ex{exercise.id}", queryset=qs)
            continue
        planned = list(exercise.planned_sets.all())
        if planned:
            prefill_formset_class = modelformset_factory(
                WorkoutSet, form=WorkoutSetEntryForm, extra=len(planned), can_delete=True
            )
            initial = [{"reps": p.reps, "weight_kg": p.weight_kg} for p in planned]
            formsets[exercise.id] = prefill_formset_class(
                prefix=f"ex{exercise.id}", queryset=qs, initial=initial
            )
        else:
            formsets[exercise.id] = WorkoutSetFormSet(prefix=f"ex{exercise.id}", queryset=qs)

    if request.method == "POST" and selected_exercises and all(formsets[e.id].is_valid() for e in selected_exercises):
        for exercise in selected_exercises:
            formset = formsets[exercise.id]
            instances = formset.save(commit=False)
            for obj in formset.deleted_objects:
                obj.delete()
            next_number = WorkoutSet.objects.filter(user=request.user, exercise=exercise, day=day).count() + 1
            for instance in instances:
                if not instance.pk:
                    instance.set_number = next_number
                    next_number += 1
                instance.user = request.user
                instance.exercise = exercise
                instance.day = day
                instance.save()
        messages.success(request, "Training gespeichert.")
        query = urlencode(
            {"categories": selected_category_ids, "exercises": selected_exercise_ids}, doseq=True
        )
        return redirect(f"{reverse('fitness:workout-day', kwargs={'date': date})}?{query}")

    exercise_formsets = [{"exercise": exercise, "formset": formsets[exercise.id]} for exercise in selected_exercises]

    context = {
        "day": day,
        "date": date,
        "all_categories": all_categories,
        "selected_category_ids": [int(i) for i in selected_category_ids],
        "exercises": exercises_qs,
        "selected_exercise_ids": [int(i) for i in selected_exercise_ids],
        "exercise_formsets": exercise_formsets,
        "prev_date": (parsed_date - timedelta(days=1)).isoformat(),
        "next_date": (parsed_date + timedelta(days=1)).isoformat(),
        "is_today": parsed_date == timezone.localdate(),
    }
    return render(request, "fitness/workout_day.html", context)


@login_required
def body_measurement_list(request):
    measurements = BodyMeasurement.objects.filter(user=request.user)
    return render(request, "fitness/body_measurement_list.html", {"measurements": measurements})


@login_required
def body_measurement_add(request):
    if request.method == "POST":
        form = BodyMeasurementForm(request.POST, instance=BodyMeasurement(user=request.user))
        if form.is_valid():
            form.save()
            return redirect("fitness:body-measurement-list")
    else:
        form = BodyMeasurementForm(initial={"date": timezone.localdate()})
    return render(request, "fitness/body_measurement_form.html", {"form": form})


@login_required
def body_measurement_edit(request, pk):
    measurement = get_object_or_404(BodyMeasurement, pk=pk, user=request.user)
    if request.method == "POST":
        form = BodyMeasurementForm(request.POST, instance=measurement)
        if form.is_valid():
            form.save()
            return redirect("fitness:body-measurement-list")
    else:
        form = BodyMeasurementForm(instance=measurement)
    return render(
        request, "fitness/body_measurement_form.html", {"form": form, "measurement": measurement}
    )


@require_POST
@login_required
def body_measurement_delete(request, pk):
    measurement = get_object_or_404(BodyMeasurement, pk=pk, user=request.user)
    measurement.delete()
    return redirect("fitness:body-measurement-list")


@login_required
def recipe_list(request):
    recipes = Recipe.objects.filter(user=request.user)
    return render(request, "fitness/recipe_list.html", {"recipes": recipes})


@login_required
def recipe_add(request):
    if request.method == "POST":
        form = RecipeForm(request.POST, request.FILES, instance=Recipe(user=request.user))
        if form.is_valid():
            form.save()
            return redirect("fitness:recipe-list")
    else:
        form = RecipeForm()
    return render(request, "fitness/recipe_form.html", {"form": form})


@login_required
def recipe_edit(request, pk):
    recipe = get_object_or_404(Recipe, pk=pk, user=request.user)
    if request.method == "POST":
        form = RecipeForm(request.POST, request.FILES, instance=recipe)
        if form.is_valid():
            form.save()
            return redirect("fitness:recipe-list")
    else:
        form = RecipeForm(instance=recipe)
    return render(request, "fitness/recipe_form.html", {"form": form, "recipe": recipe})


@login_required
def food_day(request, date):
    parsed_date = date_cls.fromisoformat(date)
    context = {
        **get_food_day_context(request.user, parsed_date),
        "date": date,
        "prev_date": (parsed_date - timedelta(days=1)).isoformat(),
        "next_date": (parsed_date + timedelta(days=1)).isoformat(),
        "is_today": parsed_date == timezone.localdate(),
    }
    return render(request, "fitness/food_day.html", context)


def _recipe_prefill_data(user):
    return {
        str(recipe.id): {
            "caloriesPer100g": recipe.calories_kcal_per_100g,
            "proteinPer100g": str(recipe.protein_g_per_100g) if recipe.protein_g_per_100g is not None else None,
        }
        for recipe in Recipe.objects.filter(user=user)
    }


@login_required
def food_entry_add(request, date):
    parsed_date = date_cls.fromisoformat(date)
    if request.method == "POST":
        form = FoodLogEntryForm(request.POST, user=request.user)
        if form.is_valid():
            entry = form.save(commit=False)
            entry.user = request.user
            entry.day = get_or_create_day(request.user, parsed_date)
            entry.save()
            return redirect("fitness:food-day", date=date)
    else:
        form = FoodLogEntryForm(user=request.user)
    context = {"form": form, "date": date, "recipe_data": _recipe_prefill_data(request.user)}
    return render(request, "fitness/food_entry_form.html", context)


@login_required
def food_entry_edit(request, pk):
    entry = get_object_or_404(FoodLogEntry, pk=pk, user=request.user)
    date = entry.day.date.isoformat()
    if request.method == "POST":
        form = FoodLogEntryForm(request.POST, instance=entry, user=request.user)
        if form.is_valid():
            form.save()
            return redirect("fitness:food-day", date=date)
    else:
        form = FoodLogEntryForm(instance=entry, user=request.user)
    context = {
        "form": form,
        "date": date,
        "entry": entry,
        "recipe_data": _recipe_prefill_data(request.user),
    }
    return render(request, "fitness/food_entry_form.html", context)


@require_POST
@login_required
def food_entry_delete(request, pk):
    entry = get_object_or_404(FoodLogEntry, pk=pk, user=request.user)
    date = entry.day.date.isoformat()
    entry.delete()
    return redirect("fitness:food-day", date=date)
