"""Готові відповіді агентів для тестів."""

from typing import Any

DESIGNER = "event contract designer"
CONSUMER = "consumer advocate"
RELIABILITY = "messaging reliability engineer"
ARCHITECT = "lead architect"

REQUEST = "Користувач переглянув сторінку; подію читають сервіс сесій і дашборд."


def field(name, kind, example, required=True, personal_data=False):
    return {
        "name": name,
        "type": kind,
        "required": required,
        "personal_data": personal_data,
        "description": f"опис {name}",
        "example": example,
    }


GOOD: dict[str, Any] = {
    "event_name": "page.viewed",
    "producer": "collector",
    "consumers": ["sessionizer", "dashboard"],
    "fields": [
        field("eventId", "uuid", "0197a3c2-7b1e-7c4d-9a55-3f2e1d0c9b8a"),
        field("occurredAt", "date-time", "2026-01-15T10:15:30.123Z"),
        field("schemaVersion", "integer", "1"),
        field("userKey", "string", "anon-7f3a"),
        field("sequence", "integer", "17"),
        field("pageUrl", "string", "https://example.com/pricing"),
    ],
    "queue_type": "stream",
    "ordering_key": "userKey",
    "retention": "8D",
    "dead_letter_exchange": "",
    "rationale": "Двоє споживачів перечитують історію.",
    "assumptions": ["Історію зберігають 8 діб"],
}
CONSUMER_REVIEW = {
    "usability": 4,
    "missing_data": [],
    "evolution": ["додати referrer: сумісна зміна"],
}
RELIABILITY_REVIEW = {
    "risks": [
        {
            "category": "duplicates",
            "severity": "medium",
            "description": "повторна доставка",
            "mitigation": "дедуплікація за eventId",
        }
    ]
}
APPROVE = {"decision": "APPROVE", "comments": []}
REVISE = {"decision": "REVISE", "comments": ["додай поле referrer"]}


def script(**changes):
    """Щасливий сценарій; аргументи замінюють відповіді окремих агентів."""
    replies = {
        "designer": [GOOD],
        "consumer": [CONSUMER_REVIEW],
        "reliability": [RELIABILITY_REVIEW],
        "architect": [APPROVE],
        **changes,
    }
    markers = {
        "designer": DESIGNER,
        "consumer": CONSUMER,
        "reliability": RELIABILITY,
        "architect": ARCHITECT,
    }
    return {markers[name]: answers for name, answers in replies.items()}
