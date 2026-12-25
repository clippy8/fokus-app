from rest_framework import serializers
from rest_framework.exceptions import APIException

from .models import DepotPosition, FinanceEntry
from .quotes import AmbiguousSecurity, QuoteError, UnknownSecurity
from .services import identify_security


class PriceServiceUnavailable(APIException):
    status_code = 503
    default_detail = "Für diese WKN ist gerade kein Euro-Kurs abrufbar."
    default_code = "price_unavailable"


class FinanceEntrySerializer(serializers.ModelSerializer):
    class Meta:
        model = FinanceEntry
        fields = [
            "id", "name", "tag", "amount", "timestamp", "category", "created_at",
            "account", "booking_date", "value_date", "transaction_type", "booking_text", "purpose",
            "original_amount", "original_currency",
        ]
        read_only_fields = [
            "id", "created_at", "account", "booking_date", "value_date", "transaction_type", "booking_text", "purpose",
            "original_amount", "original_currency",
        ]


class DepotPositionSerializer(serializers.ModelSerializer):
    """Writable: `wkn` (on creation only), `quantity` and `purchase_price`."""

    value = serializers.DecimalField(max_digits=20, decimal_places=2, read_only=True)
    day_change = serializers.DecimalField(max_digits=20, decimal_places=2, read_only=True)

    gain = serializers.DecimalField(max_digits=20, decimal_places=2, read_only=True)

    class Meta:
        model = DepotPosition
        fields = [
            "id", "wkn", "quantity", "purchase_price", "isin", "name", "type_label", "price", "previous_price", "is_percent",
            "exchange", "price_at", "value", "day_change", "gain", "created_at",
        ]
        read_only_fields = [
            "id", "isin", "name", "type_label", "price", "previous_price", "is_percent",
            "exchange", "price_at", "created_at",
        ]
        extra_kwargs = {"purchase_price": {"required": True, "allow_null": False}}

    def validate_wkn(self, wkn):
        if self.instance:
            if wkn != self.instance.wkn:
                raise serializers.ValidationError("Die WKN kann nicht geändert werden.")
        elif DepotPosition.objects.filter(user=self.context["request"].user, wkn=wkn).exists():
            raise serializers.ValidationError("Dieses Wertpapier ist schon im Depot.")
        return wkn

    def create(self, validated_data):
        try:
            security = identify_security(validated_data["wkn"])
        except (UnknownSecurity, AmbiguousSecurity):
            raise serializers.ValidationError({"wkn": ["Zu dieser WKN wurde kein Wertpapier gefunden."]})
        except QuoteError:
            raise PriceServiceUnavailable()
        return super().create({**validated_data, **security})

    def update(self, instance, validated_data):
        instance.quantity = validated_data.get("quantity", instance.quantity)
        instance.purchase_price = validated_data.get("purchase_price", instance.purchase_price)
        instance.save(update_fields=["quantity", "purchase_price"])
        return instance
