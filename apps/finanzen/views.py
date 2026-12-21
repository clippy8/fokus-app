from itertools import groupby

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import paypal
from .exporter import csv_response
from .forms import DepotPositionForm, DepotPositionEditForm, FinanceEntryForm, FinanceImportForm
from .importer import ImportFileError, import_transactions
from .models import DepotPosition, FinanceEntry
from .quotes import QuoteError, search_instruments
from .services import build_depot_context
from .sources import build_source_context, source_names

MIN_SEARCH_LENGTH = 3
MAX_SUGGESTIONS = 8

CATEGORY_META = {
    FinanceEntry.EINNAHMEN: {"icon": "bi-graph-up-arrow", "color": "#178a4c"},
    FinanceEntry.AUSGABEN: {"icon": "bi-cart", "color": "#c2293f"},
    FinanceEntry.FIXKOSTEN: {"icon": "bi-receipt", "color": "#6b7280"},
}


def _without_paypal(entries):
    """What PayPal collects is among the bank's entries already."""
    return [e for e in entries if e.transaction_type not in paypal.TRANSACTION_TYPES]


@login_required
def finance_list(request):
    all_entries = list(FinanceEntry.objects.filter(user=request.user))
    paypal.link_entries(all_entries)
    entries = _without_paypal(all_entries)
    total_einnahmen = sum(e.amount for e in entries if e.category == FinanceEntry.EINNAHMEN)
    total_ausgaben = sum(e.amount for e in entries if e.category != FinanceEntry.EINNAHMEN)

    category_order = [value for value, _ in FinanceEntry.CATEGORY_CHOICES]
    entries_sorted = sorted(entries, key=lambda e: category_order.index(e.category))
    category_groups = []
    for category_value, items in groupby(entries_sorted, key=lambda e: e.category):
        meta = CATEGORY_META[category_value]
        items = list(items)
        category_groups.append(
            {
                "value": category_value,
                "label": dict(FinanceEntry.CATEGORY_CHOICES)[category_value],
                "icon": meta["icon"],
                "color": meta["color"],
                "entries": items,
                "count": len(items),
            }
        )

    context = {
        "category_groups": category_groups,
        "total_einnahmen": total_einnahmen,
        "total_ausgaben": total_ausgaben,
        "saldo": total_einnahmen - total_ausgaben,
    }
    return render(request, "finanzen/finance_list.html", context)


@login_required
def finance_export(request):
    """The entries of finance_list as CSV."""
    all_entries = list(FinanceEntry.objects.filter(user=request.user))
    paypal.link_entries(all_entries)
    return csv_response(_without_paypal(all_entries), source_names(all_entries), "Einnahmen Ausgaben")


@login_required
def paypal_history(request):
    return render(request, "finanzen/paypal.html", paypal.build_history_context(request.user))


@login_required
def finance_source(request, pk):
    """All entries with the same source or recipient as the given one."""
    context = build_source_context(request.user, pk)
    if context is None:
        raise Http404
    return render(request, "finanzen/source.html", context)


@login_required
def finance_source_export(request, pk):
    """The entries of finance_source as CSV."""
    context = build_source_context(request.user, pk)
    if context is None:
        raise Http404
    sources = {entry.pk: context["name"] for entry in context["entries"]}
    return csv_response(context["entries"], sources, context["name"])


def _list_url(entry):
    """The page that shows the entry."""
    return "finanzen:paypal" if entry.transaction_type in paypal.TRANSACTION_TYPES else "finanzen:list"


@login_required
def finance_add(request):
    if request.method == "POST":
        form = FinanceEntryForm(request.POST, instance=FinanceEntry(user=request.user))
        if form.is_valid():
            form.save()
            return redirect("finanzen:list")
    else:
        form = FinanceEntryForm(initial={"timestamp": timezone.now()})
    return render(request, "finanzen/finance_form.html", {"form": form})


def _import_summary(result):
    parts = [f"{result.created} {'Umsatz' if result.created == 1 else 'Umsätze'} importiert."]
    if result.duplicates:
        parts.append(f"{result.duplicates} schon vorhanden.")
    if result.pending:
        parts.append(f"{result.pending} noch nicht gebucht und deshalb übersprungen.")
    if result.foreign_currency:
        parts.append(f"{result.foreign_currency} in Fremdwährung übersprungen.")
    return " ".join(parts)


@login_required
def finance_import(request):
    form = FinanceImportForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        try:
            result = import_transactions(request.user, form.cleaned_data["file"].read())
        except ImportFileError as error:
            form.add_error("file", str(error))
        else:
            messages.success(request, _import_summary(result))
            return redirect("finanzen:paypal" if result.is_paypal else "finanzen:list")
    return render(request, "finanzen/finance_import.html", {"form": form})


@login_required
def finance_edit(request, pk):
    entry = get_object_or_404(FinanceEntry, pk=pk, user=request.user)
    if request.method == "POST":
        form = FinanceEntryForm(request.POST, instance=entry)
        if form.is_valid():
            form.save()
            return redirect(_list_url(entry))
    else:
        form = FinanceEntryForm(instance=entry)
    return render(request, "finanzen/finance_form.html", {"form": form, "entry": entry, "back_url": _list_url(entry)})


@require_POST
@login_required
def finance_delete(request, pk):
    entry = get_object_or_404(FinanceEntry, pk=pk, user=request.user)
    entry.delete()
    return redirect(_list_url(entry))


@login_required
def depot(request):
    # Renders at once with the last known prices; the page then fetches the
    # current ones from depot_prices.
    return render(request, "finanzen/depot.html", build_depot_context(request.user, refresh=False))


@login_required
def depot_prices(request):
    return render(request, "finanzen/_depot_overview.html", build_depot_context(request.user, refresh=True))


@login_required
def depot_search(request):
    """Suggestions for the security field of the add form."""
    query = request.GET.get("security", "").strip()
    context = {"query": query}
    if len(query) >= MIN_SEARCH_LENGTH:
        try:
            context["instruments"] = search_instruments(query)[:MAX_SUGGESTIONS]
        except QuoteError:
            context["search_failed"] = True
    return render(request, "finanzen/_depot_suggestions.html", context)


@login_required
def depot_add(request):
    form = DepotPositionForm(request.POST or None, instance=DepotPosition(user=request.user))
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect("finanzen:depot")
    return render(request, "finanzen/depot_form.html", {"form": form})


@login_required
def depot_edit(request, pk):
    position = get_object_or_404(DepotPosition, pk=pk, user=request.user)
    form = DepotPositionEditForm(request.POST or None, instance=position)
    if request.method == "POST" and form.is_valid():
        # Only these fields, so prices refreshed meanwhile aren't overwritten.
        form.instance.save(update_fields=["quantity", "purchase_price"])
        return redirect("finanzen:depot")
    return render(request, "finanzen/depot_form.html", {"form": form, "position": position})


@require_POST
@login_required
def depot_delete(request, pk):
    get_object_or_404(DepotPosition, pk=pk, user=request.user).delete()
    return redirect("finanzen:depot")
