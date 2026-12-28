"""Журнал запусків у тимчасовій базі."""

import sqlite3

import pytest

from workbench.storage import HistoryStore


@pytest.fixture
def store(tmp_path):
    return HistoryStore(tmp_path / "history.db")


def test_summary_counts_only_rated_runs_of_one_kind(store):
    first = store.add("team", "а", "звіт", 4, 1000, 10.0, "approved")
    second = store.add("team", "б", "звіт", 8, 3000, 30.0, "approved")
    store.add("team", "в", "звіт", 6, 2000, 20.0, "max_drafts")
    store.add("ask", "г", "відповідь", 2, 500, 3.0)
    store.rate(first, 1)
    store.rate(second, 0)
    store.mark_saved(first, "Inbox/а.md")
    assert store.summary("team") == {
        "runs": 3,
        "avg_calls": 6,
        "avg_tokens": 2000,
        "avg_seconds": 20,
        "positive_share": 0.5,
        "saved": 1,
    }
    assert [r["input"] for r in store.list()] == ["г", "в", "б", "а"]


def test_invalid_kind_and_rating_are_rejected(store):
    run_id = store.add("ask", "а", "б", 1, 1, 1.0)
    with pytest.raises(sqlite3.IntegrityError):
        store.add("other", "а", "б", 1, 1, 1.0)
    with pytest.raises(sqlite3.IntegrityError):
        store.rate(run_id, 5)
    assert store.get(run_id)["rating"] is None
