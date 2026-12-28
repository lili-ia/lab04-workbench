"""Модульні тести детермінованих функцій."""

import pytest

from app.nodes import contract_issues, example_matches, render_report
from tests.fixtures import (
    APPROVE,
    CONSUMER_REVIEW,
    GOOD,
    RELIABILITY_REVIEW,
    REVISE,
    field,
)


def without(name):
    return [f for f in GOOD["fields"] if f["name"] != name]


def test_valid_contracts_have_no_issues():
    quorum = {
        **GOOD,
        "queue_type": "quorum",
        "retention": "",
        "dead_letter_exchange": "orders.dlx",
    }
    assert contract_issues(GOOD) == []
    assert contract_issues(quorum) == []


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"event_name": "PageViewed"}, "не має вигляду"),
        ({"event_name": "page.view"}, "минулому часі"),
        ({"consumers": []}, "споживача"),
        ({"fields": without("eventId")}, "eventId"),
        ({"fields": without("sequence")}, "sequence"),
        (
            {"fields": GOOD["fields"] + [field("pageUrl", "string", "x")]},
            "повторюється",
        ),
        ({"fields": GOOD["fields"] + [field("page_id", "string", "x")]}, "camelCase"),
        ({"fields": GOOD["fields"] + [field("size", "integer", "багато")]}, "Приклад"),
        ({"fields": GOOD["fields"][:4]}, "5-15 полів"),
        ({"ordering_key": "sessionId"}, "Ключ порядку"),
        ({"queue_type": "super-stream", "ordering_key": ""}, "партиції"),
        ({"retention": "8 днів"}, "x-max-age"),
        ({"dead_letter_exchange": "dlx"}, "не підтримує dead letter"),
        ({"queue_type": "quorum", "retention": ""}, "потребує dead_letter_exchange"),
        ({"queue_type": "quorum", "dead_letter_exchange": "dlx"}, "не має retention"),
    ],
)
def test_each_rule_is_checked(change, expected):
    assert any(expected in issue for issue in contract_issues({**GOOD, **change}))


@pytest.mark.parametrize(
    ("kind", "good", "bad"),
    [
        ("uuid", "0197a3c2-7b1e-7c4d-9a55-3f2e1d0c9b8a", "abc"),
        ("date-time", "2026-01-15T10:15:30Z", "2026-01-15T10:15:30"),
        ("integer", "5", "5.5"),
        ("number", "5.5", "true"),
        ("boolean", "true", "1"),
        ("array", '["a"]', "a, b"),
        ("object", '{"a": 1}', "[]"),
        ("string", "a", " "),
    ],
)
def test_example_matches_type(kind, good, bad):
    assert example_matches(kind, good)
    assert not example_matches(kind, bad)


def test_report_is_built_from_state():
    state = {
        "contract": GOOD,
        "consumer_review": CONSUMER_REVIEW,
        "reliability_review": RELIABILITY_REVIEW,
        "verdict": APPROVE,
        "drafts": 2,
        "stop_reason": "approved",
    }
    report = render_report(state)
    assert "# Контракт події page.viewed" in report
    assert '"sequence": 17' in report  # число, а не рядок
    assert "**duplicates** (medium)" in report
    assert "APPROVE, чернеток: 2" in report and "Невиконані" not in report

    report = render_report({**state, "verdict": REVISE, "format_issues": ["помилка"]})
    assert "додай поле referrer" in report and "Формальні помилки" in report
