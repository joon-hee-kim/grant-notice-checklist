# Container image of the API server (api.py)
#   docker build -t grant-notice-checklist .
#   docker run --rm -p 127.0.0.1:8000:8000 -e GEMINI_API_KEY grant-notice-checklist
# The API key is handed in when a container starts; it is never part of the image.
FROM python:3.13-slim

# No .pyc files are written, and log lines are printed at once instead of waiting in a buffer
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# The packages come first: Docker reuses this step in the next build as long as requirements.txt is unchanged.
# pip warns when it runs as root: on an ordinary Linux system, that can break Python packages the system itself
# installed. The Python of this image (in /usr/local) has none of those, so the warning is switched off.
COPY requirements.txt .
RUN pip install --no-cache-dir --root-user-action=ignore -r requirements.txt

# Only the files the server needs, one by one. The API key (.streamlit/secrets.toml), real notices, and results
# never get into the image, even if they are in the folder. The mock response lets the image run without a key.
COPY api.py .
COPY checklist/ checklist/
COPY tests/fixtures/sample_mock_response.json tests/fixtures/

# The server runs as a user without root rights, who owns the folder of the database (data/checklist.db)
RUN useradd --create-home appuser && mkdir data && chown appuser data
USER appuser

EXPOSE 8000
# 0.0.0.0 = every network address inside the container, so that the port published with -p reaches the server
CMD ["uvicorn", "api:app", "--host", "0.0.0.0", "--port", "8000"]
