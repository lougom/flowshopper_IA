# Image du service de recommandation
FROM python:3.12-slim

WORKDIR /app
RUN pip install --no-cache-dir uv

# Les dépendances d'abord : Docker les garde en cache tant que ces fichiers ne changent pas
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY paths.py ./
COPY src ./src

# Les CSV sont montés dans /app/data, les effacements gardés dans /app/state
ENV RECO_ERASED_FILE=/app/state/effaces.json
RUN mkdir -p /app/state

EXPOSE 8000
CMD ["uv", "run", "--no-dev", "uvicorn", "src.api.api:app", "--host", "0.0.0.0", "--port", "8000"]
