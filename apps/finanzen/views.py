from itertools import groupby

from django.contrib.auth.decorators import login_required
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import FinanceEntryForm
from .models import FinanceEntry

CATEGORY_META = {
    FinanceEntry.EINNAHMEN: {"icon": "bi-graph-up-arrow", "color": "#178a4c"},
    FinanceEntry.AUSGABEN: {"icon": "bi-cart", "color": "#c2293f"},
    FinanceEntry.FIXKOSTEN: {"icon": "bi-receipt", "color": "#6b7280"},
}


@login_required
def finance_list(request):
    entries = FinanceEntry.objects.filter(user=request.user)
    total_einnahmen = entries.filter(category=FinanceEntry.EINNAHMEN).aggregate(total=Sum("amount"))["total"] or 0
    total_ausgaben = entries.filter(
        Q(category=FinanceEntry.AUSGABEN) | Q(category=FinanceEntry.FIXKOSTEN)
    ).aggregate(total=Sum("amount"))["total"] or 0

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
def finance_add(request):
    if request.method == "POST":
        form = FinanceEntryForm(request.POST, instance=FinanceEntry(user=request.user))
        if form.is_valid():
            form.save()
            return redirect("finanzen:list")
    else:
        form = FinanceEntryForm(initial={"timestamp": timezone.now()})
    return render(request, "finanzen/finance_form.html", {"form": form})


@login_required
def finance_edit(request, pk):
    entry = get_object_or_404(FinanceEntry, pk=pk, user=request.user)
    if request.method == "POST":
        form = FinanceEntryForm(request.POST, instance=entry)
        if form.is_valid():
            form.save()
            return redirect("finanzen:list")
    else:
        form = FinanceEntryForm(instance=entry)
    return render(request, "finanzen/finance_form.html", {"form": form, "entry": entry})


@require_POST
@login_required
def finance_delete(request, pk):
    entry = get_object_or_404(FinanceEntry, pk=pk, user=request.user)
    entry.delete()
    return redirect("finanzen:list")
