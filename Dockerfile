# CloseProof: one image, three ways to run it.
#
#   docker compose up        the API, the dashboard and a planted batch
#   docker compose run --rm eval    reproduce the published numbers
#
# Python 3.12 to match CI, so the numbers a judge gets here are the
# numbers CI publishes.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# The dependency list alone first, so a code change does not reinstall
# the world.
COPY pyproject.toml ./
RUN python -m pip install --upgrade pip \
 && python -m pip install \
      "pydantic>=2.7" "PyYAML>=6.0" "SQLAlchemy>=2.0" "ortools>=9.10" \
      "fastapi>=0.115" "uvicorn[standard]>=0.30" "streamlit>=1.37" \
      "pytest>=8.0" "hypothesis>=6.100" "httpx>=0.27"

COPY . .

# A batch to look at, so the dashboard is not empty on first start. It is
# generated rather than committed: the generator is deterministic, so
# this is the same batch the published results were scored on.
RUN python -m generator.generate --seed 100 --n 500 --difficulty medium --out data/seed_100 \
 && python -m run --batch data/seed_100 --quiet

EXPOSE 8000 8501

CMD ["python", "-m", "uvicorn", "api.app:app", "--host", "0.0.0.0", "--port", "8000"]
