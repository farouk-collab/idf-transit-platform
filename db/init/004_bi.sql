-- Accès BI en lecture seule : Metabase et Power BI ne voient que le schéma « bi » (modèles dbt).
CREATE SCHEMA IF NOT EXISTS bi;
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'bi_reader') THEN
        CREATE ROLE bi_reader LOGIN PASSWORD 'bi_reader';  -- mot de passe de dev ; secret Kubernetes en E10
    END IF;
END $$;
GRANT CONNECT ON DATABASE transit TO bi_reader;
GRANT USAGE ON SCHEMA bi TO bi_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA bi TO bi_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA bi GRANT SELECT ON TABLES TO bi_reader;
