FROM python:3.12-slim
RUN pip install --no-cache-dir dbt-core==1.8.9 dbt-postgres==1.8.2
WORKDIR /dbt
ENV DBT_PROFILES_DIR=/dbt
COPY . /dbt
RUN useradd --create-home --uid 1000 dbt && chown -R dbt /dbt
USER dbt
ENTRYPOINT ["dbt"]
CMD ["build"]
