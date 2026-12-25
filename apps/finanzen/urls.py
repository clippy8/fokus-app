from django.urls import path

from . import views

app_name = "finanzen"

urlpatterns = [
    path("", views.finance_list, name="list"),
    path("giro/", views.finance_giro, name="giro"),
    path("visa/", views.finance_visa, name="visa"),
    path("bargeld/", views.finance_cash, name="bar"),
    path("bargeld/bestand/", views.finance_cash_count, name="bar-count"),
    path("add/", views.finance_add, name="add"),
    path("paypal/", views.paypal_history, name="paypal"),
    path("quelle/<int:pk>/", views.finance_source, name="source"),
    path("quelle/<int:pk>/export/", views.finance_source_export, name="source-export"),
    path("export/", views.finance_export, name="export"),
    path("import/", views.finance_import, name="import"),
    path("<int:pk>/edit/", views.finance_edit, name="edit"),
    path("<int:pk>/delete/", views.finance_delete, name="delete"),
    path("depot/", views.depot, name="depot"),
    path("depot/kurse/", views.depot_prices, name="depot-prices"),
    path("depot/suche/", views.depot_search, name="depot-search"),
    path("depot/add/", views.depot_add, name="depot-add"),
    path("depot/<int:pk>/edit/", views.depot_edit, name="depot-edit"),
    path("depot/<int:pk>/delete/", views.depot_delete, name="depot-delete"),
]
