# Demo image for Render (Docker web service). Secrets come from the environment.
# Render sets PORT; 7860 is the default for local `docker run`.
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.11.18 /uv /usr/local/bin/uv
RUN useradd --create-home --uid 1000 app

WORKDIR /app
COPY --chown=app:app pyproject.toml uv.lock ./
COPY --chown=app:app src ./src
COPY --chown=app:app app ./app
RUN chown app:app /app
USER app
RUN uv sync --frozen --no-dev

ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PORT=7860
EXPOSE 7860
CMD ["sh", "-c", "exec streamlit run app/streamlit_app.py --server.port ${PORT} \
     --server.address 0.0.0.0 --server.headless true \
     --browser.gatherUsageStats false --client.showErrorDetails none"]
