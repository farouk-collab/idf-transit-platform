import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = []

    operations = [
        # Schéma dédié aux tables Django (search_path = backoffice,public).
        migrations.RunSQL("CREATE SCHEMA IF NOT EXISTS backoffice", reverse_sql=migrations.RunSQL.noop),
        migrations.CreateModel(
            name="Ligne",
            fields=[("route_id", models.TextField(primary_key=True, serialize=False)), ("line_ref", models.TextField()),
                    ("short_name", models.TextField()), ("long_name", models.TextField(null=True)),
                    ("mode", models.TextField()), ("color", models.TextField(null=True))],
            options={"db_table": 'ref"."lines', "managed": False, "ordering": ["mode", "short_name"]},
        ),
        migrations.CreateModel(
            name="Arret",
            fields=[("stop_id", models.TextField(primary_key=True, serialize=False)), ("name", models.TextField()),
                    ("lat", models.FloatField(null=True)), ("lon", models.FloatField(null=True)),
                    ("location_type", models.SmallIntegerField(null=True)),
                    ("parent_station", models.TextField(null=True))],
            options={"db_table": 'ref"."stops', "managed": False, "verbose_name": "arrêt"},
        ),
        migrations.CreateModel(
            name="Perturbation",
            fields=[("disruption_id", models.TextField(primary_key=True, serialize=False))],
            options={"db_table": 'staging"."stg_disruptions', "managed": False, "ordering": ["-started_at"]},
        ),
        migrations.CreateModel(
            name="Annonce",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("categorie", models.CharField(max_length=30)),
                ("effet", models.CharField(max_length=20)),
                ("message", models.TextField()),
                ("debut", models.DateTimeField()),
                ("fin", models.DateTimeField()),
                ("statut", models.CharField(default="brouillon", max_length=12)),
                ("reference_reseau", models.CharField(blank=True, max_length=80)),
                ("erreur", models.TextField(blank=True)),
                ("auteur", models.CharField(blank=True, max_length=150)),
                ("cree_le", models.DateTimeField(auto_now_add=True)),
                ("ligne", models.ForeignKey(db_constraint=False, on_delete=django.db.models.deletion.DO_NOTHING,
                                            to="reseau.ligne", to_field="route_id")),
            ],
            options={"ordering": ["-debut"]},
        ),
    ]
