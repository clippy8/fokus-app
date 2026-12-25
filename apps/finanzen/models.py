import re
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models

# "… Karte 401849XXXXXX1111": a transfer from the bank account to the credit card.
CARD_TOP_UP_PATTERN = re.compile(r"Karte\d{6}X{6}\d{4}", re.IGNORECASE)
# The same money on the card, and money paid out from it.
CARD_BALANCE_TEXTS = {"einzahlung guthaben", "ueberweisung guthaben"}
# Withdrawals and deposits: the bank's type for both is "Bargeldein-/auszahlung",
# and the text says e.g. "BARGELDEINZAHLUNG KARTE 2 EINZAHLAUTOMAT …". The word
# "Bargeld" alone isn't enough, people also write it on transfers.
CASH_PATTERN = re.compile(r"bargeldein-/auszahlung|bar(geld)?(ein|aus)zahlung|bargeldabhebung|geldautomat", re.IGNORECASE)


class FinanceEntry(models.Model):
    FIXKOSTEN = "fixkosten"
    AUSGABEN = "ausgaben"
    EINNAHMEN = "einnahmen"
    CATEGORY_CHOICES = [
        (FIXKOSTEN, "Fixkosten"),
        (AUSGABEN, "Ausgaben"),
        (EINNAHMEN, "Einnahmen"),
    ]

    GIRO = "giro"
    VISA = "visa"
    # Entries the user adds by hand; the bank's are imported.
    CASH = "bar"
    ACCOUNT_CHOICES = [
        (GIRO, "Girokonto"),
        (VISA, "Visakarte"),
        (CASH, "Bargeld"),
    ]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="finance_entries")
    name = models.CharField(max_length=200, verbose_name="Name der Ausgabe")
    tag = models.CharField(max_length=100, blank=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2, verbose_name="Höhe (€)")
    timestamp = models.DateTimeField(verbose_name="Zeit")
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES)
    created_at = models.DateTimeField(auto_now_add=True)

    # Empty for PayPal, which has its own transaction types.
    account = models.CharField(max_length=10, choices=ACCOUNT_CHOICES, blank=True, verbose_name="Konto")
    # The following are only set for entries imported from a bank export (see importer.py).
    booking_date = models.DateField(null=True, blank=True, verbose_name="Buchungstag")
    value_date = models.DateField(null=True, blank=True, verbose_name="Wertstellung")
    transaction_type = models.CharField(max_length=50, blank=True, verbose_name="Umsatzart")
    booking_text = models.TextField(blank=True, verbose_name="Buchungstext")
    # Part of the booking text, but without the bank's line breaks in the middle of words.
    purpose = models.TextField(blank=True, verbose_name="Verwendungszweck")
    # What a card payment in a foreign currency cost there; `amount` is always in euros.
    original_amount = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True, verbose_name="Betrag Ursprung"
    )
    original_currency = models.CharField(max_length=3, blank=True, verbose_name="Währung Ursprung")
    # Identifies the bank's transaction, even after the entry was edited.
    import_key = models.CharField(max_length=64, null=True, blank=True, editable=False)

    # Set by balances.cash_entries() on the cash's side of a withdrawal or deposit.
    mirrored_account = ""

    class Meta:
        ordering = ["-timestamp"]
        constraints = [
            models.UniqueConstraint(fields=["user", "import_key"], name="unique_finance_import_per_user"),
        ]

    def __str__(self):
        return f"{self.name} ({self.amount} €)"

    @property
    def signed_amount(self):
        return self.amount if self.category == self.EINNAHMEN else -self.amount

    @property
    def is_card_transfer(self):
        """Whether money only moved between the user's own account and credit card."""
        if self.account == self.GIRO:
            return bool(CARD_TOP_UP_PATTERN.search(re.sub(r"\s", "", self.booking_text)))
        if self.account == self.VISA:
            return self.booking_text.strip().casefold() in CARD_BALANCE_TEXTS
        return False

    @property
    def is_cash_transfer(self):
        """Whether this is the bank's side of a cash withdrawal or deposit."""
        if self.account not in (self.GIRO, self.VISA):
            return False
        return bool(CASH_PATTERN.search(re.sub(r"\s", "", f"{self.transaction_type}|{self.booking_text}")))

    @property
    def is_transfer(self):
        """Whether money only moved between the user's own accounts, card and cash."""
        return bool(self.mirrored_account) or self.is_card_transfer or self.is_cash_transfer


class AccountBalance(models.Model):
    """The balance of an account or card, from the bank's "Finanzübersicht" export.
    For the cash, it is the amount the user last counted (see balances.py)."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="account_balances")
    account = models.CharField(max_length=10, choices=FinanceEntry.ACCOUNT_CHOICES, verbose_name="Konto")
    number = models.CharField(max_length=34, verbose_name="IBAN oder Kartennummer")
    name = models.CharField(max_length=100, verbose_name="Produkt")
    balance = models.DecimalField(max_digits=10, decimal_places=2, verbose_name="Saldo (€)")
    credit_limit = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True, verbose_name="Kartenlimit (€)"
    )
    balance_at = models.DateTimeField(verbose_name="Stand")

    class Meta:
        ordering = ["account", "name"]
        constraints = [
            models.UniqueConstraint(fields=["user", "number"], name="unique_account_balance_per_user"),
        ]

    def __str__(self):
        return f"{self.name} ({self.balance} €)"

    @property
    def number_display(self):
        """In groups of four, with dots for the digits the bank leaves out."""
        number = self.number.replace("X", "•") if self.account == FinanceEntry.VISA else self.number
        return " ".join(number[i:i + 4] for i in range(0, len(number), 4))


class DepotPosition(models.Model):
    """A security in the user's depot. The user picks the security and enters
    `quantity` and `purchase_price`; everything else comes from the price
    service (see quotes.py)."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="depot_positions")
    wkn = models.CharField(
        max_length=6,
        verbose_name="WKN",
        validators=[RegexValidator(r"^[A-Z0-9]{6}\Z", "Eine WKN besteht aus 6 Buchstaben oder Ziffern.")],
    )
    quantity = models.DecimalField(
        max_digits=18,
        decimal_places=8,
        verbose_name="Anzahl",
        validators=[MinValueValidator(Decimal("0.00000001"), "Die Anzahl muss größer als 0 sein.")],
        help_text="Anzahl der Anteile (Bruchteile möglich), bei Anleihen der Nennwert in Euro.",
    )
    # Required when entering a position; null only for those added before this field existed.
    purchase_price = models.DecimalField(
        max_digits=18,
        decimal_places=6,
        null=True,
        verbose_name="Kaufkurs (€)",
        validators=[MinValueValidator(Decimal("0"), "Der Kaufkurs darf nicht negativ sein.")],
        help_text="Kurs pro Anteil beim Kauf, bei mehreren Käufen der Durchschnitt. Bei Anleihen in Prozent.",
    )

    isin = models.CharField(max_length=12, blank=True, verbose_name="ISIN")
    name = models.CharField(max_length=200)
    type_label = models.CharField(max_length=30, blank=True, verbose_name="Art")
    entity_type = models.CharField(max_length=30)
    entity_id = models.CharField(max_length=30)

    price = models.DecimalField(max_digits=18, decimal_places=6, verbose_name="Kurs (€)")
    previous_price = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True)
    is_percent = models.BooleanField(default=False)
    exchange = models.CharField(max_length=100, blank=True, verbose_name="Handelsplatz")
    price_at = models.DateTimeField(verbose_name="Kurszeit")
    price_fetched_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    # Set by services.refresh_prices() when the current price couldn't be fetched.
    price_failed = False

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["user", "wkn"], name="unique_depot_wkn_per_user"),
        ]

    def __str__(self):
        return f"{self.name} ({self.wkn})"

    def _value_at(self, price):
        value = self.quantity * price
        return value / 100 if self.is_percent else value

    @property
    def quantity_display(self):
        return self.quantity.normalize()

    @property
    def value(self):
        return self._value_at(self.price)

    @property
    def purchase_price_display(self):
        """At least two decimals, more only where they were entered."""
        price = self.purchase_price.normalize()
        return price if price.as_tuple().exponent < -2 else price.quantize(Decimal("0.01"))

    @property
    def cost(self):
        return None if self.purchase_price is None else self._value_at(self.purchase_price)

    @property
    def gain(self):
        """Change in value since the purchase."""
        return None if self.purchase_price is None else self.value - self.cost

    @property
    def gain_pct(self):
        return self.gain / self.cost * 100 if self.cost else None

    @property
    def day_change(self):
        """Change in value since the previous trading day's close."""
        if self.previous_price is None:
            return None
        return self._value_at(self.price - self.previous_price)

    @property
    def day_change_pct(self):
        if not self.previous_price:
            return None
        return (self.price - self.previous_price) / self.previous_price * 100
