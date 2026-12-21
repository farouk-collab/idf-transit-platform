"""Modèles du back-office.

- Ligne, Arrêt : référentiel GTFS (schéma ref), en lecture seule (managed = False) ;
- Perturbation : journal consolidé par dbt (staging.stg_disruptions), en lecture seule ;
- Annonce : communication préparée par l'exploitation (travaux, grève, manifestation…), publiée
  vers le réseau en un clic (→ API → Kafka → alertes voyageurs).
"""
from django.db import models

CATEGORIES = [
    ("travaux", "Travaux"), ("greve", "Grève"), ("manifestation", "Manifestation"), ("evenement", "Événement"),
    ("accident_personne", "Accident de personne"), ("colis_suspect", "Bagage abandonné"),
    ("panne_materiel", "Panne de matériel"), ("signalisation", "Signalisation"), ("intemperies", "Intempéries"),
    ("incident_voyageur", "Incident voyageur"), ("malaise_voyageur", "Malaise voyageur"),
]
EFFECTS = [("interrupted", "Trafic interrompu"), ("reduced_service", "Service réduit"),
           ("stations_closed", "Stations fermées"), ("delay", "Retards")]


class Ligne(models.Model):
    route_id = models.TextField(primary_key=True)
    line_ref = models.TextField()
    short_name = models.TextField()
    long_name = models.TextField(null=True)
    mode = models.TextField()
    color = models.TextField(null=True)

    class Meta:
        managed = False
        db_table = 'ref"."lines'
        ordering = ["mode", "short_name"]

    def __str__(self):
        if self.mode == "metro":
            return f"Métro {self.short_name}"
        if self.mode == "rail":
            return f"RER {self.short_name}" if self.short_name in "ABCDE" else f"Train {self.short_name}"
        return f"Tram {self.short_name}"


class Arret(models.Model):
    stop_id = models.TextField(primary_key=True)
    name = models.TextField()
    lat = models.FloatField(null=True)
    lon = models.FloatField(null=True)
    location_type = models.SmallIntegerField(null=True)
    parent_station = models.TextField(null=True)

    class Meta:
        managed = False
        db_table = 'ref"."stops'
        verbose_name = "arrêt"

    def __str__(self):
        return self.name


class Perturbation(models.Model):
    disruption_id = models.TextField(primary_key=True)
    source = models.TextField()
    line_ref = models.TextField()
    category = models.TextField(choices=CATEGORIES)
    planned = models.BooleanField()
    effect = models.TextField(choices=EFFECTS)
    severity = models.TextField(null=True)
    message = models.TextField(null=True)
    last_status = models.TextField()
    announced_at = models.DateTimeField(null=True)
    started_at = models.DateTimeField(null=True)
    ended_at = models.DateTimeField(null=True)
    duration_min = models.FloatField(null=True)

    class Meta:
        managed = False
        db_table = 'staging"."stg_disruptions'
        ordering = ["-started_at"]

    def __str__(self):
        return f"{self.get_category_display()} — {self.line_ref}"


class Annonce(models.Model):
    class Statut(models.TextChoices):
        BROUILLON = "brouillon", "Brouillon"
        PUBLIEE = "publiee", "Publiée"
        ERREUR = "erreur", "Erreur de publication"

    ligne = models.ForeignKey(Ligne, on_delete=models.DO_NOTHING, db_constraint=False, to_field="route_id",
                              limit_choices_to={"mode__in": ["metro", "rail", "tram"]})
    categorie = models.CharField(max_length=30, choices=CATEGORIES)
    effet = models.CharField(max_length=20, choices=EFFECTS)
    message = models.TextField(help_text="Texte affiché aux voyageurs.")
    debut = models.DateTimeField()
    fin = models.DateTimeField()
    statut = models.CharField(max_length=12, choices=Statut.choices, default=Statut.BROUILLON)
    reference_reseau = models.CharField(max_length=80, blank=True, help_text="Identifiant de la perturbation publiée.")
    erreur = models.TextField(blank=True)
    auteur = models.CharField(max_length=150, blank=True)
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-debut"]

    def __str__(self):
        from django.utils import timezone
        return f"{self.get_categorie_display()} — {self.ligne} ({timezone.localtime(self.debut):%d/%m %H:%M})"
