"""Артефакти етапу проєктування: специфікація AsyncAPI і нотатка бази знань."""

import re
from datetime import date
from pathlib import Path

import frontmatter
import yaml

from app.nodes import example_payload
from kb.vault import INBOX

# Типи контракту, яких немає в JSON Schema, стають рядком із форматом.
FORMATS = {"uuid", "date-time"}
CITATION = re.compile(r"\s*\[\[.+?\]\]")


def _property(field: dict) -> dict:
    kind = field["type"]
    schema = {"type": "string", "format": kind} if kind in FORMATS else {"type": kind}
    # Посилання на нотатки в описі поля нічого не дають тому, хто читає специфікацію.
    schema["description"] = CITATION.sub("", field["description"])
    if field["personal_data"]:
        schema["x-personal-data"] = True
    return schema


def _queue(contract: dict) -> dict:
    """Параметри черги. AMQP-прив'язка AsyncAPI не описує stream, тому це розширення."""
    kind = contract["queue_type"]
    arguments = {"x-queue-type": "quorum" if kind == "quorum" else "stream"}
    if contract["retention"]:
        arguments["x-max-age"] = contract["retention"]
    if contract["dead_letter_exchange"]:
        arguments["x-dead-letter-exchange"] = contract["dead_letter_exchange"]
    queue = {"type": kind, "arguments": arguments}
    if contract["ordering_key"]:
        queue["orderingKey"] = contract["ordering_key"]
    return queue


def to_asyncapi(contract: dict) -> str:
    """Специфікація AsyncAPI 3.0: з неї генерують документацію і класи події."""
    name, fields = contract["event_name"], contract["fields"]
    head, *tail = [w for w in re.split(r"\W+|_", name) if w] or ["event"]
    message = head + "".join(word[:1].upper() + word[1:] for word in tail)
    spec = {
        "asyncapi": "3.0.0",
        "info": {
            "title": f"Контракт події {name}",
            "version": "1.0.0",
            "description": contract["rationale"],
            "x-assumptions": contract["assumptions"],
        },
        "defaultContentType": "application/json",
        "channels": {
            message: {
                "address": name,
                "messages": {message: {"$ref": f"#/components/messages/{message}"}},
                "x-rabbitmq-queue": _queue(contract),
                "x-consumers": contract["consumers"],
            }
        },
        "operations": {
            f"publish{message[:1].upper()}{message[1:]}": {
                "action": "send",
                "channel": {"$ref": f"#/channels/{message}"},
                "summary": f"Подію публікує {contract['producer']}",
            }
        },
        "components": {
            "messages": {
                message: {
                    "name": name,
                    "payload": {
                        "type": "object",
                        "required": [f["name"] for f in fields if f["required"]],
                        "properties": {f["name"]: _property(f) for f in fields},
                    },
                    "examples": [{"payload": example_payload(fields)}],
                }
            }
        },
    }
    return yaml.safe_dump(spec, allow_unicode=True, sort_keys=False, width=88)


def file_stem(event_name: str) -> str:
    """Безпечне ім'я файла: назву події пише модель."""
    return re.sub(r"[^\w.-]", "", event_name).strip(".")[:80] or "event"


def to_vault_note(event_name: str, report: str, run_id: str, reviewer: str) -> str:
    post = frontmatter.Post(
        report,
        tags=["контракт", "generated", "approved"],
        source=f"workbench run {run_id}",
        approved_by=reviewer,
        event=event_name,
        updated=date.today(),
    )
    return frontmatter.dumps(post, sort_keys=False) + "\n"


def save_to_inbox(vault: Path, note: str, title: str) -> Path:
    """Пише лише в Inbox сховища і ніколи не перезаписує наявну нотатку."""
    inbox = vault / INBOX
    if inbox.is_symlink():
        raise ValueError(f"{INBOX} веде за межі сховища")
    inbox.mkdir(exist_ok=True)
    n = 1
    while True:
        path = inbox / (f"{title}.md" if n == 1 else f"{title} ({n}).md")
        try:
            with path.open("x", encoding="utf-8") as out:
                out.write(note)
            return path
        except FileExistsError:
            n += 1
