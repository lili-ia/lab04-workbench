"""Справжні запуски через сервісний шар; запити, що вже є в журналі, пропускаються.

uv run python -m eval.run_real    # потрібен .env; результат: журнал і eval/runs.csv
"""

import csv
import json
from pathlib import Path

from workbench.service import build_service

HERE = Path(__file__).parent


def main() -> None:
    service = build_service()
    done = {(r["kind"], r["input"]) for r in service.runs()}
    actions = {"ask": service.ask, "team": service.run_team}
    for kind, requests in json.loads(
        (HERE / "requests.json").read_text("utf-8")
    ).items():
        for request in requests:
            if (kind, request) in done:
                continue
            try:
                run_id = actions[kind](request).run_id
            except Exception as exc:  # noqa: BLE001 - перевантаження API не спиняє решту
                print(f"ПОМИЛКА {kind}: {request[:50]}: {exc}")
                continue
            row = service.history.get(run_id)
            print(
                kind, row["seconds"], row["llm_calls"], row["stop_reason"], request[:50]
            )
    rows = service.runs()
    with (HERE / "runs.csv").open("w", newline="", encoding="utf-8") as out:
        writer = csv.DictWriter(out, rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
