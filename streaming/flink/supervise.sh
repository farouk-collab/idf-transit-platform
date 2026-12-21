#!/bin/bash
# Superviseur du job Flink SQL : sans haute disponibilité, un redémarrage du jobmanager efface les jobs.
# Toutes les 30 s, on vérifie que « idf-line-status » tourne et on le soumet sinon. La reprise se fait
# depuis les offsets Kafka validés au dernier checkpoint (groupe flink-line-status) : pas de perte.
JM="http://flink-jobmanager:8081"
# Le SQL contient des marqueurs __PG_*__ remplacés ici par l'environnement : aucun secret dans l'image.
render() {
  sed -e "s#__PG_URL__#${PG_URL:-jdbc:postgresql://timescaledb:5432/transit}#" \
      -e "s#__PG_USER__#${PG_USER:-transit}#" \
      -e "s#__PG_PASSWORD__#${PG_PASSWORD:?PG_PASSWORD manquant}#" \
      /opt/flink/sql/line_status.sql > /tmp/line_status.sql
}
while true; do
  if ! curl -sf "$JM/overview" | grep -q '"taskmanagers":[1-9]'; then
    echo "[superviseur] cluster Flink pas prêt"
  elif curl -s "$JM/jobs/overview" | tr '}' '\n' | grep '"idf-line-status"' | grep -qE 'RUNNING|CREATED|RESTARTING'; then
    :
  else
    echo "[superviseur] job absent : soumission"
    render
    out=$(/opt/flink/bin/sql-client.sh -f /tmp/line_status.sql 2>&1)
    # sql-client renvoie 0 même en cas d'erreur : on lit sa sortie.
    if echo "$out" | grep -q "Job ID"; then echo "$out" | grep "Job ID"; else echo "$out" | grep -A2 ERROR | head -3; fi
  fi
  sleep 30
done
