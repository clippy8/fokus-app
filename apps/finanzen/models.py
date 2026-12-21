from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models


class FinanceEntry(models.Model):
    FIXKOSTEN = "fixkosten"
    AUSGABEN = "ausgaben"
    EINNAHMEN = "einnahmen"
    CATEGORY_CHOICES = [
        (FIXKOSTEN, "Fixkosten"),
        (AUSGABEN, "Ausgaben"),
        (EINNAHMEN, "Einnahmen"),
    ]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="finance_entries")
    name = models.CharField(max_length=200, verbose_name="Name der Ausgabe")
    tag = models.CharField(max_length=100, blank=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2, verbose_name="Höhe (€)")
    timestamp = models.DateTimeField(verbose_name="Zeit")
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES)
    created_at = models.DateTimeField(auto_now_add=True)

    # Only set for entries imported from a bank export (see importer.py).
    booking_date = models.DateField(null=True, blank=True, verbose_name="Buchungstag")
    value_date = models.DateField(null=True, blank=True, verbose_name="Wertstellung")
    transaction_type = models.CharField(max_length=50, blank=True, verbose_name="Umsatzart")
    booking_text = models.TextField(blank=True, verbose_name="Buchungstext")
    # What a card payment in a foreign currency cost there; `amount` is always in euros.
    original_amount = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True, verbose_name="Betrag Ursprung"
    )
    original_currency = models.CharField(max_length=3, blank=True, verbose_name="Währung Ursprung")
    # Identifies the bank's transaction, even after the entry was edited.
    import_key = models.CharField(max_length=64, null=True, blank=True, editable=False)

    class Meta:
        ordering = ["-timestamp"]
        constraints = [
            models.UniqueConstraint(fields=["user", "import_key"], name="unique_finance_import_per_user"),
        ]

    def __str__(self):
        return f"{self.name} ({self.amount} €)"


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
