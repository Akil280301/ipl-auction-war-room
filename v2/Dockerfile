FROM python:3.12-slim AS app
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 8501
CMD ["streamlit", "run", "app.py", "--server.address=0.0.0.0", "--server.port=8501"]

# docker build --target pipeline -t auction-pipeline .   &&   docker run --rm -v "$PWD/data:/app/data" auction-pipeline
FROM app AS pipeline
COPY requirements-data.txt .
RUN pip install --no-cache-dir -r requirements-data.txt
CMD ["python", "pipeline.py"]
