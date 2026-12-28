"""Наскрізний тест демонстраційного режиму у справжньому браузері.

uv run playwright install chromium && uv run pytest e2e
"""

import os
import re
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest
import yaml
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
WAIT = 30_000


@pytest.fixture(scope="module")
def demo_url():
    with socket.socket() as s:
        s.bind(("localhost", 0))
        port = s.getsockname()[1]
    command = [sys.executable, "-m", "streamlit", "run", "tests/demo_app.py"]
    server = subprocess.Popen(
        [*command, f"--server.port={port}"],
        cwd=ROOT,
        env={**os.environ, "PYTHONPATH": "."},
    )
    url = f"http://localhost:{port}"
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen(f"{url}/_stcore/health", timeout=1)
                break
            except OSError:
                time.sleep(0.5)
        else:
            pytest.fail("Streamlit не запустився")
        yield url
    finally:
        server.terminate()
        server.wait()


@pytest.fixture
def page(demo_url):
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(locale="uk-UA")
        page.goto(demo_url)
        yield page
        browser.close()


def test_question_contract_and_history(page):
    chat = page.get_by_test_id("stChatInputTextArea")
    chat.fill("Які поля обов'язкові в контракті події?", timeout=WAIT)
    chat.press("Enter")
    # Браузер отримує саме obsidian://, Streamlit не вирізає цю схему.
    source = page.get_by_role("link", name=re.compile("Контракт події#")).first
    expect(source).to_have_attribute("href", re.compile("^obsidian://"), timeout=WAIT)

    page.get_by_role("tab", name="Команда агентів").click()
    page.get_by_label("Опис події").fill("Користувач переглянув сторінку сайту.")
    page.get_by_role("button", name="Спроєктувати контракт").click()
    expect(page.get_by_role("heading", name="Поля payload")).to_be_visible(timeout=WAIT)

    with page.expect_download() as download:
        page.get_by_role("button", name="Завантажити asyncapi.yaml").click()
    assert download.value.suggested_filename == "page.viewed.asyncapi.yaml"
    spec = yaml.safe_load(Path(download.value.path()).read_text(encoding="utf-8"))
    assert spec["channels"]["pageViewed"]["address"] == "page.viewed"

    save = page.get_by_role("button", name="Зберегти в Obsidian (Inbox)")
    expect(save).to_be_disabled()
    page.get_by_label("Ваше ім'я").fill("Іваненко")
    page.get_by_text("Я перевірив(-ла)").click()
    expect(save).to_be_enabled(timeout=WAIT)
    save.click()
    expect(page.get_by_text("Збережено: Inbox/")).to_be_visible(timeout=WAIT)

    page.get_by_role("tab", name="Історія і метрики").click()
    expect(page.get_by_role("button", name="Експорт CSV")).to_be_visible()
