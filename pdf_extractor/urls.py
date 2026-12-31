from django.urls import path

from . import views

urlpatterns = [
    path("extract/", views.extract_view, name="pdf-extract"),
    path("export/<str:kind>/", views.export_view, name="pdf-export"),
]
