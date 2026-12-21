"""Modèles dbt exposés comme assets Dagster (dagster-dbt) : lignage, exécution et tests dans l'UI."""
import os
from pathlib import Path

from dagster import AssetExecutionContext
from dagster_dbt import DbtCliResource, DbtProject, dbt_assets

DBT_DIR = Path(os.getenv("DBT_PROJECT_DIR", "/opt/dagster/dbt"))
dbt_project = DbtProject(project_dir=DBT_DIR)  # profils : variable DBT_PROFILES_DIR
dbt_resource = DbtCliResource(project_dir=dbt_project)


@dbt_assets(manifest=dbt_project.manifest_path)
def idf_dbt_models(context: AssetExecutionContext, dbt: DbtCliResource):
    # `build` = run + test : un modèle dont les tests échouent bloque ses dépendants.
    yield from dbt.cli(["build"], context=context).stream()
