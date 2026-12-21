from django.contrib import admin
from django.urls import path
from django.views.generic import RedirectView

admin.site.site_header = "IDF Transit — back-office"
admin.site.site_title = "IDF Transit"
admin.site.index_title = "Réseau, perturbations et annonces"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", RedirectView.as_view(url="/admin/")),
]
