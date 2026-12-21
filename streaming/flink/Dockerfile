FROM flink:1.20.0-scala_2.12-java17

# Connecteur Kafka pour Flink SQL (Maven Central).
ARG KAFKA_CONNECTOR=3.4.0-1.20
RUN wget -q -P /opt/flink/lib \
    https://repo1.maven.org/maven2/org/apache/flink/flink-sql-connector-kafka/${KAFKA_CONNECTOR}/flink-sql-connector-kafka-${KAFKA_CONNECTOR}.jar

# Reporter Prometheus (fourni dans /opt/flink/opt, activé en le plaçant dans plugins/).
RUN mkdir -p /opt/flink/plugins/metrics-prometheus \
    && cp /opt/flink/opt/flink-metrics-prometheus-*.jar /opt/flink/plugins/metrics-prometheus/

COPY sql /opt/flink/sql
COPY supervise.sh /opt/flink/supervise.sh

# Adresse du jobmanager pour tous les rôles (dont le client SQL qui soumet le job).
RUN sed -i 's/^    address: localhost/    address: flink-jobmanager/; s/^  address: 0.0.0.0/  address: flink-jobmanager/' \
    /opt/flink/conf/config.yaml
