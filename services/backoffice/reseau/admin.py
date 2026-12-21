from django.conf import settings
from django.contrib import admin, messages
from django.utils import timezone

from .models import Annonce, Arret, Ligne, Perturbation
from .publication import build_payload, publish


class ReadOnly(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Ligne)
class LigneAdmin(ReadOnly):
    list_display = ("__str__", "line_ref", "long_name", "mode")
    list_filter = ("mode",)
    search_fields = ("short_name", "long_name", "line_ref")


@admin.register(Arret)
class ArretAdmin(ReadOnly):
    list_display = ("name", "stop_id", "lat", "lon")
    search_fields = ("name", "stop_id")
    list_filter = ("location_type",)
    show_full_result_count = False  # 50 000 arrêts : pas de comptage complet à chaque page


@admin.register(Perturbation)
class PerturbationAdmin(ReadOnly):
    list_display = ("category", "line_ref", "last_status", "planned", "effect", "started_at", "duree", "source")
    list_filter = ("category", "last_status", "planned", "effect", "source")
    search_fields = ("message", "line_ref", "disruption_id")
    date_hierarchy = "started_at"

    @admin.display(description="durée", ordering="duration_min")
    def duree(self, obj):
        if obj.duration_min is None:
            return "—"
        h, m = divmod(round(obj.duration_min), 60)
        return f"{h} h {m:02d}" if h else f"{m} min"


@admin.register(Annonce)
class AnnonceAdmin(admin.ModelAdmin):
    list_display = ("__str__", "effet", "debut", "fin", "statut", "reference_reseau", "auteur")
    list_filter = ("statut", "categorie")
    search_fields = ("message",)
    readonly_fields = ("statut", "reference_reseau", "erreur", "auteur", "cree_le")
    actions = ["publier"]

    def save_model(self, request, obj, form, change):
        obj.auteur = obj.auteur or request.user.get_username()
        super().save_model(request, obj, form, change)

    @admin.action(description="Publier vers le réseau (alertes voyageurs)")
    def publier(self, request, queryset):
        ok = 0
        for annonce in queryset.exclude(statut=Annonce.Statut.PUBLIEE).select_related("ligne"):
            try:
                payload = build_payload(annonce.ligne.line_ref, annonce.categorie, annonce.effet, annonce.message,
                                        annonce.debut, annonce.fin, timezone.now())
                annonce.reference_reseau = publish(settings.API_URL, settings.API_OPERATOR_USER,
                                                   settings.API_OPERATOR_PASSWORD, payload)
                annonce.statut, annonce.erreur = Annonce.Statut.PUBLIEE, ""
                ok += 1
            except Exception as e:  # noqa: BLE001 — l'erreur est affichée et conservée sur l'annonce
                annonce.statut, annonce.erreur = Annonce.Statut.ERREUR, str(e)[:500]
            annonce.save()
        level = messages.SUCCESS if ok == queryset.count() else messages.WARNING
        self.message_user(request, f"{ok} annonce(s) publiée(s) sur {queryset.count()}.", level)
