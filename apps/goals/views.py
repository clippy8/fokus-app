from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.dokumente.models import Dokument
from apps.notes import panel as notes_panel
from apps.notes.models import Note

from .forms import JahreszielForm, MeilensteinForm, ProjektCreateForm, ProjektForm, TodoForm
from .models import Jahresziel, Meilenstein, ProjectWeekFocus, Projekt, Todo
from .services import build_timeline_context

ACCENTS = ["#f2994a", "#5ec8e0", "#8b5cf6"]

PROJEKT_NOTE_URLS = {
    "add": "goals:projekt-notiz-add",
    "detail": "goals:projekt-notiz-detail",
    "delete": "goals:projekt-notiz-delete",
    "export": "goals:projekt-notizen-export",
}


def _is_htmx(request):
    return request.headers.get("HX-Request") == "true"


def _focused_ids(user):
    iso_year, iso_week, _ = timezone.localdate().isocalendar()
    return set(
        ProjectWeekFocus.objects.filter(
            iso_year=iso_year, iso_week=iso_week, projekt__meilenstein__jahresziel__user=user
        ).values_list("projekt_id", flat=True)
    )


def _active_jahresziel_ids(user):
    return list(
        Jahresziel.objects.filter(user=user, archived=False).order_by("end_date", "order", "id").values_list(
            "pk", flat=True
        )
    )


def _accent_for(jahresziel):
    ids = _active_jahresziel_ids(jahresziel.user)
    try:
        index = ids.index(jahresziel.pk)
    except ValueError:
        index = 0
    return ACCENTS[index % len(ACCENTS)]


def _meilenstein_step(meilenstein):
    ids = list(meilenstein.jahresziel.meilensteine.values_list("pk", flat=True))
    try:
        return ids.index(meilenstein.pk) + 1
    except ValueError:
        return 1


@login_required
def goals_overview(request):
    jahresziele = (
        Jahresziel.objects.filter(user=request.user, archived=False)
        .prefetch_related("meilensteine__projekte")
    )
    context = {"jahresziele": jahresziele, "focused_ids": _focused_ids(request.user)}
    return render(request, "goals/goals_overview.html", context)


@login_required
def jahresziele_list(request):
    jahresziele = (
        Jahresziel.objects.filter(user=request.user, archived=False)
        .prefetch_related("meilensteine__projekte")
    )
    context = {"jahresziele": jahresziele, "focused_ids": _focused_ids(request.user)}
    return render(request, "goals/_jahresziele_list.html", context)


@login_required
def jahresziel_card(request, pk):
    ziel = get_object_or_404(Jahresziel, pk=pk, user=request.user)
    context = {
        "ziel": ziel,
        "accent": _accent_for(ziel),
        "meilensteine": ziel.meilensteine.prefetch_related("projekte"),
        "focused_ids": _focused_ids(request.user),
    }
    return render(request, "goals/_jahresziel_card.html", context)


@login_required
def jahresziel_add(request):
    if request.method == "POST":
        form = JahreszielForm(request.POST, instance=Jahresziel(user=request.user))
        if form.is_valid():
            try:
                form.save()
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                if _is_htmx(request):
                    return jahresziele_list(request)
                return redirect("goals:list")
    else:
        if not _is_htmx(request):
            return redirect("goals:list")
        form = JahreszielForm()

    jahresziele = (
        Jahresziel.objects.filter(user=request.user, archived=False)
        .prefetch_related("meilensteine__projekte")
    )
    context = {
        "jahresziele": jahresziele,
        "focused_ids": _focused_ids(request.user),
        "jahresziel_add_form": form,
    }
    return render(request, "goals/_jahresziele_list.html", context)


@login_required
def jahresziel_edit(request, pk):
    ziel = get_object_or_404(Jahresziel, pk=pk, user=request.user)
    next_url = request.POST.get("next") or request.GET.get("next") or reverse("goals:list")
    htmx = _is_htmx(request)

    if request.method == "POST":
        form = JahreszielForm(request.POST, instance=ziel)
        if form.is_valid():
            try:
                form.save()
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                if htmx:
                    return jahresziel_card(request, pk)
                return redirect(next_url)
    else:
        form = JahreszielForm(instance=ziel)

    if htmx:
        return render(request, "goals/_jahresziel_form.html", {"form": form, "ziel": ziel, "accent": _accent_for(ziel)})
    return render(
        request,
        "goals/jahresziel_edit_page.html",
        {"form": form, "ziel": ziel, "accent": _accent_for(ziel), "next": next_url},
    )


@require_POST
@login_required
def jahresziel_archive(request, pk):
    ziel = get_object_or_404(Jahresziel, pk=pk, user=request.user)
    ziel.archived = True
    ziel.save()
    return redirect("goals:list")


@login_required
def meilensteine_row(request, jahresziel_pk):
    ziel = get_object_or_404(Jahresziel, pk=jahresziel_pk, user=request.user)
    context = {
        "ziel": ziel,
        "accent": _accent_for(ziel),
        "meilensteine": ziel.meilensteine.prefetch_related("projekte"),
        "focused_ids": _focused_ids(request.user),
    }
    return render(request, "goals/_meilensteine_row.html", context)


@login_required
def meilenstein_card(request, pk):
    meilenstein = get_object_or_404(Meilenstein, pk=pk, jahresziel__user=request.user)
    context = {
        "meilenstein": meilenstein,
        "accent": _accent_for(meilenstein.jahresziel),
        "step": _meilenstein_step(meilenstein),
        "projekte": meilenstein.projekte.all(),
        "focused_ids": _focused_ids(request.user),
    }
    return render(request, "goals/_meilenstein_card.html", context)


@login_required
def meilenstein_add(request, jahresziel_pk):
    ziel = get_object_or_404(Jahresziel, pk=jahresziel_pk, user=request.user)

    if request.method == "POST":
        form = MeilensteinForm(request.POST, instance=Meilenstein(jahresziel=ziel))
        if form.is_valid():
            try:
                form.save()
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                if _is_htmx(request):
                    return meilensteine_row(request, jahresziel_pk)
                return redirect("goals:list")
    else:
        if not _is_htmx(request):
            return redirect("goals:list")
        form = MeilensteinForm()

    context = {
        "ziel": ziel,
        "accent": _accent_for(ziel),
        "meilensteine": ziel.meilensteine.prefetch_related("projekte"),
        "focused_ids": _focused_ids(request.user),
        "meilenstein_add_form": form,
    }
    return render(request, "goals/_meilensteine_row.html", context)


@login_required
def meilenstein_edit(request, pk):
    meilenstein = get_object_or_404(Meilenstein, pk=pk, jahresziel__user=request.user)
    next_url = request.POST.get("next") or request.GET.get("next") or reverse("goals:list")
    htmx = _is_htmx(request)

    if request.method == "POST":
        form = MeilensteinForm(request.POST, instance=meilenstein)
        if form.is_valid():
            try:
                form.save()
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                if htmx:
                    return meilenstein_card(request, pk)
                return redirect(next_url)
    else:
        form = MeilensteinForm(instance=meilenstein)

    accent = _accent_for(meilenstein.jahresziel)
    if htmx:
        return render(
            request, "goals/_meilenstein_form.html", {"form": form, "meilenstein": meilenstein, "accent": accent}
        )
    return render(
        request,
        "goals/meilenstein_edit_page.html",
        {"form": form, "meilenstein": meilenstein, "accent": accent, "next": next_url},
    )


@login_required
def projekte_list(request, meilenstein_pk):
    meilenstein = get_object_or_404(Meilenstein, pk=meilenstein_pk, jahresziel__user=request.user)
    context = {
        "meilenstein": meilenstein,
        "accent": _accent_for(meilenstein.jahresziel),
        "projekte": meilenstein.projekte.all(),
        "focused_ids": _focused_ids(request.user),
    }
    return render(request, "goals/_projekte_list.html", context)


@login_required
def projekt_row(request, pk):
    projekt = get_object_or_404(Projekt, pk=pk, meilenstein__jahresziel__user=request.user)
    context = {
        "projekt": projekt,
        "accent": _accent_for(projekt.meilenstein.jahresziel),
        "focused_ids": _focused_ids(request.user),
    }
    return render(request, "goals/_projekt_row.html", context)


@login_required
def projekt_add(request, meilenstein_pk):
    meilenstein = get_object_or_404(Meilenstein, pk=meilenstein_pk, jahresziel__user=request.user)

    if request.method == "POST":
        form = ProjektForm(request.POST, instance=Projekt(meilenstein=meilenstein))
        if form.is_valid():
            form.save()
            if _is_htmx(request):
                return projekte_list(request, meilenstein_pk)
            return redirect("goals:list")
    else:
        if not _is_htmx(request):
            return redirect("goals:list")
        form = ProjektForm()

    context = {
        "meilenstein": meilenstein,
        "accent": _accent_for(meilenstein.jahresziel),
        "projekte": meilenstein.projekte.all(),
        "focused_ids": _focused_ids(request.user),
        "projekt_add_form": form,
    }
    return render(request, "goals/_projekte_list.html", context)


@login_required
def projekt_create(request):
    has_meilenstein = Meilenstein.objects.filter(jahresziel__user=request.user, jahresziel__archived=False).exists()
    if not has_meilenstein:
        return render(
            request, "goals/projekt_create_form.html", {"no_meilenstein": True, "next": reverse("goals:projekt-timeline")}
        )

    from_notiz = request.POST.get("from_notiz") or request.GET.get("from_notiz")
    next_url = request.POST.get("next") or request.GET.get("next") or reverse("goals:projekt-timeline")

    if request.method == "POST":
        form = ProjektCreateForm(request.POST, user=request.user)
        if form.is_valid():
            form.save()
            if from_notiz:
                Dokument.objects.filter(pk=from_notiz, user=request.user, type=Dokument.NOTIZ).delete()
            return redirect(next_url)
    else:
        initial = {}
        if from_notiz:
            notiz = get_object_or_404(Dokument, pk=from_notiz, user=request.user, type=Dokument.NOTIZ)
            initial = {"title": notiz.title, "description": notiz.comment}
        form = ProjektCreateForm(user=request.user, initial=initial)

    return render(
        request,
        "goals/projekt_create_form.html",
        {"form": form, "from_notiz": from_notiz, "next": next_url},
    )


@login_required
def projekt_edit(request, pk):
    projekt = get_object_or_404(Projekt, pk=pk, meilenstein__jahresziel__user=request.user)
    htmx = _is_htmx(request)

    if htmx:
        next_url = request.POST.get("next") or request.GET.get("next") or reverse("goals:list")
        if request.method == "POST":
            form = ProjektForm(request.POST, instance=projekt)
            if form.is_valid():
                form.save()
                return projekt_row(request, pk)
        else:
            form = ProjektForm(instance=projekt)
        accent = _accent_for(projekt.meilenstein.jahresziel)
        return render(request, "goals/_projekt_form.html", {"form": form, "projekt": projekt, "accent": accent})

    next_url = request.POST.get("next") or request.GET.get("next") or reverse("goals:projekt-timeline")
    if request.method == "POST":
        form = ProjektCreateForm(request.POST, instance=projekt, user=request.user)
        if form.is_valid():
            form.save()
            return redirect(next_url)
    else:
        form = ProjektCreateForm(instance=projekt, user=request.user)

    return render(
        request,
        "goals/projekt_create_form.html",
        {
            "form": form,
            "projekt": projekt,
            "next": next_url,
            "notes": notes_panel.notes_for_parent(projekt),
            "note_url_names": PROJEKT_NOTE_URLS,
        },
    )


@require_POST
@login_required
def projekt_delete(request, pk):
    projekt = get_object_or_404(Projekt, pk=pk, meilenstein__jahresziel__user=request.user)
    title = projekt.title
    next_url = request.POST.get("next") or reverse("goals:projekt-timeline")
    projekt.delete()
    messages.success(request, f"Projekt '{title}' gelöscht.")
    return redirect(next_url)


@require_POST
@login_required
def projekt_toggle_focus(request, pk):
    projekt = get_object_or_404(Projekt, pk=pk, meilenstein__jahresziel__user=request.user)
    iso_year, iso_week, _ = timezone.localdate().isocalendar()
    focus, created = ProjectWeekFocus.objects.get_or_create(projekt=projekt, iso_year=iso_year, iso_week=iso_week)
    if not created:
        focus.delete()
        focused = False
    else:
        focused = True
    return render(request, "goals/_projekt_focus.html", {"projekt": projekt, "focused": focused})


@login_required
def todo_list(request):
    todos = Todo.objects.filter(user=request.user).select_related("projekt")
    status = request.GET.get("status")
    if status:
        todos = todos.filter(status=status)
    projekt_id = request.GET.get("projekt")
    if projekt_id:
        todos = todos.filter(projekt_id=projekt_id)
    open_todos = [t for t in todos if t.status == Todo.OPEN]
    done_todos = [t for t in todos if t.status == Todo.DONE]
    context = {
        "open_todos": open_todos,
        "done_todos": done_todos,
        "status": status,
        "today_date": timezone.localdate(),
    }
    return render(request, "goals/todo_list.html", context)


@login_required
def todo_add(request):
    if request.method == "POST":
        form = TodoForm(request.POST, user=request.user)
        if form.is_valid():
            todo = form.save(commit=False)
            todo.user = request.user
            todo.save()
            return redirect("goals:todo-list")
    else:
        form = TodoForm(user=request.user)
    return render(request, "goals/todo_form.html", {"form": form})


@login_required
def todo_edit(request, pk):
    todo = get_object_or_404(Todo, pk=pk, user=request.user)
    if request.method == "POST":
        form = TodoForm(request.POST, instance=todo, user=request.user)
        if form.is_valid():
            form.save()
            return redirect("goals:todo-list")
    else:
        form = TodoForm(instance=todo, user=request.user)
    return render(request, "goals/todo_form.html", {"form": form, "todo": todo})


@require_POST
@login_required
def todo_toggle_done(request, pk):
    todo = get_object_or_404(Todo, pk=pk, user=request.user)
    if todo.status == Todo.DONE:
        todo.status = Todo.OPEN
        todo.completed_at = None
    else:
        todo.status = Todo.DONE
        todo.completed_at = timezone.now()
    todo.save()
    if request.GET.get("display") == "checkbox":
        return render(request, "goals/_todo_dashboard_row.html", {"todo": todo})
    return render(request, "goals/_todo_row.html", {"todo": todo, "today_date": timezone.localdate()})


@login_required
def projekt_timeline(request):
    context = build_timeline_context(request.user)
    return render(request, "goals/projekt_timeline.html", context)


@require_POST
@login_required
def projekt_update_dates(request, pk):
    projekt = get_object_or_404(Projekt, pk=pk, meilenstein__jahresziel__user=request.user)
    start_raw = request.POST.get("start_date") or None
    end_raw = request.POST.get("end_date") or None
    try:
        new_start = date.fromisoformat(start_raw) if start_raw else None
        new_end = date.fromisoformat(end_raw) if end_raw else None
    except ValueError:
        return JsonResponse({"ok": False, "error": "Ungültiges Datum."}, status=400)

    if new_start and new_end and new_end < new_start:
        return JsonResponse({"ok": False, "error": "Das Bis-Datum muss nach dem Von-Datum liegen."}, status=400)

    projekt.start_date = new_start
    projekt.end_date = new_end
    projekt.save(update_fields=["start_date", "end_date", "updated_at"])
    return JsonResponse(
        {
            "ok": True,
            "id": projekt.id,
            "start_date": new_start.isoformat() if new_start else None,
            "end_date": new_end.isoformat() if new_end else None,
        }
    )


@require_POST
@login_required
def projekt_notiz_add(request, pk):
    projekt = get_object_or_404(Projekt, pk=pk, meilenstein__jahresziel__user=request.user)
    return notes_panel.render_note_create(request, projekt, PROJEKT_NOTE_URLS)


@login_required
def projekt_notiz_detail(request, pk, note_pk):
    projekt = get_object_or_404(Projekt, pk=pk, meilenstein__jahresziel__user=request.user)
    note = get_object_or_404(Note, pk=note_pk, **Note.scope_for(projekt))
    return notes_panel.render_note_detail(request, projekt, note, PROJEKT_NOTE_URLS)


@require_POST
@login_required
def projekt_notiz_delete(request, pk, note_pk):
    projekt = get_object_or_404(Projekt, pk=pk, meilenstein__jahresziel__user=request.user)
    note = get_object_or_404(Note, pk=note_pk, **Note.scope_for(projekt))
    return notes_panel.render_note_delete(request, projekt, note, PROJEKT_NOTE_URLS)


@login_required
def projekt_notizen_export(request, pk):
    projekt = get_object_or_404(Projekt, pk=pk, meilenstein__jahresziel__user=request.user)
    return notes_panel.render_notes_export(projekt)
