FROM python:3.11-slim

ENV PORT=8000
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

# Install openenv-core and dependencies
RUN pip install --no-cache-dir "openenv-core[core]>=0.2.2" uvicorn fastapi pydantic

# Copy the package
COPY . /app/my_env

# Set working directory to parent so imports work
WORKDIR /

ENV PYTHONPATH=/

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"

CMD ["uvicorn", "my_env.server.app:app", "--host", "0.0.0.0", "--port", "8000"]
