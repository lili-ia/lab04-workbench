"""Інтерфейс Streamlit без браузера: streamlit.testing.v1.AppTest."""

import pytest
from streamlit.testing.v1 import AppTest

from tests.fake_service import build_fake_service
from tests.fixtures import REQUEST, REVISE

APP = "../streamlit_app.py"
RUN = "Спроєктувати контракт"
SAVE = "Зберегти в Obsidian (Inbox)"


def start(service) -> AppTest:
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state["service"] = service
    return at.run()


def button(at, label):
    return next(b for b in at.button if b.label == label)


def run_team(at, request=REQUEST):
    at.text_area[0].input(request)
    return button(at, RUN).click().run()


def test_three_tabs(service):
    at = start(service)
    assert not at.exception
    assert [t.label for t in at.tabs] == [
        "Питання до бази знань",
        "Команда агентів",
        "Історія і метрики",
    ]


def test_chat_keeps_history_and_shows_sources(service):
    at = start(service)
    at.chat_input[0].set_value("Які поля обов'язкові в контракті події?").run()
    at.chat_input[0].set_value("Коли потрібна quorum queue?").run()
    assert not at.exception
    assert [m.name for m in at.chat_message] == ["user", "assistant"] * 2
    text = at.chat_message[1].markdown[0].value
    assert "Фрагменти, знайдені асистентом" in text and "(obsidian://open" in text


def test_contract_is_saved_only_after_human_approval(service):
    at = run_team(start(service))
    assert not at.exception
    assert any("## Поля payload" in md.value for md in at.markdown)
    assert at.code[0].value.startswith("asyncapi: 3.0.0")
    assert button(at, SAVE).disabled
    at.text_input[0].input("Іваненко").run()
    assert button(at, SAVE).disabled  # самого імені замало
    at.checkbox[0].check().run()
    button(at, SAVE).click().run()
    assert "Збережено" in at.success[0].value
    assert button(at, SAVE).disabled  # другої копії не буде
    assert len(list((service.vault / "Inbox").glob("*.md"))) == 1


def test_new_run_needs_new_approval(service):
    at = run_team(start(service))
    at.text_input[0].input("Іваненко")
    at.checkbox[0].check().run()
    run_team(at)
    assert at.checkbox[0].value is False and button(at, SAVE).disabled


def test_unapproved_contract_has_warning(tmp_path):
    at = run_team(start(build_fake_service(tmp_path, architect=[REVISE])))
    assert "не погодив" in at.warning[0].value


@pytest.mark.parametrize("request_text", ["", "клік"])
def test_bad_request_is_explained(service, request_text):
    at = run_team(start(service), request_text)
    assert not at.exception and at.warning
    assert SAVE not in [b.label for b in at.button]


def test_run_limit_disables_button(service):
    at = start(service)
    at.session_state["team_runs"] = 10
    assert button(at.run(), RUN).disabled


def test_api_failure_is_shown_without_old_contract(service, monkeypatch):
    at = run_team(start(service))

    def fail(*args, **kwargs):
        raise RuntimeError("503 UNAVAILABLE")

    monkeypatch.setattr(service, "run_team", fail)
    run_team(at)
    assert not at.exception and "503" in at.error[0].value
    assert not at.code


def test_history_shows_runs(service):
    at = run_team(start(service))
    assert len(at.dataframe[0].value) == 1
    assert at.dataframe[0].value["stop_reason"][0] == "approved"


@pytest.mark.parametrize("name", ["GEMINI_API_KEY", "OBSIDIAN_VAULT"])
def test_missing_configuration_is_reported(monkeypatch, tmp_path, name):
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setenv("OBSIDIAN_VAULT", str(tmp_path))
    monkeypatch.setenv(name, "")  # порожнє значення не дає .env його підставити
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    assert "Не вдалося запустити сервіс" in at.error[0].value
    assert name in at.error[0].value


def test_demo_mode_works():
    at = AppTest.from_file("demo_app.py", default_timeout=60).run()
    run_team(at)
    assert not at.exception and at.code
    assert "Демонстраційний режим" in at.info[0].value
