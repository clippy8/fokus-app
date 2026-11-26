from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.dailydash.services import get_or_create_day, is_day_editable

from .forms import HabitForm
from .models import DailyHabitCheck, Habit, WeeklyHabitCheck
from .services import get_habit_tracker_context


@login_required
def habit_list(request):
    context = get_habit_tracker_context(request.user, timezone.localdate())
    return render(request, "habits/habit_list.html", context)


@require_POST
@login_required
def toggle_daily(request, pk, date):
    habit = get_object_or_404(Habit, pk=pk, user=request.user)
    parsed_date = timezone.datetime.fromisoformat(date).date()
    if not is_day_editable(parsed_date):
        return HttpResponseForbidden("Dieser Tag ist nicht mehr editierbar.")
    day = get_or_create_day(request.user, parsed_date)
    check, created = DailyHabitCheck.objects.get_or_create(habit=habit, day=day)
    if not created:
        check.delete()
        checked = False
    else:
        checked = True
    return render(request, "habits/_daily_habit_row.html", {"habit": habit, "checked": checked, "date": date})


@require_POST
@login_required
def toggle_weekly(request, pk, iso_year, iso_week):
    habit = get_object_or_404(Habit, pk=pk, user=request.user)
    check, created = WeeklyHabitCheck.objects.get_or_create(habit=habit, iso_year=iso_year, iso_week=iso_week)
    if not created:
        check.delete()
        checked = False
    else:
        checked = True
    return render(
        request,
        "habits/_weekly_habit_row.html",
        {"habit": habit, "checked": checked, "iso_year": iso_year, "iso_week": iso_week},
    )


@login_required
def habit_add(request):
    if request.method == "POST":
        form = HabitForm(request.POST, instance=Habit(user=request.user))
        if form.is_valid():
            try:
                form.save()
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                return redirect("habits:list")
    else:
        form = HabitForm(initial={"frequency": Habit.DAILY})
    return render(request, "habits/habit_form.html", {"form": form})


@login_required
def habit_edit(request, pk):
    habit = get_object_or_404(Habit, pk=pk, user=request.user)
    if request.method == "POST":
        form = HabitForm(request.POST, instance=habit)
        if form.is_valid():
            try:
                form.save()
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                return redirect("habits:list")
    else:
        form = HabitForm(instance=habit)
    return render(request, "habits/habit_form.html", {"form": form, "habit": habit})


@require_POST
@login_required
def habit_deactivate(request, pk):
    habit = get_object_or_404(Habit, pk=pk, user=request.user)
    habit.active = False
    habit.save()
    messages.success(request, f"Habit '{habit.name}' deaktiviert.")
    return redirect("habits:list")


@require_POST
@login_required
def habit_delete(request, pk):
    habit = get_object_or_404(Habit, pk=pk, user=request.user)
    name = habit.name
    habit.delete()
    messages.success(request, f"Habit '{name}' gelöscht.")
    return redirect("habits:list")
