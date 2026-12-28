# lab04-workbench

Лабораторна робота № 4: робоче місце розробника бекенду для етапу проєктування. Застосунок відповідає на питання за базою знань з ЛР 2, запускає команду агентів з ЛР 3, яка складає контракт події для RabbitMQ, і експортує його як AsyncAPI 3.0.

- `streamlit_app.py` - інтерфейс, викликає лише методи сервісу;
- `workbench/` - сервіс, запуск агентів, журнал SQLite, експортери;
- `app/` - граф агентів ([ЛР 3](https://github.com/lili-ia/lab03-mas)) з вузлом контексту, асистент бази знань;
- `kb/` - база знань ([ЛР 2](https://github.com/lili-ia/lab02-knowledge));
- `tests/`, `e2e/` - тести без звернень до API, демонстраційний режим;
- `eval/` - запити і журнал справжніх запусків;
- `docs/` - [звіт](docs/report/), знімки екрана, приклад специфікації;
- [`WORKBENCH-CARD.md`](WORKBENCH-CARD.md) - паспорт робочого місця.

## Запуск

Потрібен [uv](https://docs.astral.sh/uv/). Демонстраційний режим працює без ключа і бази знань:

```bash
PYTHONPATH=. uv run streamlit run tests/demo_app.py    # http://localhost:8501
```

Для роботи зі справжньою моделлю скопіюйте `.env.example` у `.env`, впишіть `GEMINI_API_KEY` та шляхи до сховища й індексу:

```bash
uv run python -m kb.indexer                # лише якщо індексу з ЛР 2 немає або нотатки змінено
uv run streamlit run streamlit_app.py
uv run python -m eval.run_real             # запити з eval/requests.json, оновлює eval/runs.csv
```

## Тести

```bash
uv run pytest
uv run playwright install chromium && uv run pytest e2e
```

## Docker

```bash
docker build -t lab04-workbench .
docker run --rm -p 127.0.0.1:8501:8501 --env-file .env \
  -e OBSIDIAN_VAULT=/vault -e CHROMA_PATH=/chroma -e WORKBENCH_DB=/data/workbench.db \
  -v /шлях/kb-vault:/vault -v /шлях/chroma_data:/chroma -v workbench-data:/data \
  lab04-workbench
```

На Linux каталоги сховища та індексу мають бути доступні для запису користувачеві з uid 1000.

## Звіт

```bash
typst compile --root . docs/report/report.typ
```
