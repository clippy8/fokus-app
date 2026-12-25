from dataclasses import asdict

from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from .balances import build_balance_histories
from .models import DepotPosition, FinanceEntry
from .quotes import QuoteError, search_instruments
from .serializers import DepotPositionSerializer, FinanceEntrySerializer, PriceServiceUnavailable
from .services import refresh_prices


class FinanceEntryViewSet(viewsets.ModelViewSet):
    serializer_class = FinanceEntrySerializer
    filterset_fields = ["category", "account"]

    def get_queryset(self):
        return FinanceEntry.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user, account=FinanceEntry.CASH)

    @action(detail=False, url_path="balance-history")
    def balance_history(self, request):
        """How the balance of each account developed: {account: [{date, balance}]}, oldest first."""
        return Response({
            account: [{"date": day, "balance": balance} for day, balance in history]
            for account, history in build_balance_histories(request.user).items()
        })


class DepotPositionViewSet(viewsets.ModelViewSet):
    serializer_class = DepotPositionSerializer

    def get_queryset(self):
        return DepotPosition.objects.filter(user=self.request.user)

    def list(self, request, *args, **kwargs):
        positions = list(self.filter_queryset(self.get_queryset()))
        refresh_prices(positions)
        return Response(self.get_serializer(positions, many=True).data)

    def retrieve(self, request, *args, **kwargs):
        position = self.get_object()
        refresh_prices([position])
        return Response(self.get_serializer(position).data)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)

    @action(detail=False)
    def search(self, request):
        """Securities for ?q=<WKN, ISIN or name>; create a position with a result's `wkn`."""
        query = request.query_params.get("q", "").strip()
        if not query:
            return Response([])
        try:
            instruments = search_instruments(query)
        except QuoteError:
            raise PriceServiceUnavailable("Die Wertpapiersuche ist gerade nicht erreichbar.")
        return Response([asdict(i) for i in instruments])
