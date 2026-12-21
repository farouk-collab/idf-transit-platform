FROM python:3.12-slim
RUN pip install --no-cache-dir requests==2.32.3
COPY provision.py /provision.py
CMD ["python", "/provision.py"]
