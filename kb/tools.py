"""Дії агента над базою знань. Повертають рядки-спостереження."""

import re
from collections.abc import Callable
from datetime import date
from pathlib import Path

from .config import load_config
from .store import KnowledgeStore, open_store
from .vault import INBOX, parse_note, resolve_note_path, strip_wikilinks

NOT_FOUND = "NOT_FOUND"
MAX_NOTE_CHARS = 4000
NOTE_TITLE = re.compile(r"\w[\w \-'’]{0,79}")  # без крапок і скісних рисок


def ask_human(path: str, content: str) -> bool:
    """Підтвердження запису в терміналі; без термінала відповідь завжди «ні»."""
    print(f"\nАгент хоче створити {path}:\n{'-' * 40}\n{content}\n{'-' * 40}")
    try:
        return input("Створити нотатку? [y/N] ").strip().lower() == "y"
    except EOFError:
        return False


def _as_data(text: str) -> str:
    """Текст нотатки не може сам закрити тег <fragment> чи <note>."""
    return re.sub(r"<(?=/?(fragment|note)\b)", "&lt;", strip_wikilinks(text))


class KnowledgeTools:
    def __init__(
        self,
        store: KnowledgeStore,
        vault: Path,
        top_k: int = 4,
        max_distance: float = 0.41,
        confirm: Callable[[str, str], bool] = ask_human,
    ):
        self.store, self.vault = store, vault.resolve()
        self.top_k, self.max_distance = top_k, max_distance
        self.confirm = confirm

    def search_knowledge(self, query: str, tag: str | None = None) -> str:
        """Семантичний пошук фрагментів нотаток, найближчих до запиту."""
        hits = self.store.search(query, self.top_k, tag)
        relevant = [h for h in hits if h.distance <= self.max_distance]
        if not relevant:
            best = f"{hits[0].distance:.3f}" if hits else "n/a"
            return (
                f"{NOT_FOUND}: no notes closer than {self.max_distance} "
                f"for query '{query}' (best distance: {best})."
            )
        return "\n".join(
            f'<fragment source="[[{h.title}#{h.heading.split(" > ")[-1]}]]" '
            f'path="{h.path}" distance="{h.distance:.3f}">\n'
            f"{_as_data(h.text)}\n</fragment>"
            for h in relevant
        )

    def read_note(self, path: str) -> str:
        """Повний текст нотатки зі сховища (для деталей поза фрагментом)."""
        try:
            file = resolve_note_path(self.vault, path)
        except ValueError as exc:
            return f"ERROR: {exc}"
        except FileNotFoundError:
            return f"{NOT_FOUND}: note '{path}' does not exist."
        note = parse_note(self.vault, file)
        text = _as_data(note.body).strip()
        if len(text) > MAX_NOTE_CHARS:
            text = text[:MAX_NOTE_CHARS] + "\n[...truncated]"
        return (
            f'<note source="[[{note.title}]]" path="{note.path}" '
            f'tags="{", ".join(note.tags)}" links="{", ".join(note.links) or "none"}">'
            f"\n{text}\n</note>"
        )

    def write_note(self, title: str, text: str) -> str:
        """Створює нову нотатку лише в Inbox/ і лише після згоди людини."""
        title = title.strip()
        if not NOTE_TITLE.fullmatch(title):
            return f"ERROR: invalid note title {title!r}"
        inbox = self.vault / INBOX
        file = inbox / f"{title}.md"
        if inbox.is_symlink() or file.exists():
            return f"ERROR: '{INBOX}/{title}.md' cannot be created or already exists."
        content = (
            f'---\ntags: [inbox]\nsource: "AI-агент, не перевірено"\n'
            f"updated: {date.today()}\n---\n# {title}\n\n{text.strip()}\n"
        )
        if not self.confirm(f"{INBOX}/{title}.md", content):
            return "DENIED: the user did not approve this note. Do not retry."
        inbox.mkdir(exist_ok=True)
        with file.open("x", encoding="utf-8") as out:
            out.write(content)
        return f"CREATED: {INBOX}/{title}.md (not indexed until a human moves it)"


def build_tools() -> KnowledgeTools:
    """Збирає робочі інструменти з параметрів .env."""
    cfg = load_config()
    return KnowledgeTools(open_store(cfg), cfg.vault_path, cfg.top_k, cfg.max_distance)
