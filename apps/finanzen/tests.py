import csv
import io
from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from . import paypal, quotes
from .balances import build_balance_histories, build_chart
from .models import AccountBalance, DepotPosition, FinanceEntry


class FinanceEntryModelTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="alice", password="pw")

    def test_saldo_calculation(self):
        now = timezone.now()
        FinanceEntry.objects.create(
            user=self.user, name="Gehalt", amount=Decimal("1000.00"), timestamp=now,
            category=FinanceEntry.EINNAHMEN,
        )
        FinanceEntry.objects.create(
            user=self.user, name="Miete", amount=Decimal("600.00"), timestamp=now,
            category=FinanceEntry.FIXKOSTEN,
        )
        FinanceEntry.objects.create(
            user=self.user, name="Netflix", amount=Decimal("10.00"), timestamp=now,
            category=FinanceEntry.AUSGABEN,
        )
        entries = FinanceEntry.objects.filter(user=self.user)
        self.assertEqual(entries.count(), 3)


class FinanceViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="alice", password="pw")
        self.other_user = User.objects.create_user(username="bob", password="pw")
        self.client.force_login(self.user)

    def test_list_only_shows_own_entries(self):
        FinanceEntry.objects.create(
            user=self.user, name="Netflix", amount=Decimal("10.00"), timestamp=timezone.now(),
            category=FinanceEntry.FIXKOSTEN,
        )
        FinanceEntry.objects.create(
            user=self.other_user, name="Spotify", amount=Decimal("5.00"), timestamp=timezone.now(),
            category=FinanceEntry.FIXKOSTEN,
        )
        response = self.client.get(reverse("finanzen:list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Netflix")
        self.assertNotContains(response, "Spotify")

    def test_add_entry(self):
        response = self.client.post(reverse("finanzen:add"), {
            "name": "Netflix",
            "tag": "Unterhaltung",
            "amount": "10.00",
            "timestamp": "2026-10-18T10:30",
            "category": FinanceEntry.FIXKOSTEN,
        })
        self.assertRedirects(response, reverse("finanzen:bar"))
        entry = FinanceEntry.objects.get(user=self.user)
        self.assertEqual(entry.account, FinanceEntry.CASH)
        self.assertEqual(entry.name, "Netflix")
        self.assertEqual(entry.tag, "Unterhaltung")
        self.assertEqual(entry.amount, Decimal("10.00"))
        self.assertEqual(entry.category, FinanceEntry.FIXKOSTEN)

    def test_cash_balance_follows_its_entries(self):
        cash = reverse("finanzen:bar")
        self.assertContains(self.client.get(cash), "Noch kein Bargeld erfasst")
        self.assertEqual(self.client.get(reverse("finanzen:list")).context["balances"], [])
        AccountBalance.objects.create(
            user=self.user, account="giro", number="DE00", name="StartKonto", balance=100, balance_at=timezone.now(),
        )
        for user, amount, category in (
            (self.user, "50.00", "einnahmen"), (self.user, "12.50", "ausgaben"), (self.other_user, "7.00", "einnahmen"),
        ):
            FinanceEntry.objects.create(
                user=user, name="Bar", amount=amount, timestamp=timezone.now(), category=category, account="bar",
            )
        self.assertContains(self.client.get(cash), "37,50 €")
        self.assertEqual(self.client.get(reverse("finanzen:list")).context["total_balance"], Decimal("137.50"))
        # It is separate from the other accounts.
        self.assertEqual(self.client.get(reverse("finanzen:giro")).context["category_groups"], [])
        spent = FinanceEntry.objects.get(user=self.user, category="ausgaben")
        self.assertRedirects(
            self.client.post(reverse("finanzen:delete", args=[spent.pk]) + "?konto=bar"), cash
        )
        self.assertContains(self.client.get(cash), "50,00 €")

    def bank_cash_entry(self, amount, category, text, day, **fields):
        moment = timezone.make_aware(datetime(2026, 2, day))
        return FinanceEntry.objects.create(**{
            "user": self.user, "name": text[:50], "amount": amount, "category": category, "timestamp": moment,
            "account": "giro", "booking_date": moment.date(), "booking_text": text,
            "transaction_type": "Bargeldein-/auszahlung", "import_key": text, **fields,
        })

    def cash(self):
        return self.client.get(reverse("finanzen:bar")).context

    def test_withdrawals_and_deposits_move_cash(self):
        self.bank_cash_entry(200, "ausgaben", "BARGELDAUSZAHLUNG KARTE 2 07.02.2026 13:45 Jena", 9)
        self.assertEqual(self.cash()["balances"][0].balance, 200)
        self.bank_cash_entry(50, "einnahmen", "BARGELDEINZAHLUNG KARTE 2", 12)
        context = self.cash()
        self.assertEqual(context["balances"][0].balance, 150)
        self.assertEqual((context["total_einnahmen"], context["total_ausgaben"], context["total_transfers"]), (0, 0, 150))
        # At the time of the withdrawal, not of the booking.
        withdrawal = context["category_groups"][0]["entries"][1]
        self.assertEqual(f"{timezone.localtime(withdrawal.timestamp):%d.%m. %H:%M}", "07.02. 13:45")
        giro = self.client.get(reverse("finanzen:giro")).context
        self.assertEqual((giro["total_einnahmen"], giro["total_ausgaben"], giro["total_transfers"]), (0, 0, -150))
        # Each booking is exported once, and nothing was stored for the cash.
        rows = self.client.get(reverse("finanzen:export"), {"konto": "alle", "von": ""}).content.decode().splitlines()
        self.assertEqual(len(rows), 3)
        rows = self.client.get(reverse("finanzen:export"), {"konto": "bar", "von": ""}).content.decode().splitlines()
        self.assertEqual(len(rows), 3)
        self.assertIn("Umbuchung;50", rows[1].replace("-", ""))
        self.assertEqual(FinanceEntry.objects.count(), 2)

    def test_transfer_that_mentions_cash_is_no_deposit(self):
        self.bank_cash_entry(1000, "einnahmen", "Eltern Uebertrag Bargeld", 9, transaction_type="Überweisung")
        self.assertEqual(self.cash()["balances"], [])

    def test_deposited_money_was_there_before(self):
        self.bank_cash_entry(1000, "einnahmen", "BARGELDEINZAHLUNG KARTE 2", 12)
        self.assertEqual(self.cash()["balances"][0].balance, 0)
        self.assertEqual(
            [balance for _, balance in build_balance_histories(self.user)["bar"]], [1000, 0]
        )

    def test_counted_cash(self):
        self.bank_cash_entry(1000, "einnahmen", "BARGELDEINZAHLUNG KARTE 2", 12)
        url = reverse("finanzen:bar-count")
        self.assertContains(self.client.post(url, {"balance": "-1", "balance_at": "2026-03-01T12:00"}), "nicht negativ")
        for amount in ("70", "80"):
            self.assertRedirects(
                self.client.post(url, {"balance": amount, "balance_at": "2026-03-01T12:00"}), reverse("finanzen:bar")
            )
        self.assertEqual(AccountBalance.objects.count(), 1)
        for amount, day in ((5, 28), (20, 60)):  # before and after the count
            FinanceEntry.objects.create(
                user=self.user, name="Bäcker", amount=amount, category="ausgaben", account="bar",
                timestamp=timezone.make_aware(datetime(2026, 1, 31) + timedelta(days=day)),
            )
        self.assertEqual(self.cash()["balances"][0].balance, 60)
        self.assertEqual(self.client.get(reverse("finanzen:list")).context["total_balance"], 60)
        self.assertEqual(
            [balance for _, balance in build_balance_histories(self.user)["bar"]], [1085, 85, 80, 60]
        )

    def test_balance_history_of_the_bank_account(self):
        AccountBalance.objects.create(
            user=self.user, account="giro", number="DE00", name="StartKonto", balance=100,
            balance_at=timezone.make_aware(datetime(2026, 2, 10, 12)),
        )
        for amount, category, day in ((30, "ausgaben", 5), (50, "einnahmen", 9), (10, "ausgaben", 11)):
            self.bank_cash_entry(amount, category, f"Buchung {day}", day, transaction_type="Überweisung")
        self.assertEqual(
            [(day.day, balance) for day, balance in build_balance_histories(self.user)["giro"]],
            [(4, 80), (5, 50), (9, 100), (11, 90)],
        )

    def test_chart_with_card_top_ups(self):
        for account, balance in (("giro", 300), ("visa", 160)):
            AccountBalance.objects.create(
                user=self.user, account=account, number=account, name=account, balance=balance,
                balance_at=timezone.make_aware(datetime(2026, 2, 25)),
            )

        def top_up(amount, day):
            self.bank_cash_entry(
                amount, "ausgaben", f"Karte 401849XXXXXX1111 {day}", day, transaction_type="Überweisung"
            )

        def card(amount, category, day, text):
            self.bank_cash_entry(
                amount, category, text, day, account="visa", transaction_type="Kreditkarte", import_key=f"{day}",
            )

        card(10, "ausgaben", 2, "Shop")
        top_up(50, 5)
        card(50, "einnahmen", 7, "Einzahlung Guthaben")
        top_up(100, 20)  # the card's side of it wasn't imported
        self.assertEqual(
            [(day.day, balance) for day, balance in build_balance_histories(self.user)["visa"]],
            [(1, 20), (2, 10), (7, 60), (20, 160)],
        )
        chart = build_chart(self.user, list(FinanceEntry.objects.filter(user=self.user)))
        # It begins when both accounts are known, and top-ups don't change the total.
        self.assertEqual({p["balance"] for p in chart["points"]}, {460.0})
        self.assertEqual(chart["points"][0]["day"], "2026-02-04")
        for page in ("list", "giro", "visa"):
            self.assertContains(self.client.get(reverse(f"finanzen:{page}")), "balance-chart-data")
        self.assertNotContains(self.client.get(reverse("finanzen:bar")), "balance-chart-data")
        self.assertEqual(FinanceEntry.objects.count(), 4)

    def test_cannot_edit_other_users_entry(self):
        entry = FinanceEntry.objects.create(
            user=self.other_user, name="Spotify", amount=Decimal("5.00"), timestamp=timezone.now(),
            category=FinanceEntry.FIXKOSTEN,
        )
        response = self.client.get(reverse("finanzen:edit", kwargs={"pk": entry.pk}))
        self.assertEqual(response.status_code, 404)

    def test_delete_entry(self):
        entry = FinanceEntry.objects.create(
            user=self.user, name="Netflix", amount=Decimal("10.00"), timestamp=timezone.now(),
            category=FinanceEntry.FIXKOSTEN,
        )
        response = self.client.post(reverse("finanzen:delete", kwargs={"pk": entry.pk}))
        self.assertEqual(response.status_code, 302)
        self.assertFalse(FinanceEntry.objects.filter(pk=entry.pk).exists())


class FinanceImportTests(TestCase):
    HEADER = (
        "Buchungstag;Wertstellung;Umsatzart;Buchungstext;Betrag;Währung;IBAN Kontoinhaber;Kategorie;"
        "Sender;Empfänger;Verwendungszweck"
    )
    PENDING = ";;Überweisung;Max Muster Überweisung;-1000;EUR;DE00;;;Max Muster;"
    CARD = "21.12.2026;22.12.2026;Lastschrift;Markt//Jena/DE 2026-12-18T10:11:59 KFN 2;-1,9;EUR;DE00;;;Markt Jena;"
    INCOME = "01.12.2026;01.12.2026;Überweisung;Firma Gehalt;1.550,25;EUR;DE00;;Firma;Max Muster;Gehalt"

    def setUp(self):
        self.user = User.objects.create_user(username="alice", password="pw")
        self.client.force_login(self.user)

    def upload(self, *rows, header=HEADER, encoding="utf-8-sig"):
        content = "\r\n".join([header, *rows]).encode(encoding)
        return self.client.post(
            reverse("finanzen:import"), {"file": SimpleUploadedFile("umsatz.csv", content)}, follow=True
        )

    def test_import_fills_all_fields(self):
        response = self.upload(self.PENDING, self.CARD, self.INCOME)
        self.assertContains(response, "2 Umsätze importiert. 1 noch nicht gebucht")
        card, income = FinanceEntry.objects.filter(user=self.user)
        self.assertEqual((card.name, card.amount, card.category), ("Markt Jena", Decimal("1.90"), "ausgaben"))
        self.assertEqual(timezone.localtime(card.timestamp).isoformat(), "2026-12-18T10:11:59+01:00")
        self.assertEqual((str(card.booking_date), str(card.value_date)), ("2026-12-21", "2026-12-22"))
        self.assertEqual(card.transaction_type, "Lastschrift")
        self.assertIn("KFN 2", card.booking_text)
        self.assertEqual((income.name, income.amount, income.category), ("Firma", Decimal("1550.25"), "einnahmen"))
        self.assertEqual(timezone.localtime(income.timestamp).isoformat(), "2026-12-01T00:00:00+01:00")

    def test_credit_card_export(self):
        header = (
            "Buchungstag;Umsatz;Buchungstext;Betrag;Währung;Betrag Ursprung;Währung Ursprung;"
            "Belastete Kreditkarte;Kategorie"
        )
        rows = [
            ";21.12.2026;Einzahlung Guthaben;1000,00;EUR;;;4018 XXXX;",
            "07.12.2026;06.12.2026;SHOP, OSLO, NOR;-3,99;EUR;-3,99;EUR;4018 XXXX;",
            "27.11.2026;26.11.2026;SERVICE, US;-21,42;EUR;-23,8;USD;4018 XXXX;",
            "29.10.2026;29.10.2026;Einzahlung Guthaben;500;EUR;500;EUR;4018 XXXX;",
        ]
        self.assertContains(self.upload(*rows, header=header), "3 Umsätze importiert. 1 noch nicht gebucht")
        self.assertContains(self.upload(*rows, header=header), "3 schon vorhanden.")
        shop, service, deposit = FinanceEntry.objects.all()
        self.assertEqual((shop.name, shop.amount, shop.category), ("SHOP, OSLO, NOR", Decimal("3.99"), "ausgaben"))
        self.assertEqual(timezone.localtime(shop.timestamp).isoformat(), "2026-12-06T00:00:00+01:00")
        self.assertEqual((str(shop.booking_date), shop.transaction_type), ("2026-12-07", "Kreditkarte"))
        self.assertEqual((shop.original_amount, shop.original_currency), (None, ""))
        self.assertEqual((service.original_amount, service.original_currency), (Decimal("23.80"), "USD"))
        self.assertEqual((deposit.amount, deposit.category), (Decimal("500.00"), "einnahmen"))

    def test_import_key_is_stable(self):
        # A changed key would import everything users already have a second time.
        self.upload(self.INCOME)
        self.assertEqual(FinanceEntry.objects.get().import_key, "585c4dfafaa5821cf6c604ccf5dc89dcd185c3f91f835379032f2edefe8c91cd")

    def test_reimport_skips_known_even_if_edited(self):
        self.upload(self.CARD)
        FinanceEntry.objects.update(name="Einkauf", amount=5, category=FinanceEntry.FIXKOSTEN)
        self.assertContains(self.upload(self.CARD, self.INCOME), "1 Umsatz importiert. 1 schon vorhanden.")
        self.assertEqual(FinanceEntry.objects.count(), 2)

    def test_identical_bookings_in_one_file_are_kept(self):
        self.upload(self.INCOME, self.INCOME)
        self.upload(self.INCOME, self.INCOME)
        self.assertEqual(FinanceEntry.objects.count(), 2)

    def test_same_file_for_another_user(self):
        self.upload(self.CARD)
        self.client.force_login(User.objects.create_user(username="bob", password="pw"))
        self.upload(self.CARD)
        self.assertEqual(FinanceEntry.objects.count(), 2)

    def test_windows_encoding_and_foreign_currency(self):
        response = self.upload(self.INCOME, self.CARD.replace("EUR", "USD"), encoding="cp1252")
        self.assertContains(response, "1 Umsatz importiert. 1 in Fremdwährung übersprungen.")
        self.assertEqual(FinanceEntry.objects.get().transaction_type, "Überweisung")

    def test_errors_import_nothing(self):
        without_amount = "Buchungstag;Wertstellung;Umsatzart;Buchungstext"
        self.assertContains(self.upload("21.12.2026;;;x", header=without_amount), "fehlen diese Spalten: Betrag")
        self.assertContains(self.upload(self.INCOME, self.CARD.replace("-1,9", "abc")), "Zeile 3: „abc“")
        self.assertContains(self.upload(self.INCOME, self.CARD.replace("21.12", "41.12")), "kein gültiges Datum")
        self.assertContains(self.upload(header=""), "fehlen diese Spalten")
        self.assertEqual(FinanceEntry.objects.count(), 0)


class AccountImportTests(TestCase):
    CARD_HEADER = (
        "Buchungstag;Umsatz;Buchungstext;Betrag;Währung;Betrag Ursprung;Währung Ursprung;"
        "Belastete Kreditkarte;Kategorie"
    )
    OVERVIEW_HEADER = (
        "Name des Instituts;Produkt;Kundennummer;Produktinhaber;IBAN;BIC;Produktwährung;Unterkontobezeichnung;"
        "Saldo;Saldenwährung;Saldo in EUR;Aktueller Stand;Karteninhaber;Kartennummer;Kartenkontolimit in EUR;"
        "IBAN Verrechnungskonto;Saldenstichtag"
    )
    TOP_UP = (
        "21.12.2026;21.12.2026;Überweisung;Max Muster DE88 55200-79 Karte 40184 9XXXXXX1111 End-to-End-Ref.: M;-1000;"
        "EUR;DE00;;;Max Muster;55200-79 Karte 401849XXXXXX1111"
    )

    def setUp(self):
        self.user = User.objects.create_user(username="alice", password="pw")
        self.client.force_login(self.user)
        self.giro = self.file("giro.csv", FinanceImportTests.HEADER, self.TOP_UP, FinanceImportTests.INCOME)
        self.visa = self.file(
            "visa.csv", self.CARD_HEADER,
            "22.12.2026;21.12.2026;Einzahlung Guthaben;1000;EUR;1000;EUR;4018 49XX XXXX 1111;",
            "07.12.2026;06.12.2026;SHOP, OSLO, NOR;-3,99;EUR;-3,99;EUR;4018 49XX XXXX 1111;",
        )

    def file(self, name, *rows):
        return name, "\r\n".join(rows).encode("utf-8-sig")

    def overview(self, balance="1.268,12", at="25.12.2026 23:16"):
        return self.file(
            "uebersicht.csv", self.OVERVIEW_HEADER,
            f"Bank;StartKonto;1;Max;DE00;X;EUR;;{balance};EUR;{balance};{at};;;;;",
            f"Bank;Young Visa;1;Max;;;EUR;;-12,40;EUR;-12,40;{at};Max;401849XXXXXX1111;600,00;DE00;",
        )

    def upload(self, *files):
        uploads = [SimpleUploadedFile(name, content) for name, content in files]
        return self.client.post(reverse("finanzen:import"), {"file": uploads}, follow=True)

    def names(self, page):
        context = self.client.get(reverse(f"finanzen:{page}")).context
        return {group["value"]: [e.name for e in group["entries"]] for group in context["category_groups"]}, context

    def test_all_files_at_once(self):
        response = self.upload(self.giro, self.visa, self.overview())
        self.assertRedirects(response, reverse("finanzen:list"))
        for message in ("Girokonto: 2 Umsätze", "Visakarte: 2 Umsätze", "Finanzübersicht: 2 Kontostände"):
            self.assertContains(response, message)

        groups, context = self.names("giro")
        self.assertEqual(groups, {"einnahmen": ["Firma"], "umbuchungen": ["Max Muster"]})
        self.assertEqual((context["total_ausgaben"], context["saldo"]), (0, Decimal("550.25")))
        self.assertEqual([b.balance for b in context["balances"]], [Decimal("1268.12")])
        groups, context = self.names("visa")
        self.assertEqual(groups, {"ausgaben": ["SHOP, OSLO, NOR"], "umbuchungen": ["Einzahlung Guthaben"]})
        self.assertEqual((context["total_einnahmen"], context["saldo"]), (0, Decimal("996.01")))
        self.assertEqual(
            [(b.balance, b.credit_limit) for b in context["balances"]], [(Decimal("-12.40"), Decimal("600"))]
        )

    def test_overview_is_grouped_by_account(self):
        self.upload(self.giro, self.visa, self.overview())
        payment = FinanceEntry.objects.create(
            user=self.user, name="Shop", amount=5, timestamp=timezone.now(), category="ausgaben",
            transaction_type=paypal.PAYMENT, import_key="p",
        )
        response = self.client.get(reverse("finanzen:list"))
        sections = {s["value"]: s for s in response.context["sections"]}
        self.assertEqual(list(sections), ["giro", "visa", "bar", "paypal"])
        self.assertEqual([len(s["entries"]) for s in sections.values()], [2, 2, 0, 1])
        self.assertEqual(
            [(s["total_einnahmen"], s["total_ausgaben"]) for s in sections.values()],
            [(Decimal("1550.25"), 0), (0, Decimal("3.99")), (0, 0), (0, 5)],
        )
        self.assertEqual([b.name for b in response.context["balances"]], ["StartKonto", "Young Visa"])
        self.assertEqual(response.context["total_balance"], Decimal("1255.72"))
        self.assertContains(response, "1.255,72 €")
        # Each account is listed once, with its balance.
        for text in ("StartKonto", "Young Visa", "1.268,12 €", "-12,40 €"):
            self.assertContains(response, text, count=1)

        FinanceEntry.objects.create(
            user=self.user, name="Bar", amount=2, timestamp=timezone.now(), category="ausgaben",
        )
        sections = self.client.get(reverse("finanzen:list")).context["sections"]
        self.assertEqual([s["label"] for s in sections], ["Girokonto", "Visakarte", "Bargeld", "PayPal", "Ohne Konto"])
        # Deleting from the overview returns to it.
        url = reverse("finanzen:delete", args=[payment.pk]) + "?konto=alle"
        self.assertRedirects(self.client.post(url), reverse("finanzen:list"))

    def test_redirects_to_the_imported_account(self):
        self.assertRedirects(self.upload(self.giro), reverse("finanzen:giro"))
        self.assertRedirects(self.upload(self.visa, self.overview()), reverse("finanzen:visa"))

    def test_only_a_newer_overview_changes_balances(self):
        self.upload(self.overview())
        self.assertContains(self.upload(self.overview("1,00", "24.12.2026 10:00")), "2 schon aktuell")
        self.assertEqual(AccountBalance.objects.get(account="giro").balance, Decimal("1268.12"))
        self.upload(self.overview("5,00", "26.12.2026 10:00"))
        self.assertEqual(AccountBalance.objects.get(account="giro").balance, Decimal("5"))
        self.assertEqual(AccountBalance.objects.count(), 2)

    def test_error_in_one_file_imports_nothing(self):
        response = self.upload(self.giro, self.overview(), self.file("kaputt.csv", "a;b", "1;2"))
        self.assertContains(response, "kaputt.csv: In der Datei fehlen diese Spalten")
        self.assertEqual((FinanceEntry.objects.count(), AccountBalance.objects.count()), (0, 0))

    def test_reimport_completes_entries_of_earlier_versions(self):
        self.upload(self.giro)
        FinanceEntry.objects.update(purpose="", tag="Meins")
        self.upload(self.giro)
        entry = FinanceEntry.objects.get(name="Firma")
        self.assertEqual((entry.purpose, entry.tag), ("Gehalt", "Meins"))

    def test_export_and_delete_stay_on_the_account(self):
        self.upload(self.giro, self.visa)
        content = self.client.get(reverse("finanzen:export"), {"konto": "visa", "von": ""}).content.decode("utf-8-sig")
        self.assertIn("SHOP, OSLO, NOR", content)
        self.assertNotIn("Gehalt", content)
        entry = FinanceEntry.objects.get(name="Firma")
        url = reverse("finanzen:delete", args=[entry.pk]) + "?konto=giro"
        self.assertRedirects(self.client.post(url), reverse("finanzen:giro"))

    def test_balances_are_private(self):
        self.upload(self.overview())
        self.client.force_login(User.objects.create_user(username="bob", password="pw"))
        response = self.client.get(reverse("finanzen:list"))
        self.assertContains(response, "Noch keine Kontostände")
        self.assertNotContains(response, "StartKonto")


class PayPalImportTests(TestCase):
    HEADER = (
        '"Datum","Uhrzeit","Zeitzone","Name","Typ","Status","Währung","Brutto","Gebühr","Netto",'
        '"Transaktionscode","Zugehöriger Transaktionscode","Artikelbezeichnung","Betreff","Auswirkung auf Guthaben"'
    )

    def setUp(self):
        self.user = User.objects.create_user(username="alice", password="pw")
        self.client.force_login(self.user)

    def row(self, code, net, name="", kind="Handyzahlung", day="08.09.2026", parent="", status="Abgeschlossen",
            currency="EUR", effect="Soll"):
        values = [day, "19:49:44", "CEST", name, kind, status, currency, net, "0,00", net, code, parent, "", "", effect]
        return ",".join(f'"{value}"' for value in values)

    def funding(self, parent, amount, day="08.09.2026"):
        return self.row(
            f"BANK{parent}", amount, kind="Bankgutschrift auf PayPal-Konto ", day=day, parent=parent,
            status="Ausstehend", effect="Haben",
        )

    def upload(self, *rows, header=HEADER):
        file = SimpleUploadedFile("x.csv", "\r\n".join([header, *rows]).encode("utf-8-sig"))
        return self.client.post(reverse("finanzen:import"), {"file": file}, follow=True)

    def upload_bank(self, *debits):
        rows = [
            f"{day};{day};Lastschrift;PayPal Europe 10529/. {text};-{amount};EUR;DE00;;;PayPal Europe S.a.r.l.;"
            for day, amount, text in debits
        ]
        return self.upload(*rows, header=FinanceImportTests.HEADER)

    def account(self):
        """What the account page shows: (saldo, {pk: linked PayPal name})."""
        context = self.client.get(reverse("finanzen:giro")).context
        linked = {
            e.booking_text: (e.paypal_transfer.payment or e.paypal_transfer).name if e.paypal_transfer else None
            for group in context["category_groups"] for e in group["entries"]
        }
        return context["saldo"], list(linked.values()), linked

    def history(self):
        return self.client.get(reverse("finanzen:paypal"))

    def test_import_order_does_not_matter(self):
        rows = [
            self.row("A", "-48,00", "Wildkraut GmbH"), self.funding("A", "48,00"),
            self.row("B", "99,00", "Bob", effect="Haben"), self.row("C", "-1,99", "Google"),
        ]
        bank = ("10.09.2026", "48", "Wildkrau t GmbH, Ihr Einkauf")
        for paypal_first in (True, False):
            with self.subTest(paypal_first=paypal_first):
                FinanceEntry.objects.all().delete()
                if paypal_first:
                    self.assertContains(self.upload(*rows), "3 Umsätze importiert.")
                    self.assertContains(self.history(), "Kontobuchung nicht vorhanden")
                    self.upload_bank(bank)
                else:
                    self.upload_bank(bank)
                    self.upload(*rows)
                self.assertContains(self.upload(*rows), "0 Umsätze importiert. 3 schon vorhanden.")
                self.assertEqual(self.account()[:2], (Decimal("-48.00"), ["Wildkraut GmbH"]))
                history = self.history()
                self.assertContains(history, "gebucht am 10.09.2026")
                self.assertEqual(len(history.context["entries"]), 3)
                self.assertEqual(history.context["total_ausgaben"], Decimal("49.99"))
                self.assertEqual(history.context["from_bank"], Decimal("48.00"))
                self.assertEqual(history.context["balance_change"], Decimal("97.01"))

    def test_statement_report_overlapping_with_activity_report(self):
        header = (
            '"Datum","Uhrzeit","Zeitzone","Beschreibung","Währung","Brutto","Entgelt","Netto","Guthaben",'
            '"Transaktionscode","Absender E-Mail-Adresse","Name","Name der Bank","Zugehöriger Transaktionscode"'
        )

        def row(kind, net, code, name="", parent=""):
            values = ["08.09.2026", "19:49:44", "Europe/Berlin", kind, "EUR", net, "0,00", net, "9,00", code, "",
                      name, "", parent]
            return ",".join(f'"{value}"' for value in values)

        statement = [
            row("PayPal Express-Zahlung", "-48,00", "A", "Shop"),
            row("Bankgutschrift auf PayPal-Konto", "48,00", "BANKA", parent="A"),
            row("Handyzahlung", "10,50", "B", "Bob"),
        ]
        activity = [self.row("A", "-48,00", "Shop"), self.funding("A", "48,00")]
        self.assertContains(self.upload(*statement, header=header), "2 Umsätze importiert.")
        self.assertContains(self.upload(*activity), "0 Umsätze importiert. 1 schon vorhanden.")
        self.assertContains(self.upload(*statement, header=header), "0 Umsätze importiert. 2 schon vorhanden.")
        context = self.history().context
        self.assertEqual((context["from_bank"], context["balance_change"]), (Decimal("48.00"), Decimal("10.50")))
        self.assertEqual(FinanceEntry.objects.get(name="Bob").booking_text, "Handyzahlung")

    def test_partly_paid_from_balance(self):
        self.upload(self.row("A", "-48,00", "Shop"), self.funding("A", "30,00"))
        self.upload_bank(("10.09.2026", "30", ""))
        self.assertEqual(self.account()[:2], (Decimal("-30.00"), ["Shop"]))
        self.assertEqual(self.history().context["balance_change"], Decimal("-18.00"))

    def test_same_amount_is_told_apart_by_name(self):
        self.upload_bank(("10.09.2026", "5", ", Ihr Ei nkauf bei"), ("10.09.2026", "5", "St eam, Ihr Einkauf"))
        self.upload(
            self.row("A", "-5,00", "Bob"), self.funding("A", "5,00"),
            self.row("B", "-5,00", "Steam"), self.funding("B", "5,00"),
        )
        linked = self.account()[2]
        self.assertEqual(linked["PayPal Europe 10529/. St eam, Ihr Einkauf"], "Steam")
        self.assertEqual(linked["PayPal Europe 10529/. , Ihr Ei nkauf bei"], "Bob")

    def test_late_debits_are_not_linked(self):
        self.upload_bank(("30.09.2026", "7", ""))
        self.upload(self.row("B", "-7,00", "Eve"), self.funding("B", "7,00"))
        self.assertEqual(self.account()[1], [None])

    def test_withdrawal_to_bank(self):
        self.upload(self.row("W", "-99,00", kind="Vom Nutzer eingeleitete Abbuchung"))
        self.upload(
            "10.09.2026;10.09.2026;Überweisung;PayPal Europe ABBUCHUNG;99;EUR;DE00;;PayPal Europe;;",
            header=FinanceImportTests.HEADER,
        )
        self.assertEqual(self.account()[:2], (Decimal("99.00"), ["Vom Nutzer eingeleitete Abbuchung"]))
        history = self.history()
        self.assertContains(history, "aufs Konto ausgezahlt, gebucht am 10.09.2026")
        self.assertEqual(history.context["total_ausgaben"], 0)

    def test_authorisations_and_open_payments_are_skipped(self):
        response = self.upload(
            self.row("A", "-5,00", "Shop", kind="Allgemeine Autorisierung", effect="Memo"),
            self.row("B", "-6,00", "Shop", status="Ausstehend"), self.funding("B", "6,00"),
        )
        self.assertContains(response, "0 Umsätze importiert. 1 noch nicht gebucht")
        self.assertEqual(FinanceEntry.objects.count(), 0)

    def test_foreign_currency_uses_converted_euros(self):
        self.upload(
            self.row("A", "-23,80", "Service", currency="USD"),
            self.row("C1", "-20,23", kind="Allgemeine Währungsumrechnung", parent="A"),
            self.row("C2", "23,80", kind="Allgemeine Währungsumrechnung", parent="A", currency="USD"),
        )
        entry = FinanceEntry.objects.get()
        self.assertEqual((entry.amount, entry.original_amount, entry.original_currency),
                         (Decimal("20.23"), Decimal("23.80"), "USD"))

    def test_history_is_private_and_editing_returns_to_it(self):
        self.upload(self.row("A", "-5,00", "Shop"))
        entry = FinanceEntry.objects.get()
        self.assertContains(self.client.get(reverse("finanzen:edit", args=[entry.pk])), reverse("finanzen:paypal"))
        self.assertRedirects(
            self.client.post(reverse("finanzen:delete", args=[entry.pk])), reverse("finanzen:paypal")
        )
        self.upload(self.row("A", "-5,00", "Shop"))
        self.client.force_login(User.objects.create_user(username="bob", password="pw"))
        self.assertNotContains(self.history(), "Shop")


class SourceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="alice", password="pw")
        self.client.force_login(self.user)

    def entry(self, name, text="", kind="Lastschrift", amount="5", day=10, **fields):
        moment = timezone.make_aware(datetime(2026, 9, day))
        return FinanceEntry.objects.create(**{
            "user": self.user, "name": name, "booking_text": text, "transaction_type": kind, "timestamp": moment,
            "booking_date": moment.date(), "amount": Decimal(amount), "category": "ausgaben", **fields,
        })

    def source(self, entry):
        return self.client.get(reverse("finanzen:source", args=[entry.pk])).context

    def assertSameSource(self, name, *entries):
        for entry in entries:
            context = self.source(entry)
            self.assertEqual(context["name"], name)
            self.assertCountEqual(context["entries"], entries)

    def test_shop_spellings_are_grouped(self):
        time = "2026-09-08T10:11:59 KFN 2"
        self.assertSameSource(
            "NETTO MARKEN-DISCOU",
            self.entry("NETTO MARKEN-DISCOU JENA DE", f"NETTO MARKEN-DISCOU//JENA/DE {time}"),
            self.entry("NETTO MARKEN-DISCOU HAUPTSTR.", f"NETTO MARKEN-DISCOU/HAUPTSTR. {time}"),
        )
        self.assertSameSource(
            "REWE",
            self.entry("REWE SAGT DANKE. 1 Jena", f"REWE SAGT DANKE. 1/Jena {time}"),
            self.entry("REWE SAGT DANKE. 22 Emil", f"REWE SAGT DANKE. 22/Emil {time}"),
        )
        self.assertSameSource("MCDONALDS", self.entry("00782 MCDONALDS JENA", f"00782 MCDONALDS//JENA/DE {time}"))

    def test_credit_card_texts_are_grouped(self):
        self.assertSameSource(
            "OPENAI",
            self.entry("x", "OPENAI *CHATGPT SUBSCR, OPENAI.COM, USA", "Kreditkarte"),
            self.entry("y", "OPENAI, OPENAI.COM, USA", "Kreditkarte"),
        )

    def test_paypal_recipient_is_read_from_the_bank_text(self):
        def debit(text):
            return self.entry("PayPal Europe S.a.r.l.", f"PayPal Europe S.a.r.l. 1051/PP.7450.PP/. {text} End-to-End-Ref.: 1")

        self.assertSameSource(
            "Google Payment Ireland Limited",
            debit("Google P ayment Ireland Limited, Ihr Einkauf  bei Google Payment Ireland Limi ted"),
            debit("Google P ayment Ireland Limited, I hr Einkauf b ei Google Payment Ireland Limited"),
            self.entry("Google Payment Ireland Ltd.", kind="PayPal"),
        )
        self.assertSameSource("PayPal (Empfänger unbekannt)", debit(", Ihr Ei nkauf bei"))

    def test_linked_paypal_payment_counts_once(self):
        payment = self.entry("Bob", kind="PayPal", day=8, amount="48", import_key="p")
        self.entry("Bob", kind="PayPal-Umbuchung", day=8, amount="30", category="einnahmen",
                   import_key=paypal.transfer_key("p"))
        debit = self.entry("PayPal Europe", "PayPal Europe /. , Ihr Ei nkauf bei", amount="30")
        for entry in (payment, debit):
            context = self.source(entry)
            self.assertEqual((context["name"], context["entries"]), ("Bob", [payment]))
            self.assertEqual(context["total_ausgaben"], Decimal("48"))

    def test_manual_entries_and_totals(self):
        spent = self.entry("Bob", kind="")
        received = self.entry("bob ", kind="", amount="7", category="einnahmen")
        self.entry("Eve", kind="")
        context = self.source(spent)
        self.assertCountEqual(context["entries"], [spent, received])
        self.assertEqual((context["total_ausgaben"], context["total_einnahmen"]), (Decimal("5"), Decimal("7")))
        self.assertContains(self.client.get(reverse("finanzen:list")), reverse("finanzen:source", args=[spent.pk]))

    def test_other_users_entries_are_inaccessible(self):
        entry = self.entry("Bob")
        self.client.force_login(User.objects.create_user(username="bob", password="pw"))
        self.assertEqual(self.client.get(reverse("finanzen:source", args=[entry.pk])).status_code, 404)


class ExportTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="alice", password="pw")
        self.client.force_login(self.user)

    def entry(self, name, amount="5", day=10, user=None, **fields):
        fields = {"category": FinanceEntry.AUSGABEN, **fields}
        return FinanceEntry.objects.create(
            user=user or self.user, name=name, amount=Decimal(amount),
            timestamp=timezone.make_aware(datetime(2026, 12, day, 9, 30)), **fields,
        )

    def export(self, url):
        response = self.client.get(url)
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertTrue(response.content.startswith(b"\xef\xbb\xbf"))
        return list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"), newline=""), delimiter=";"))

    def test_export_of_everything(self):
        self.entry("Gehalt", "1234.50", day=11, category=FinanceEntry.EINNAHMEN)
        self.entry("Bäcker; Müller", "2.30", tag="Essen")
        self.entry("Im PayPal-Verlauf", transaction_type=paypal.PAYMENT)
        self.entry("Fremd", user=User.objects.create_user(username="bob", password="pw"))
        rows = self.export(reverse("finanzen:export") + "?konto=alle&von=")
        self.assertEqual([row["Name"] for row in rows], ["Gehalt", "Bäcker; Müller"])
        self.assertEqual([row["Betrag (€)"] for row in rows], ["1234,50", "-2,30"])
        self.assertEqual((rows[1]["Datum"], rows[1]["Uhrzeit"], rows[1]["Tag"]), ("10.12.2026", "09:30", "Essen"))

    def test_account_and_period_are_chosen(self):
        for day, account in ((9, "giro"), (10, "giro"), (11, "visa"), (12, "giro")):
            self.entry(f"{account}{day}", day=day, account=account)
        self.entry("Zahlung", day=10, transaction_type=paypal.PAYMENT, import_key="p")
        # Late in the evening in UTC, but already the 11th in Germany.
        FinanceEntry.objects.filter(name="giro10").update(timestamp="2026-12-10T23:30Z")

        def names(**params):
            params = {"konto": "alle", "von": "", "bis": "", **params}
            return [row["Name"] for row in self.export(reverse("finanzen:export", query=params))]

        self.assertEqual(names(), ["giro12", "visa11", "giro10", "giro9"])
        self.assertEqual(names(konto="giro"), ["giro12", "giro10", "giro9"])
        self.assertEqual(names(konto="giro", von="2026-12-11", bis="2026-12-11"), ["giro10"])
        self.assertEqual(names(bis="2026-12-10"), ["giro9"])
        self.assertEqual(names(konto="paypal"), ["Zahlung"])
        url = reverse("finanzen:export", query={"konto": "giro", "von": "2026-12-09", "bis": "2026-12-12"})
        self.assertIn('"girokonto-ab-2026-12-09-bis-2026-12-12.csv"', self.client.get(url)["Content-Disposition"])

    def test_export_form(self):
        url = reverse("finanzen:export")
        self.assertContains(self.client.get(url, {"konto": "visa"}), '<option value="visa" selected>')
        self.entry("Netto")
        for params, message in (
            ({"konto": "alle", "von": "2026-12-12", "bis": "2026-12-01"}, "Das Ende liegt vor dem Anfang"),
            ({"konto": "alle", "von": "2027-01-01"}, "gibt es keine Buchungen"),
            ({"konto": "x", "von": ""}, "keine gültige Auswahl"),
        ):
            self.assertContains(self.client.get(url, params), message)

    def test_export_of_one_source(self):
        netto = self.entry("Netto GmbH", day=9)
        self.entry("Netto", day=10)
        self.entry("NETTO", day=11)
        self.entry("Netto", day=12)
        self.entry("Rewe")
        rows = self.export(reverse("finanzen:source-export", kwargs={"pk": netto.pk}))
        self.assertEqual(len(rows), 4)
        self.assertEqual({row["Quelle"] for row in rows}, {"Netto"})
        response = self.client.get(reverse("finanzen:source-export", kwargs={"pk": netto.pk}))
        self.assertIn('filename="netto-', response["Content-Disposition"])

    def test_source_of_another_user_is_inaccessible(self):
        other = self.entry("Fremd", user=User.objects.create_user(username="bob", password="pw"))
        response = self.client.get(reverse("finanzen:source-export", kwargs={"pk": other.pk}))
        self.assertEqual(response.status_code, 404)

    def test_texts_are_not_run_as_formulas(self):
        self.entry("=1+1")
        self.assertEqual(self.export(reverse("finanzen:export") + "?konto=alle&von=")[0]["Name"], "'=1+1")

    def test_export_cannot_be_imported_again(self):
        self.entry("Netto")
        content = self.client.get(reverse("finanzen:export"), {"konto": "alle", "von": ""}).content
        response = self.client.post(reverse("finanzen:import"), {"file": SimpleUploadedFile("x.csv", content)})
        self.assertContains(response, "fehlen diese Spalten")
        self.assertEqual(FinanceEntry.objects.count(), 1)


class FinanceEntryAPITests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="alice", password="pw")
        self.other_user = User.objects.create_user(username="bob", password="pw")
        self.client.force_authenticate(user=self.user)

    def test_create_entry_sets_user(self):
        response = self.client.post("/api/v1/finance-entries/", {
            "name": "Netflix",
            "tag": "Unterhaltung",
            "amount": "10.00",
            "timestamp": timezone.now().isoformat(),
            "category": FinanceEntry.FIXKOSTEN,
        })
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        entry = FinanceEntry.objects.get(id=response.data["id"])
        self.assertEqual(entry.user, self.user)

    def test_list_only_returns_own_entries(self):
        FinanceEntry.objects.create(
            user=self.user, name="Netflix", amount=Decimal("10.00"), timestamp=timezone.now(),
            category=FinanceEntry.FIXKOSTEN,
        )
        FinanceEntry.objects.create(
            user=self.other_user, name="Spotify", amount=Decimal("5.00"), timestamp=timezone.now(),
            category=FinanceEntry.FIXKOSTEN,
        )
        response = self.client.get("/api/v1/finance-entries/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["results"]) if "results" in response.data else len(response.data), 1)


def raw_quote(last, currency="EUR", quality="RLT", at="2026-12-21T15:00:00.000+00:00", previous=None, unit="STK", market="LS Exchange"):
    return {
        "last": Decimal(last), "previousLast": Decimal(previous) if previous else None, "isoCurrency": currency,
        "codeQualityPrice": quality, "datetimeLast": at, "unitType": unit, "market": {"name": market},
    }


SEARCH_RESPONSE = {"list": [
    {"entityType": "STOCK", "entityValue": "1", "name": "Falscher Treffer", "isin": "X", "wkn": "XXXXXX"},
    {"entityType": "FUND", "entitySubType": "ETF", "entityValue": "40773086",
     "name": "Vanguard FTSE All-World", "isin": "IE00B3RBWM25", "wkn": "A1JX52"},
]}


def fake_service(quote=None, search=SEARCH_RESPONSE):
    """Stands in for the HTTP layer, so tests never reach the real service."""
    snapshot = {"quote": quote or raw_quote("150.00", previous="100.00"), "quoteList": {"list": []}}
    return patch("apps.finanzen.quotes._get_json", side_effect=lambda url: search if "/search?" in url else snapshot)


def service_down():
    return patch("apps.finanzen.quotes._get_json", side_effect=quotes.QuoteError("down"))


def make_position(user, **kwargs):
    fields = {
        "wkn": "A1JX52", "quantity": Decimal("2"), "name": "Vanguard FTSE All-World", "entity_type": "FUND",
        "entity_id": "40773086", "price": Decimal("120"), "previous_price": Decimal("100"),
        "price_at": timezone.now(), "price_fetched_at": timezone.now() - timedelta(hours=1), **kwargs,
    }
    return DepotPosition.objects.create(user=user, **fields)


class QuoteSelectionTests(TestCase):
    def fetch(self, *raw):
        with patch("apps.finanzen.quotes._get_json", return_value={"quote": raw[0], "quoteList": {"list": list(raw[1:])}}):
            return quotes.fetch_quote("STOCK", "1")

    def test_ignores_foreign_currency(self):
        quote = self.fetch(raw_quote("340", currency="USD"), raw_quote("318"))
        self.assertEqual(quote.price, Decimal("318"))

    def test_prefers_realtime_over_delayed_on_same_day(self):
        quote = self.fetch(
            raw_quote("10", quality="DLY", at="2026-12-21T15:30:00.000+00:00"),
            raw_quote("11", quality="RLT", at="2026-12-21T15:00:00.000+00:00"),
        )
        self.assertEqual(quote.price, Decimal("11"))

    def test_prefers_newer_day_over_stale_realtime(self):
        quote = self.fetch(
            raw_quote("10", quality="RLT", at="2026-12-01T15:00:00.000+00:00"),
            raw_quote("11", quality="DLY", at="2026-12-21T15:00:00.000+00:00"),
        )
        self.assertEqual(quote.price, Decimal("11"))

    def test_sticks_to_preferred_exchange_on_same_day(self):
        quote = self.fetch(
            raw_quote("10", market="Commerzbank", at="2026-12-21T15:30:00.000+00:00"),
            raw_quote("11", market="Tradegate BSX", at="2026-12-21T15:00:00.000+00:00"),
        )
        self.assertEqual(quote.exchange, "Tradegate BSX")

    def test_no_euro_price_is_an_error(self):
        with self.assertRaises(quotes.QuoteError):
            self.fetch(raw_quote("340", currency="USD"))


class DepotViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="alice", password="pw")
        self.other_user = User.objects.create_user(username="bob", password="pw")
        self.client.force_login(self.user)

    def test_add_identifies_security_by_wkn(self):
        with fake_service():
            response = self.client.post(reverse("finanzen:depot-add"), {"security": " a1jx52 ", "quantity": "2.5", "purchase_price": "100"})
        self.assertRedirects(response, reverse("finanzen:depot"))
        position = DepotPosition.objects.get(user=self.user)
        self.assertEqual(position.wkn, "A1JX52")
        self.assertEqual(position.name, "Vanguard FTSE All-World")
        self.assertEqual(position.type_label, "ETF")
        self.assertEqual(position.value, Decimal("375"))

    def test_add_rejects_bad_input(self):
        make_position(self.user, wkn="XXXXXX")
        cases = [
            ({"security": "Vanguard", "quantity": "1", "purchase_price": "1"}, "nicht eindeutig"),
            ({"security": "XXXXXX", "quantity": "1", "purchase_price": "1"}, "schon in deinem Depot"),
            ({"security": "A1JX52", "quantity": "0", "purchase_price": "1"}, "größer als 0"),
            ({"security": "A1JX52", "quantity": "1", "purchase_price": "-1"}, "nicht negativ"),
        ]
        for data, message in cases:
            with self.subTest(data=data), fake_service():
                self.assertContains(self.client.post(reverse("finanzen:depot-add"), data), message)
        self.assertEqual(DepotPosition.objects.count(), 1)

    def test_purchase_price_is_required(self):
        with fake_service():
            response = self.client.post(reverse("finanzen:depot-add"), {"security": "A1JX52", "quantity": "1"})
        self.assertIn("purchase_price", response.context["form"].errors)
        self.assertFalse(DepotPosition.objects.exists())

    def test_add_unknown_security(self):
        with fake_service(search={"list": []}):
            response = self.client.post(reverse("finanzen:depot-add"), {"security": "ZZZZZZ", "quantity": "1", "purchase_price": "1"})
        self.assertContains(response, "kein Wertpapier gefunden")

    def test_add_by_isin_or_full_name(self):
        for security in ["ie00b3rbwm25", "IE00 B3RB WM25", "vanguard ftse all-world"]:
            with self.subTest(security=security), fake_service():
                self.client.post(reverse("finanzen:depot-add"), {
                    "security": security, "quantity": "2", "purchase_price": "120.5",
                })
                position = DepotPosition.objects.get(user=self.user)
                self.assertEqual(position.wkn, "A1JX52")
                self.assertEqual(position.gain, Decimal("59"))
                position.delete()

    def test_suggestions_leave_out_what_a_depot_cannot_hold(self):
        search = {"list": SEARCH_RESPONSE["list"] + [
            {"entityType": "INDEX", "entityValue": "3", "name": "Nur ein Index", "wkn": "A3DR38"},
            {"entityType": "BOND", "entityValue": "4", "name": "Ohne WKN", "wkn": None},
        ]}
        with fake_service(search=search):
            response = self.client.get(reverse("finanzen:depot-search"), {"security": "vanguard"})
        self.assertContains(response, 'data-wkn="A1JX52"')
        self.assertNotContains(response, "Nur ein Index")
        self.assertNotContains(response, "Ohne WKN")

    def test_suggestions_need_three_characters_and_survive_outage(self):
        with service_down() as http:
            self.client.get(reverse("finanzen:depot-search"), {"security": "va"})
            http.assert_not_called()
            response = self.client.get(reverse("finanzen:depot-search"), {"security": "vanguard"})
        self.assertContains(response, "gerade nicht erreichbar")

    def test_gain_since_purchase_ignores_positions_without_purchase_price(self):
        make_position(self.user, purchase_price=Decimal("100"))  # 2 x 120, bought at 100
        make_position(self.user, wkn="716460", name="SAP")
        response = self.client.get(reverse("finanzen:depot"))
        self.assertEqual(response.context["gain"], Decimal("40"))
        self.assertEqual(response.context["gain_pct"], Decimal("20"))
        self.assertContains(response, "1 Position ohne Kaufkurs nicht eingerechnet")

    def test_gain_of_free_shares_has_no_percentage(self):
        position = make_position(self.user, purchase_price=Decimal("0"))
        self.assertEqual(position.gain, Decimal("240"))
        self.assertIsNone(position.gain_pct)
        self.assertEqual(self.client.get(reverse("finanzen:depot")).status_code, 200)

    def test_add_while_service_is_down(self):
        with service_down():
            response = self.client.post(reverse("finanzen:depot-add"), {"security": "A1JX52", "quantity": "1", "purchase_price": "1"})
        self.assertContains(response, "kein Euro-Kurs abrufbar")

    def test_page_does_not_wait_for_price_service(self):
        make_position(self.user)
        with fake_service() as http:
            response = self.client.get(reverse("finanzen:depot"))
        http.assert_not_called()
        self.assertContains(response, "240,00 €")

    def test_prices_are_refreshed_and_cached(self):
        make_position(self.user)
        with fake_service() as http:
            response = self.client.get(reverse("finanzen:depot-prices"))
            self.client.get(reverse("finanzen:depot-prices"))
        self.assertEqual(http.call_count, 1)
        self.assertEqual(response.context["total"], Decimal("300"))
        self.assertEqual(response.context["day_change"], Decimal("100"))
        self.assertEqual(response.context["day_change_pct"], Decimal("50"))
        self.assertEqual(DepotPosition.objects.get().price, Decimal("150"))

    def test_failed_refresh_keeps_last_price_and_says_so(self):
        make_position(self.user)
        with service_down():
            response = self.client.get(reverse("finanzen:depot-prices"))
        self.assertContains(response, "Nicht alle Kurse konnten aktualisiert werden")
        self.assertContains(response, "240,00 €")

    def test_bond_value_is_percent_of_nominal(self):
        position = make_position(self.user, quantity=Decimal("1000"), price=Decimal("97.03"), is_percent=True)
        self.assertEqual(position.value, Decimal("970.30"))

    def test_edit_changes_quantity_and_purchase_price(self):
        position = make_position(self.user, quantity=Decimal("100"))
        url = reverse("finanzen:depot-edit", kwargs={"pk": position.pk})
        self.assertContains(self.client.get(url), 'value="100"')
        self.client.post(url, {"quantity": "7.25", "purchase_price": "99.5"})
        position.refresh_from_db()
        self.assertEqual(position.purchase_price, Decimal("99.5"))
        self.assertEqual(position.quantity, Decimal("7.25"))

    def test_other_users_positions_are_inaccessible(self):
        position = make_position(self.other_user, name="Fremdes Papier")
        self.assertNotContains(self.client.get(reverse("finanzen:depot")), "Fremdes Papier")
        for name in ["depot-edit", "depot-delete"]:
            response = self.client.post(reverse(f"finanzen:{name}", kwargs={"pk": position.pk}), {"quantity": "1"})
            self.assertEqual(response.status_code, 404)
        self.assertTrue(DepotPosition.objects.filter(pk=position.pk).exists())

    def test_delete(self):
        position = make_position(self.user)
        self.client.post(reverse("finanzen:depot-delete", kwargs={"pk": position.pk}))
        self.assertFalse(DepotPosition.objects.exists())


class DepotAPITests(APITestCase):
    url = "/api/v1/depot-positions/"

    def setUp(self):
        self.user = User.objects.create_user(username="alice", password="pw")
        self.other_user = User.objects.create_user(username="bob", password="pw")
        self.client.force_authenticate(user=self.user)

    def test_create_list_and_update(self):
        make_position(self.other_user)
        with fake_service():
            response = self.client.post(self.url, {"wkn": "A1JX52", "quantity": "2", "purchase_price": "120"}, format="json")
            self.assertEqual(response.status_code, status.HTTP_201_CREATED)
            self.assertEqual(response.data["value"], "300.00")
            self.assertEqual(len(self.client.get(self.url).data), 1)
            detail = f"{self.url}{response.data['id']}/"
            self.assertEqual(self.client.patch(detail, {"quantity": "3"}, format="json").data["value"], "450.00")
            data = self.client.patch(detail, {"purchase_price": "100"}, format="json").data
            self.assertEqual((data["quantity"], data["gain"]), ("3.00000000", "150.00"))
            found = self.client.get(f"{self.url}search/", {"q": "vanguard"}).data
            self.assertIn("A1JX52", [item["wkn"] for item in found])
            self.assertEqual(self.client.patch(detail, {"wkn": "716460"}, format="json").status_code, 400)
            self.assertEqual(
                self.client.post(self.url, {"wkn": "A1JX52", "quantity": "2", "purchase_price": "120"}, format="json").status_code, 400
            )

    def test_create_errors(self):
        with fake_service():
            response = self.client.post(self.url, {"wkn": "A1JX52", "quantity": "2"}, format="json")
        self.assertIn("purchase_price", response.data)
        with fake_service():
            response = self.client.post(self.url, {"wkn": "ZZZZZZ", "quantity": "2", "purchase_price": "120"}, format="json")
        self.assertEqual(response.status_code, 400)
        with service_down():
            response = self.client.post(self.url, {"wkn": "A1JX52", "quantity": "2", "purchase_price": "120"}, format="json")
        self.assertEqual(response.status_code, 503)
