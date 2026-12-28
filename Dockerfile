FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.14 /uv /bin/
WORKDIR /srv
ENV UV_LINK_MODE=copy PATH="/srv/.venv/bin:$PATH"

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY .streamlit .streamlit
COPY app app
COPY kb kb
COPY workbench workbench
COPY streamlit_app.py ./

RUN useradd --uid 1000 --create-home app && install -d -o app /data
USER app
ENV OBSIDIAN_VAULT=/vault CHROMA_PATH=/chroma WORKBENCH_DB=/data/workbench.db
VOLUME ["/vault", "/chroma", "/data"]

EXPOSE 8501
HEALTHCHECK CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health')"]
# Усередині контейнера слухаємо всі адреси; доступ обмежує -p 127.0.0.1:8501:8501.
CMD ["streamlit", "run", "streamlit_app.py", "--server.address=0.0.0.0"]
