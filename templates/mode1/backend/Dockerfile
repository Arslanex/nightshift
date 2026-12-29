FROM python:3.14-slim
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv
WORKDIR /srv/backend
ENV UV_NO_CACHE=1 PATH=/srv/backend/.venv/bin:$PATH PYTHONPATH=/srv/backend/src PYTHONUNBUFFERED=1
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev
COPY alembic.ini ./
COPY migrations ./migrations
COPY src ./src
RUN chmod -R a+rX pyproject.toml alembic.ini migrations src  # kaynak kısıtlı umask ile kopyalanmış olabilir
USER nobody
EXPOSE 8000
# Erişim logunu nginx yazar. Migration burada çalışmaz; ayrı adımdır: deploy/scripts/migrate.sh
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
