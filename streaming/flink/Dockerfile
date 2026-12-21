FROM flink:1.20.0-scala_2.12-java17

# Connecteur Kafka pour Flink SQL (Maven Central).
ARG KAFKA_CONNECTOR=3.4.0-1.20
RUN wget -q -P /opt/flink/lib \
    https://repo1.maven.org/maven2/org/apache/flink/flink-sql-connector-kafka/${KAFKA_CONNECTOR}/flink-sql-connector-kafka-${KAFKA_CONNECTOR}.jar

# Connecteur JDBC + pilote PostgreSQL : lecture des seuils de détection appris par dbt.
ARG JDBC_CONNECTOR=3.3.0-1.20
ARG PG_DRIVER=42.7.4
RUN wget -q -P /opt/flink/lib \
    https://repo1.maven.org/maven2/org/apache/flink/flink-connector-jdbc/${JDBC_CONNECTOR}/flink-connector-jdbc-${JDBC_CONNECTOR}.jar \
    https://repo1.maven.org/maven2/org/postgresql/postgresql/${PG_DRIVER}/postgresql-${PG_DRIVER}.jar

# Reporter Prometheus : déjà fourni dans plugins/metrics-prometheus par l'image officielle,
# activé par metrics.reporter.prom.* dans FLINK_PROPERTIES.

COPY sql /opt/flink/sql
COPY supervise.sh /opt/flink/supervise.sh

# Adresse du jobmanager pour tous les rôles (dont le client SQL qui soumet le job).
RUN sed -i 's/^    address: localhost/    address: flink-jobmanager/; s/^  address: 0.0.0.0/  address: flink-jobmanager/' \
    /opt/flink/conf/config.yaml
