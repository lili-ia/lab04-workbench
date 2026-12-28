"""Детерміновані вузли графа: перевірки і маршрутизація без LLM."""

import json
import re
import uuid
from datetime import datetime

from google.adk import Context, Event

MAX_DRAFTS = 3  # скільки чернеток може написати проєктувальник
MIN_REQUEST_CHARS = 15
MAX_REQUEST_CHARS = 2000
ENVELOPE = {"eventId": "uuid", "occurredAt": "date-time", "schemaVersion": "integer"}
FRAGMENT_SOURCE = re.compile(r'<fragment source="(\[\[.+?\]\])"')
# shortcut: лише часті неправильні дієслова, доповнити після хибного спрацювання
IRREGULAR = {"sent", "paid", "lost", "found", "made", "read", "built", "sold", "won"}


def as_text(node_input) -> str:
    """Перше повідомлення графа надходить як types.Content, а не рядок."""
    if hasattr(node_input, "parts"):
        return "".join(p.text or "" for p in node_input.parts or [])
    return str(node_input or "")


def intake(ctx: Context, node_input) -> Event:
    """Перевіряє запит користувача і готує стан."""
    text = as_text(node_input).strip()
    # Сесія Playground живе кілька запитів: чернетка попереднього не має лишитися.
    ctx.state.update({"drafts": 0, "feedback": "", "contract": "", "kb_context": ""})
    if len(text) < MIN_REQUEST_CHARS:
        return Event(route="reject", output="опишіть подію щонайменше одним реченням.")
    if len(text) > MAX_REQUEST_CHARS:
        return Event(
            route="reject",
            output=f"запит довший за {MAX_REQUEST_CHARS} символів, скоротіть його.",
        )
    ctx.state["request"] = text
    return Event(route="ok", output=text)


def example_matches(kind: str, value: str) -> bool:
    try:
        if kind == "uuid":
            uuid.UUID(value)
        elif kind == "date-time":
            return datetime.fromisoformat(value).tzinfo is not None
        elif kind == "string":
            return bool(value.strip())
        else:
            parsed = json.loads(value)
            if kind in ("integer", "number"):
                numeric = int if kind == "integer" else (int, float)
                return isinstance(parsed, numeric) and not isinstance(parsed, bool)
            return isinstance(
                parsed, {"boolean": bool, "array": list, "object": dict}[kind]
            )
    except ValueError:
        return False
    return True


def contract_issues(contract: dict) -> list[str]:
    """Формальні вимоги до контракту, які перевіряє код, а не модель."""
    issues = []
    name = contract.get("event_name", "")
    verb = re.split(r"[._-]", name)[-1]
    if not re.fullmatch(r"[a-z][a-z0-9_-]*(\.[a-z][a-z0-9_-]*)+", name):
        issues.append(f"Назва події {name!r} не має вигляду page.viewed.")
    elif not (verb.endswith("ed") or verb in IRREGULAR):
        issues.append(
            f"Назва події {name!r} не закінчується дієсловом у минулому часі."
        )
    if not contract.get("consumers"):
        issues.append("Не вказано жодного споживача.")

    fields = contract.get("fields") or []
    names = [f["name"] for f in fields]
    if not 5 <= len(fields) <= 15:
        issues.append(f"Потрібно 5-15 полів payload, отримано {len(fields)}.")
    for repeated in sorted({n for n in names if names.count(n) > 1}):
        issues.append(f"Поле {repeated} повторюється.")
    required = {f["name"]: f["type"] for f in fields if f["required"]}
    for field, kind in ENVELOPE.items():
        if required.get(field) != kind:
            issues.append(f"{field} має бути обов'язковим полем типу {kind}.")
    for f in fields:
        if not re.fullmatch(r"[a-z][a-zA-Z0-9]*", f["name"]):
            issues.append(f"Назва поля {f['name']!r} не в camelCase.")
        if not example_matches(f["type"], f["example"]):
            issues.append(
                f"Приклад {f['example']!r} поля {f['name']} не відповідає типу {f['type']}."
            )

    key, queue = contract.get("ordering_key"), contract.get("queue_type")
    if key and key not in required:
        issues.append(f"Ключ порядку {key} має бути обов'язковим полем payload.")
    if key and required.get("sequence") != "integer":
        issues.append(
            "Порядок важливий, тому потрібне обов'язкове поле sequence типу integer."
        )
    if queue == "super-stream" and not key:
        issues.append("super-stream потребує ключа порядку для вибору партиції.")
    retention, dlx = contract.get("retention"), contract.get("dead_letter_exchange")
    if queue == "quorum":
        if not dlx:
            issues.append("quorum потребує dead_letter_exchange.")
        if retention:
            issues.append("quorum не має retention: поле має бути порожнім.")
    else:
        if not re.fullmatch(r"[1-9]\d*[YMDhms]", retention or ""):
            issues.append(
                f"{queue} потребує retention у форматі x-max-age, наприклад 8D."
            )
        if dlx:
            issues.append(
                f"{queue} не підтримує dead letter exchange: поле має бути порожнім."
            )
    return issues


def contract_check(ctx: Context, node_input) -> Event:
    """Невалідний контракт повертається автору без витрат на рецензентів."""
    ctx.state["drafts"] = ctx.state.get("drafts", 0) + 1
    issues = contract_issues(node_input or {})
    ctx.state["format_issues"] = issues
    if issues and ctx.state["drafts"] < MAX_DRAFTS:
        ctx.state["feedback"] = "Виправ формальні помилки: " + " ".join(issues)
        return Event(route="fix", output=issues)
    return Event(route="ok", output=node_input)  # на останній спробі лише фіксуємо


def gate(ctx: Context, node_input) -> Event:
    """Рішення архітектора і ліміт чернеток визначають, куди йти далі."""
    verdict = node_input or {}
    if verdict.get("decision") == "APPROVE":
        ctx.state["stop_reason"] = "approved"
        return Event(route="publish", output=verdict)
    if ctx.state.get("drafts", 0) >= MAX_DRAFTS:
        ctx.state["stop_reason"] = "max_drafts"
        return Event(route="publish", output=verdict)
    ctx.state["feedback"] = "; ".join(verdict.get("comments", []))
    return Event(route="revise", output=verdict)


def _cell(value) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def example_payload(fields: list[dict]) -> dict:
    payload = {}
    for f in fields:
        try:
            is_text = f["type"] in ("string", "uuid", "date-time")
            payload[f["name"]] = f["example"] if is_text else json.loads(f["example"])
        except ValueError:
            payload[f["name"]] = f["example"]
    return payload


def render_report(state: dict) -> str:
    """Збирає підсумковий Markdown зі стану сесії."""
    contract = state.get("contract") or {}
    consumer = state.get("consumer_review") or {}
    risks = (state.get("reliability_review") or {}).get("risks", [])
    verdict = state.get("verdict") or {}
    fields = contract.get("fields", [])

    def bullets(items):
        return [f"- {i}" for i in items] or ["- немає"]

    lines = [
        f"# Контракт події {contract.get('event_name', '?')}",
        "",
        f"- Публікує: {contract.get('producer', '')}",
        f"- Читають: {'; '.join(contract.get('consumers', []))}",
        f"- Черга RabbitMQ: {contract.get('queue_type', '?')}",
        f"- Ключ порядку: {contract.get('ordering_key') or 'не потрібен'}",
        f"- Зберігання (x-max-age): {contract.get('retention') or 'немає'}",
        f"- Dead letter exchange: {contract.get('dead_letter_exchange') or 'немає'}",
        "",
        contract.get("rationale", ""),
        "",
        "## Поля payload",
        "| Поле | Тип | Обов'язкове | Персональні дані | Опис |",
        "|---|---|---|---|---|",
        *[
            f"| {_cell(f['name'])} | {f['type']} | {'так' if f['required'] else 'ні'} | "
            f"{'так' if f['personal_data'] else 'ні'} | {_cell(f['description'])} |"
            for f in fields
        ],
        "",
        "## Приклад payload",
        "```json",
        json.dumps(example_payload(fields), ensure_ascii=False, indent=2),
        "```",
        "",
        "## Припущення",
        *bullets(contract.get("assumptions", [])),
        "",
        f"## Погляд споживачів (придатність {consumer.get('usability', '?')}/5)",
        "Бракує даних:",
        *bullets(consumer.get("missing_data", [])),
        "",
        "Еволюція схеми:",
        *bullets(consumer.get("evolution", [])),
        "",
        "## Ризики",
        *bullets(
            f"**{r['category']}** ({r['severity']}): {r['description']} → {r['mitigation']}"
            for r in risks
        ),
    ]
    if sources := FRAGMENT_SOURCE.findall(state.get("kb_context", "")):
        lines += ["", "## Фрагменти бази знань, передані команді", *bullets(sources)]
    lines += [
        "",
        "## Рішення",
        (
            f"{verdict.get('decision', '?')}, чернеток: {state.get('drafts', 0)}, "
            f"причина зупинки: {state.get('stop_reason', '?')}."
        ),
    ]
    if verdict.get("decision") == "REVISE":
        lines += ["", "Невиконані зауваження:", *bullets(verdict.get("comments", []))]
    if state.get("format_issues"):
        lines += ["", "Формальні помилки:", *bullets(state["format_issues"])]
    return "\n".join(lines)


def publish(ctx: Context, node_input) -> Event:
    report = render_report(ctx.state.to_dict())
    ctx.state["report"] = report
    return Event(message=report, output=report)


def reject(ctx: Context, node_input) -> Event:
    return Event(message=f"Запит відхилено: {node_input}", output=None)
