import calendar
from datetime import date as date_cls
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import F
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.dokumente.models import Dokument
from apps.dokumente.views import STATUS_PILL as DOKUMENT_STATUS_PILL
from apps.fitness.services import get_food_day_context, get_workout_day_summary
from apps.goals.models import Projekt, Todo
from apps.habits.services import get_habit_tracker_context
from apps.reviews.services import get_current_week_top_priority

from .forms import RoutineItemForm
from .models import Day, DayRoutineCheck, RoutineItem
from .services import get_or_create_day, is_day_editable
from .streaks import get_streak_context
from .weather import get_current_weather

DASHBOARD_TODO_LIMIT = 8
DASHBOARD_PROJEKT_LIMIT = 5
DASHBOARD_FAVORITE_LIMIT = 6
DASHBOARD_NOTIZ_LIMIT = 6

PROJEKT_STATUS_PILL = {
    Projekt.NOT_STARTED: "pill-neutral",
    Projekt.ON_HOLD: "pill-warning",
    Projekt.ACTIVE: "pill-info",
    Projekt.COMPLETED: "pill-success",
    Projekt.ABANDONED: "pill-neutral",
}


@login_required
def today(request):
    return redirect("dailydash:day-detail", date=timezone.localdate().isoformat())


@login_required
def day_detail(request, date):
    parsed_date = date_cls.fromisoformat(date)
    if parsed_date > timezone.localdate():
        return redirect("dailydash:today")
    day = get_or_create_day(request.user, parsed_date)
    morning_checks = day.routine_checks.filter(routine_item__timing=RoutineItem.MORNING)
    evening_checks = day.routine_checks.filter(routine_item__timing=RoutineItem.EVENING)

    food_ctx = get_food_day_context(request.user, parsed_date)

    dashboard_todos = (
        Todo.objects.filter(user=request.user, status=Todo.OPEN)
        .order_by(F("due_date").asc(nulls_last=True), "id")[:DASHBOARD_TODO_LIMIT]
    )
    weekly_goal_projekt = get_current_week_top_priority(request.user, parsed_date)
    rest_limit = DASHBOARD_PROJEKT_LIMIT - 1 if weekly_goal_projekt else DASHBOARD_PROJEKT_LIMIT
    other_urgent = (
        Projekt.objects.filter(meilenstein__jahresziel__user=request.user)
        .exclude(status__in=[Projekt.COMPLETED, Projekt.ABANDONED])
        .exclude(pk=weekly_goal_projekt.pk if weekly_goal_projekt else None)
        .order_by(F("end_date").asc(nulls_last=True), F("start_date").asc(nulls_last=True))[:rest_limit]
    )
    urgent_projekte = [
        {
            "projekt": p,
            "is_wochenziel": p.pk == (weekly_goal_projekt.pk if weekly_goal_projekt else None),
            "pill_class": PROJEKT_STATUS_PILL[p.status],
        }
        for p in ([weekly_goal_projekt] if weekly_goal_projekt else []) + list(other_urgent)
    ]
    favorite_dokumente = Dokument.objects.filter(
        user=request.user, favorite=True, archiviert=False
    )[:DASHBOARD_FAVORITE_LIMIT]
    recent_notizen = Dokument.objects.filter(
        user=request.user, type=Dokument.NOTIZ, archiviert=False
    )[:DASHBOARD_NOTIZ_LIMIT]
    for notiz in recent_notizen:
        notiz.status_pill_class = DOKUMENT_STATUS_PILL[notiz.status]

    geburtstag = request.user.profile.geburtstag
    is_birthday = bool(
        geburtstag and geburtstag.month == parsed_date.month and geburtstag.day == parsed_date.day
    )

    context = {
        "is_birthday": is_birthday,
        "dashboard_todos": dashboard_todos,
        "urgent_projekte": urgent_projekte,
        "favorite_dokumente": favorite_dokumente,
        "recent_notizen": recent_notizen,
        "day": day,
        "morning_checks": morning_checks,
        "evening_checks": evening_checks,
        "is_today": parsed_date == timezone.localdate(),
        "day_locked": not is_day_editable(parsed_date),
        "weather": get_current_weather(),
        "prev_date": (parsed_date - timedelta(days=1)).isoformat(),
        "next_date": (parsed_date + timedelta(days=1)).isoformat(),
        "can_go_next": (parsed_date + timedelta(days=1)) <= timezone.localdate(),
        **get_habit_tracker_context(request.user, parsed_date),
        **get_streak_context(request.user),
        "food_entries": food_ctx["entries"],
        "food_totals": food_ctx["totals"],
        "workout_summary": get_workout_day_summary(request.user, parsed_date),
    }
    return render(request, "dailydash/day_detail.html", context)


@login_required
def history_list(request):
    today = timezone.localdate()
    try:
        year = int(request.GET.get("year", today.year))
        month = int(request.GET.get("month", today.month))
        month_first_day = date_cls(year, month, 1)
    except (TypeError, ValueError):
        year, month = today.year, today.month
        month_first_day = date_cls(year, month, 1)

    month_dates = calendar.Calendar(firstweekday=0).monthdatescalendar(year, month)
    entry_dates = set(
        Day.objects.filter(
            user=request.user, date__range=(month_dates[0][0], month_dates[-1][-1])
        ).values_list("date", flat=True)
    )

    weeks = [
        [
            {
                "date": d,
                "in_month": d.month == month,
                "is_today": d == today,
                "clickable": d < today,
                "has_entry": d in entry_dates,
            }
            for d in week
        ]
        for week in month_dates
    ]

    prev_month_last_day = month_first_day - timedelta(days=1)
    next_month_first_day = (month_first_day.replace(day=28) + timedelta(days=4)).replace(day=1)

    context = {
        "weeks": weeks,
        "month_first_day": month_first_day,
        "prev_year": prev_month_last_day.year,
        "prev_month": prev_month_last_day.month,
        "next_year": next_month_first_day.year,
        "next_month": next_month_first_day.month,
    }
    return render(request, "dailydash/history_list.html", context)


@require_POST
@login_required
def toggle_routine_check(request, date, check_id):
    parsed_date = date_cls.fromisoformat(date)
    if not is_day_editable(parsed_date):
        return HttpResponseForbidden("Dieser Tag ist nicht mehr editierbar.")
    check = get_object_or_404(DayRoutineCheck, pk=check_id, day__user=request.user, day__date=parsed_date)
    check.checked = not check.checked
    check.checked_at = timezone.now() if check.checked else None
    check.save()
    return render(request, "dailydash/_routine_check_row.html", {"check": check, "date": date})


@require_POST
@login_required
def save_journal(request, date):
    parsed_date = date_cls.fromisoformat(date)
    if not is_day_editable(parsed_date):
        return HttpResponseForbidden("Dieser Tag ist nicht mehr editierbar.")
    day = get_object_or_404(Day, user=request.user, date=parsed_date)
    day.journal_text = request.POST.get("journal_text", "")
    day.save()
    return render(request, "dailydash/_journal_save_status.html", {"saved_at": timezone.now()})


@login_required
def routine_item_list(request):
    items = RoutineItem.objects.filter(user=request.user)
    context = {
        "morning_items": [i for i in items if i.timing == RoutineItem.MORNING],
        "evening_items": [i for i in items if i.timing == RoutineItem.EVENING],
    }
    return render(request, "dailydash/routine_item_list.html", context)


@login_required
def routine_item_add(request):
    if request.method == "POST":
        form = RoutineItemForm(request.POST)
        if form.is_valid():
            item = form.save(commit=False)
            item.user = request.user
            item.save()
            return redirect("dailydash:routine-item-list")
    else:
        form = RoutineItemForm()
    return render(request, "dailydash/routine_item_form.html", {"form": form})


@login_required
def routine_item_edit(request, pk):
    item = get_object_or_404(RoutineItem, pk=pk, user=request.user)
    if request.method == "POST":
        form = RoutineItemForm(request.POST, instance=item)
        if form.is_valid():
            form.save()
            return redirect("dailydash:routine-item-list")
    else:
        form = RoutineItemForm(instance=item)
    return render(request, "dailydash/routine_item_form.html", {"form": form, "item": item})


@require_POST
@login_required
def routine_item_deactivate(request, pk):
    item = get_object_or_404(RoutineItem, pk=pk, user=request.user)
    item.active = False
    item.save()
    messages.success(request, f"Routine-Item '{item.name}' deaktiviert.")
    return redirect("dailydash:routine-item-list")


@require_POST
@login_required
def routine_item_activate(request, pk):
    item = get_object_or_404(RoutineItem, pk=pk, user=request.user)
    item.active = True
    item.save()
    messages.success(request, f"Routine-Item '{item.name}' reaktiviert.")
    return redirect("dailydash:routine-item-list")


@require_POST
@login_required
def routine_item_delete(request, pk):
    item = get_object_or_404(RoutineItem, pk=pk, user=request.user)
    name = item.name
    item.delete()
    messages.success(request, f"Routine-Item '{name}' gelöscht.")
    return redirect("dailydash:routine-item-list")


@require_POST
@login_required
def routine_item_reorder(request):
    pks = request.POST.getlist("order[]")
    items = {item.pk: item for item in RoutineItem.objects.filter(user=request.user, pk__in=pks)}
    if len(items) != len(pks):
        return JsonResponse({"ok": False, "error": "Ungültige Einträge."}, status=400)
    for index, pk in enumerate(pks):
        item = items[int(pk)]
        if item.order != index:
            item.order = index
            item.save(update_fields=["order"])
    return JsonResponse({"ok": True})
