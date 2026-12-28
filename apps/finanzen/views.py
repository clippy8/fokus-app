from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import importer, paypal
from .balances import CASH_NUMBER, build_chart, cash_balance, cash_count, cash_entries
from .exporter import csv_response
from .forms import (
    CashCountForm, DepotPositionEditForm, DepotPositionForm, FinanceEntryForm, FinanceExportForm, FinanceImportForm,
)
from .models import AccountBalance, DepotPosition, FinanceEntry
from .quotes import QuoteError, search_instruments
from .services import build_depot_context
from .sources import build_source_context, source_names

MIN_SEARCH_LENGTH = 3
MAX_SUGGESTIONS = 8

TRANSFERS = "umbuchungen"
# In the order they are shown.
GROUP_META = {
    FinanceEntry.FIXKOSTEN: {"label": "Fixkosten", "icon": "bi-receipt", "color": "#6b7280"},
    FinanceEntry.AUSGABEN: {"label": "Ausgaben", "icon": "bi-cart", "color": "#c2293f"},
    FinanceEntry.EINNAHMEN: {"label": "Einnahmen", "icon": "bi-graph-up-arrow", "color": "#178a4c"},
    TRANSFERS: {"label": "Umbuchungen", "icon": "bi-arrow-left-right", "color": "#2563eb"},
}
# The sections of the overview, by account.
SECTION_META = {
    FinanceEntry.GIRO: {"icon": "bi-bank", "color": "#178a4c"},
    FinanceEntry.VISA: {"icon": "bi-credit-card", "color": "#8b5cf6"},
    FinanceEntry.CASH: {"icon": "bi-cash-stack", "color": "#c26a12"},
    "paypal": {"icon": "bi-paypal", "color": "#2563eb"},
    "": {"icon": "bi-pencil", "color": "#6b7280"},
}
FORMAT_LABELS = {
    importer.GIRO: "Girokonto",
    importer.VISA: "Visakarte",
    importer.PAYPAL: "PayPal",
    importer.OVERVIEW: "Finanzübersicht",
}


def _without_paypal(entries):
    """What PayPal collects is among the bank's entries already."""
    return [e for e in entries if e.transaction_type not in paypal.TRANSACTION_TYPES]


def _linked_entries(user):
    entries = list(FinanceEntry.objects.filter(user=user))
    paypal.link_entries(entries)
    return entries


def _group_entries(entries):
    """{key of GROUP_META: entries}"""
    groups = {value: [] for value in GROUP_META}
    for entry in entries:
        groups[TRANSFERS if entry.is_transfer else entry.category].append(entry)
    return groups


def _account_entries(all_entries, account):
    if account == FinanceEntry.CASH:
        return cash_entries(all_entries)
    return [e for e in all_entries if e.account == account]


def _account_balances(user, account, entries):
    """A list, which is empty if the balance isn't known. For the cash, `balance_at`
    is when it was counted, but `balance` is the current one."""
    if account != FinanceEntry.CASH:
        return list(AccountBalance.objects.filter(user=user, account=account))
    count = cash_count(user)
    if not count and not entries:
        return []
    return [AccountBalance(
        account=account, name="Bargeld", balance=cash_balance(entries, count),
        balance_at=count.balance_at if count else None,
    )]


def _totals(groups):
    def total(*values):
        return sum((e.signed_amount for value in values for e in groups[value]), Decimal(0))

    return {
        "total_einnahmen": total(FinanceEntry.EINNAHMEN),
        "total_ausgaben": -total(FinanceEntry.FIXKOSTEN, FinanceEntry.AUSGABEN),
        "has_transfers": bool(groups[TRANSFERS]),
        "total_transfers": total(TRANSFERS),
        "saldo": total(*groups),
    }


@login_required
def finance_list(request):
    """The overview: one section per account, each with its own totals."""
    all_entries = _linked_entries(request.user)
    balances = []
    bank_entries = _without_paypal(all_entries)

    sections = []
    for account, label in [*FinanceEntry.ACCOUNT_CHOICES, ("", "Ohne Konto")]:
        entries = _account_entries(bank_entries, account)
        account_balances = _account_balances(request.user, account, entries) if account else []
        balances += account_balances
        if account or entries:
            sections.append({
                "value": account or "ohne",
                "label": label,
                "entries": entries,
                "page": f"finanzen:{account}" if account else "",
                "balances": account_balances,
                "balance": sum((b.balance for b in account_balances), Decimal(0)),
                **SECTION_META[account],
                **_totals(_group_entries(entries)),
            })
    history = paypal.build_history_context(all_entries)
    sections.insert(len(FinanceEntry.ACCOUNT_CHOICES), {
        "value": "paypal", "label": "PayPal", "page": "finanzen:paypal", **SECTION_META["paypal"], **history,
    })
    return render(request, "finanzen/overview.html", {
        "sections": sections,
        "balances": balances,
        "total_balance": sum((b.balance for b in balances), Decimal(0)),
        "chart": build_chart(request.user, all_entries),
    })


def _render_account(request, account):
    all_entries = _linked_entries(request.user)
    entries = _account_entries(all_entries, account)
    groups = _group_entries(entries)
    context = {
        "account": account,
        "title": dict(FinanceEntry.ACCOUNT_CHOICES)[account],
        "category_groups": [
            {
                "value": value, "entries": items, "count": len(items),
                "total": sum((e.signed_amount for e in items), Decimal(0)), **GROUP_META[value],
            }
            for value, items in groups.items() if items
        ],
        "balances": _account_balances(request.user, account, entries),
        "chart": build_chart(request.user, all_entries, account),
        **_totals(groups),
    }
    return render(request, "finanzen/account.html", context)


@login_required
def finance_giro(request):
    return _render_account(request, FinanceEntry.GIRO)


@login_required
def finance_visa(request):
    return _render_account(request, FinanceEntry.VISA)


@login_required
def finance_cash(request):
    return _render_account(request, FinanceEntry.CASH)


@login_required
def finance_cash_count(request):
    """Sets how much cash there is; it replaces the previous count."""
    count = cash_count(request.user) or AccountBalance(
        user=request.user, account=FinanceEntry.CASH, number=CASH_NUMBER, name="Bargeld",
    )
    if request.method == "POST":
        form = CashCountForm(request.POST, instance=count)
        if form.is_valid():
            form.save()
            return redirect("finanzen:bar")
    else:
        form = CashCountForm(instance=count, initial={"balance": None, "balance_at": timezone.now()})
    return render(request, "finanzen/cash_count_form.html", {"form": form})


def _requested_account(request):
    """The account page the user came from, given as ?konto=…"""
    account = request.GET.get("konto", "")
    return account if account in dict(FinanceEntry.ACCOUNT_CHOICES) else ""


def _entries_to_export(all_entries, account):
    if account == FinanceExportForm.PAYPAL:
        return paypal.build_history_context(all_entries)["entries"]
    entries = _without_paypal(all_entries)
    return entries if account == FinanceExportForm.ALL else _account_entries(entries, account)


@login_required
def finance_export(request):
    """Asks for the account and period, and answers the submitted form with the CSV.
    ?konto=… alone preselects the account."""
    is_submitted = "von" in request.GET or "bis" in request.GET
    if is_submitted:
        form = FinanceExportForm(request.GET)
    else:
        form = FinanceExportForm(initial={"konto": request.GET.get("konto", FinanceExportForm.ALL)})
    if is_submitted and form.is_valid():
        account, start, end = (form.cleaned_data[name] for name in ("konto", "von", "bis"))
        all_entries = _linked_entries(request.user)
        entries = [
            e for e in _entries_to_export(all_entries, account)
            if (not start or timezone.localdate(e.timestamp) >= start)
            and (not end or timezone.localdate(e.timestamp) <= end)
        ]
        if entries:
            title = "Alle Konten" if account == FinanceExportForm.ALL else dict(form.fields["konto"].choices)[account]
            period = "-".join([*(["ab", str(start)] if start else []), *(["bis", str(end)] if end else [])])
            return csv_response(entries, source_names(all_entries), title, period)
        form.add_error(None, "Für diese Auswahl gibt es keine Buchungen.")
    return render(request, "finanzen/finance_export.html", {"form": form})


@login_required
def paypal_history(request):
    return render(request, "finanzen/paypal.html", paypal.build_history_context(_linked_entries(request.user)))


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


def _list_url(request, entry):
    """The page that shows the entry."""
    if entry.transaction_type in paypal.TRANSACTION_TYPES and request.GET.get("konto") != "alle":
        return "finanzen:paypal"
    return f"finanzen:{_requested_account(request) or 'list'}"


@login_required
def finance_add(request):
    """Adds an entry to the cash. Those of the other accounts are imported."""
    if request.method == "POST":
        form = FinanceEntryForm(request.POST, instance=FinanceEntry(user=request.user, account=FinanceEntry.CASH))
        if form.is_valid():
            form.save()
            return redirect("finanzen:bar")
    else:
        form = FinanceEntryForm(initial={"timestamp": timezone.now()})
    return render(request, "finanzen/finance_form.html", {"form": form, "back_url": "finanzen:bar"})


def _import_summary(file_format, result):
    if file_format == importer.OVERVIEW:
        done = f"{result.created} {'Kontostand' if result.created == 1 else 'Kontostände'} übernommen."
    else:
        done = f"{result.created} {'Umsatz' if result.created == 1 else 'Umsätze'} importiert."
    parts = [f"{FORMAT_LABELS[file_format]}: {done}"]
    if result.duplicates:
        parts.append(f"{result.duplicates} schon {'aktuell' if file_format == importer.OVERVIEW else 'vorhanden'}.")
    if result.pending:
        parts.append(f"{result.pending} noch nicht gebucht und deshalb übersprungen.")
    if result.foreign_currency:
        parts.append(f"{result.foreign_currency} in Fremdwährung übersprungen.")
    if result.unknown_accounts:
        parts.append(f"{result.unknown_accounts} ohne IBAN oder Kartennummer übersprungen.")
    return " ".join(parts)


@login_required
def finance_import(request):
    form = FinanceImportForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        try:
            results = importer.import_files(
                request.user, [(file.name, file.read()) for file in form.cleaned_data["file"]]
            )
        except importer.ImportFileError as error:
            form.add_error("file", str(error))
        else:
            for file_format, result in results.items():
                messages.success(request, _import_summary(file_format, result))
            pages = [file_format for file_format in results if file_format != importer.OVERVIEW]
            return redirect(f"finanzen:{pages[0]}" if len(pages) == 1 else "finanzen:list")
    return render(request, "finanzen/finance_import.html", {"form": form})


@login_required
def finance_edit(request, pk):
    entry = get_object_or_404(FinanceEntry, pk=pk, user=request.user)
    if request.method == "POST":
        form = FinanceEntryForm(request.POST, instance=entry)
        if form.is_valid():
            form.save()
            return redirect(_list_url(request, entry))
    else:
        form = FinanceEntryForm(instance=entry)
    return render(request, "finanzen/finance_form.html", {"form": form, "entry": entry, "back_url": _list_url(request, entry)})


@require_POST
@login_required
def finance_delete(request, pk):
    entry = get_object_or_404(FinanceEntry, pk=pk, user=request.user)
    entry.delete()
    return redirect(_list_url(request, entry))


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
