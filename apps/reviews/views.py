from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.goals.models import Jahresziel, Meilenstein, Projekt

from .forms import (
    FitnessReflectionForm,
    HabitReflectionForm,
    NewWeeklyGoalForm,
    StatusForm,
    WeeklyGoalReviewForm,
)
from .isoweek_utils import next_iso_week, week_date_range
from .models import WeeklyReview
from .services import aggregate_week_data, get_or_create_current_review, get_or_create_review

CONFIRMATION_FIELDS = {
    "jahresziel": "confirmed_jahresziele",
    "meilenstein": "confirmed_meilensteine",
    "projekt": "confirmed_projekte",
}


@login_required
def current(request):
    _, iso_year, iso_week = get_or_create_current_review(request.user)
    return redirect("reviews:detail", iso_year=iso_year, iso_week=iso_week)


@login_required
def detail(request, iso_year, iso_week):
    review = get_or_create_review(request.user, iso_year, iso_week)
    week_data = aggregate_week_data(request.user, iso_year, iso_week, review)

    today_iso_year, today_iso_week, _ = timezone.localdate().isocalendar()
    next_year, next_week = next_iso_week(iso_year, iso_week)
    next_week_start, _ = week_date_range(next_year, next_week)

    context = {
        "review": review,
        "habit_reflection_form": HabitReflectionForm(instance=review),
        "fitness_reflection_form": FitnessReflectionForm(instance=review),
        "new_weekly_goal_form": NewWeeklyGoalForm(instance=review, user=request.user),
        "status_form": StatusForm(instance=review),
        "is_current_week": (iso_year, iso_week) == (today_iso_year, today_iso_week),
        "next_iso_year": next_year,
        "next_iso_week": next_week,
        "can_go_next": next_week_start <= timezone.localdate(),
        **week_data,
    }
    if week_data["last_week_review"]:
        context["weekly_goal_review_form"] = WeeklyGoalReviewForm(instance=week_data["last_week_review"])
    return render(request, "reviews/weekly_review_detail.html", context)


def _redirect_back(request, iso_year, iso_week):
    return redirect(request.POST.get("next") or reverse("reviews:detail", args=[iso_year, iso_week]))


@require_POST
@login_required
def save_habit_reflection(request, iso_year, iso_week):
    review = get_or_create_review(request.user, iso_year, iso_week)
    form = HabitReflectionForm(request.POST, instance=review)
    if form.is_valid():
        form.save()
    return _redirect_back(request, iso_year, iso_week)


@require_POST
@login_required
def save_fitness_reflection(request, iso_year, iso_week):
    review = get_or_create_review(request.user, iso_year, iso_week)
    form = FitnessReflectionForm(request.POST, instance=review)
    if form.is_valid():
        form.save()
    return _redirect_back(request, iso_year, iso_week)


@require_POST
@login_required
def save_weekly_goal_review(request, iso_year, iso_week):
    review = get_object_or_404(WeeklyReview, user=request.user, iso_year=iso_year, iso_week=iso_week)
    form = WeeklyGoalReviewForm(request.POST, instance=review)
    if form.is_valid():
        form.save()
    return _redirect_back(request, iso_year, iso_week)


@require_POST
@login_required
def save_new_weekly_goal(request, iso_year, iso_week):
    review = get_or_create_review(request.user, iso_year, iso_week)
    form = NewWeeklyGoalForm(request.POST, instance=review, user=request.user)
    if form.is_valid():
        form.save()
    return _redirect_back(request, iso_year, iso_week)


@require_POST
@login_required
def save_status(request, iso_year, iso_week):
    review = get_or_create_review(request.user, iso_year, iso_week)
    form = StatusForm(request.POST, instance=review)
    if form.is_valid():
        updated = form.save(commit=False)
        if updated.status == WeeklyReview.COMPLETED and not updated.completed_at:
            updated.completed_at = timezone.now()
        updated.save()
    return _redirect_back(request, iso_year, iso_week)


def _get_confirmable_object(user, kind, object_pk):
    if kind == "jahresziel":
        return get_object_or_404(Jahresziel, pk=object_pk, user=user)
    if kind == "meilenstein":
        return get_object_or_404(Meilenstein, pk=object_pk, jahresziel__user=user)
    if kind == "projekt":
        return get_object_or_404(Projekt, pk=object_pk, meilenstein__jahresziel__user=user)
    raise Http404


@require_POST
@login_required
def toggle_confirmation(request, iso_year, iso_week, kind, object_pk):
    field_name = CONFIRMATION_FIELDS.get(kind)
    if not field_name:
        raise Http404
    review = get_or_create_review(request.user, iso_year, iso_week)
    obj = _get_confirmable_object(request.user, kind, object_pk)
    manager = getattr(review, field_name)
    if manager.filter(pk=obj.pk).exists():
        manager.remove(obj)
        confirmed = False
    else:
        manager.add(obj)
        confirmed = True
    return render(
        request,
        "reviews/_confirmation_checkbox.html",
        {"review": review, "kind": kind, "obj": obj, "confirmed": confirmed},
    )


@login_required
def history(request):
    reviews = WeeklyReview.objects.filter(user=request.user)
    return render(request, "reviews/weekly_review_history.html", {"reviews": reviews})
