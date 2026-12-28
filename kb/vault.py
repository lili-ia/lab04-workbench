"""Читання сховища Obsidian: властивості (YAML), теги, вікі-посилання."""

import hashlib
import re
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import frontmatter

INBOX = "Inbox"  # чернетки агента: до індексу потрапляють після перенесення людиною

# [[Нотатка]], [[Нотатка|підпис]], [[Нотатка#Розділ|підпис]]
WIKILINK = re.compile(r"\[\[([^\]|#]+)(?:#([^\]|]*))?(?:\|([^\]]+))?\]\]")
# #тег у тексті; "# Назва" не збігається, бо після # стоїть пробіл
INLINE_TAG = re.compile(r"(?<![\w&#/])#([^\s#\[\]()`,.;:!?\"']+)")


@dataclass
class Note:
    path: str  # шлях відносно сховища, з прямими скісними
    title: str
    body: str  # текст без YAML-заголовка
    tags: list[str] = field(default_factory=list)
    aliases: list[str] = field(default_factory=list)
    links: list[str] = field(default_factory=list)
    properties: dict[str, str] = field(default_factory=dict)
    content_hash: str = ""


def _as_list(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        value = value.split(",")
    return [str(v).strip().lstrip("#") for v in value if str(v).strip()]


def _nfc(text: str) -> str:
    """macOS може повертати «й» та «ї» в іменах файлів двома символами."""
    return unicodedata.normalize("NFC", text)


def is_service(relative: Path) -> bool:
    """Каталоги .obsidian, .trash, _templates тощо не є нотатками."""
    return any(part.startswith((".", "_")) for part in relative.parts)


def strip_wikilinks(text: str) -> str:
    """[[A|b]] -> b, [[A#Розділ]] -> A, [[A]] -> A: для ембедингів і показу."""
    return WIKILINK.sub(lambda m: (m.group(3) or m.group(1)).strip(), text)


def parse_note(vault: Path, file: Path) -> Note:
    raw = file.read_text(encoding="utf-8")
    post = frontmatter.loads(raw)
    tags = _as_list(post.get("tags")) + INLINE_TAG.findall(post.content)
    return Note(
        path=_nfc(file.relative_to(vault).as_posix()),
        title=_nfc(file.stem),
        body=post.content,
        tags=list(dict.fromkeys(tags)),
        aliases=_as_list(post.get("aliases")),
        links=sorted({m.group(1).strip() for m in WIKILINK.finditer(post.content)}),
        properties={k: str(v) for k, v in post.metadata.items()},
        content_hash=hashlib.sha256(raw.encode("utf-8")).hexdigest(),
    )


def iter_notes(vault: Path) -> Iterator[Note]:
    """Усі нотатки, крім службових каталогів і неперевірених чернеток з Inbox."""
    for file in sorted(vault.rglob("*.md")):
        relative = file.relative_to(vault)
        if not is_service(relative) and relative.parts[0] != INBOX:
            yield parse_note(vault, file)


def resolve_note_path(vault: Path, name: str) -> Path:
    """Безпечно перетворює шлях або назву нотатки на файл усередині сховища.

    Приймає "Папка/Нотатка.md", "Папка/Нотатка" або "Нотатка". Піднімає ValueError
    для шляху поза сховищем і FileNotFoundError, якщо нотатки немає.
    """
    vault = vault.resolve()
    candidate = name.strip().strip("[]").split("#")[0].split("|")[0].strip()
    if not candidate.endswith(".md"):
        candidate += ".md"
    target = (vault / candidate).resolve()
    if not target.is_relative_to(vault):
        raise ValueError(f"path outside the vault: {name!r}")
    if target.is_file() and not is_service(target.relative_to(vault)):
        return target
    stem = _nfc(Path(candidate).stem).lower()  # пошук за назвою нотатки
    for file in vault.rglob("*.md"):
        real = file.resolve()  # символічне посилання може вести назовні
        if (
            _nfc(file.stem).lower() == stem
            and real.is_relative_to(vault)
            and not is_service(real.relative_to(vault))
        ):
            return real
    raise FileNotFoundError(name)
