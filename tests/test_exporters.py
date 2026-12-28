"""Специфікація AsyncAPI і нотатка для сховища."""

import frontmatter
import pytest
import yaml
from jsonschema import Draft7Validator, FormatChecker

from tests.fixtures import GOOD, field
from workbench.exporters import file_stem, save_to_inbox, to_asyncapi, to_vault_note

QUORUM = {
    **GOOD,
    "queue_type": "quorum",
    "ordering_key": "",
    "retention": "",
    "dead_letter_exchange": "orders.dlx",
}


def test_asyncapi_describes_the_contract():
    spec = yaml.safe_load(to_asyncapi(GOOD))
    assert spec["asyncapi"] == "3.0.0"
    channel = spec["channels"]["pageViewed"]
    assert channel["address"] == "page.viewed"
    assert channel["x-rabbitmq-queue"] == {
        "type": "stream",
        "arguments": {"x-queue-type": "stream", "x-max-age": "8D"},
        "orderingKey": "userKey",
    }
    operation = spec["operations"]["publishPageViewed"]
    assert operation["channel"]["$ref"] == "#/channels/pageViewed"


def test_example_is_valid_against_exported_schema():
    contract = {
        **GOOD,
        "fields": GOOD["fields"]
        + [
            field("tags", "array", '["a"]', required=False),
            field("email", "string", "a@example.com", personal_data=True),
        ],
    }
    message = yaml.safe_load(to_asyncapi(contract))["components"]["messages"]
    payload = message["pageViewed"]["payload"]
    example = message["pageViewed"]["examples"][0]["payload"]
    validator = Draft7Validator(payload, format_checker=FormatChecker())
    assert validator.is_valid(example)
    assert not validator.is_valid({**example, "sequence": "17"})
    assert not validator.is_valid({k: example[k] for k in example if k != "eventId"})
    assert "tags" not in payload["required"]
    assert payload["properties"]["email"]["x-personal-data"] is True


def test_citations_are_removed_from_field_descriptions():
    cited = {**GOOD["fields"][0], "description": "ID події [[Контракт події#Поля]]."}
    text = to_asyncapi({**GOOD, "fields": [cited]})
    assert "description: ID події." in text and "[[" not in text


def test_quorum_has_dead_letter_exchange_and_no_retention():
    channel = yaml.safe_load(to_asyncapi(QUORUM))["channels"]["pageViewed"]
    assert channel["x-rabbitmq-queue"] == {
        "type": "quorum",
        "arguments": {
            "x-queue-type": "quorum",
            "x-dead-letter-exchange": "orders.dlx",
        },
    }


@pytest.mark.parametrize("name", ["", "../../etc/passwd", "..", "а/б"])
def test_model_cannot_choose_a_path(name):
    stem = file_stem(name)
    assert stem and "/" not in stem and not stem.startswith(".")
    yaml.safe_load(to_asyncapi({**GOOD, "event_name": name}))


def test_note_is_never_overwritten(tmp_path):
    note = to_vault_note("page.viewed", "# Звіт", "abc", 'Ім\'я: "лапки"')
    first = save_to_inbox(tmp_path, note, "Контракт page.viewed")
    second = save_to_inbox(tmp_path, "інший текст", "Контракт page.viewed")
    assert first.parent.name == "Inbox" and second.name == "Контракт page.viewed (2).md"
    saved = frontmatter.loads(first.read_text(encoding="utf-8"))
    assert saved["approved_by"] == 'Ім\'я: "лапки"' and saved.content == "# Звіт"


def test_symlinked_inbox_is_rejected(tmp_path):
    vault, outside = tmp_path / "vault", tmp_path / "outside"
    vault.mkdir()
    outside.mkdir()
    (vault / "Inbox").symlink_to(outside)
    with pytest.raises(ValueError):
        save_to_inbox(vault, "текст", "Контракт")
    assert not list(outside.iterdir())
