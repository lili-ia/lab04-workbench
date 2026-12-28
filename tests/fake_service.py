"""Сервіс без API: підмінні моделі, лексичні ембединги, копія тестового сховища."""

import shutil
from pathlib import Path

import chromadb

from app.agent import build_workflow
from app.kb_assistant import build_kb_assistant
from kb.embedder import HashEmbedder
from kb.indexer import index_vault
from kb.store import KnowledgeStore
from kb.tools import KnowledgeTools
from tests.fixtures import script
from tests.scripted import ScriptedLlm, SearchingLlm
from workbench.service import WorkbenchService
from workbench.storage import HistoryStore


def build_fake_service(directory: Path, answer: str = "", **replies):
    """answer: відповідь асистента; replies: відповіді агентів, як у script()."""
    vault = directory / "kb-vault"
    shutil.copytree(Path(__file__).parent / "vault", vault)
    client = chromadb.PersistentClient(path=str(directory / "chroma"))
    store = KnowledgeStore(HashEmbedder(), "test_kb", client)
    index_vault(vault, store)
    tools = KnowledgeTools(store, vault, top_k=3, max_distance=0.9)
    team = ScriptedLlm(model="scripted", script=script(**replies))
    assistant = SearchingLlm(model="scripted", answer=answer)
    return WorkbenchService(
        build_workflow(team, tools.search_knowledge),
        build_kb_assistant(assistant, tools),
        HistoryStore(directory / "history.db"),
        vault,
        "kb-vault",
    )
