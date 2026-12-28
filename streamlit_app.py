"""Робоче місце розробника бекенду: база знань і команда проєктування контрактів.

uv run streamlit run streamlit_app.py
"""

import pandas as pd
import streamlit as st

from workbench.service import WorkbenchService, build_service

MAX_TEAM_RUNS = 10  # захист квоти: запусків команди за сесію
NODE_LABELS = {
    "intake": "Перевірка запиту",
    "retrieve_context": "Пошук правил у базі знань",
    "designer": "Проєктувальник складає контракт",
    "contract_check": "Формальна перевірка",
    "consumer_reviewer": "Рецензія споживачів",
    "reliability_reviewer": "Рецензія надійності",
    "architect": "Рішення архітектора",
    "gate": "Вибір маршруту",
    "publish": "Формування звіту",
    "reject": "Запит відхилено",
}
ROUTE_LABELS = {
    "ok": "далі",
    "fix": "виправити помилки",
    "revise": "на доопрацювання",
    "publish": "опублікувати",
    "reject": "відхилити",
}
TOOL_LABELS = {
    "search_knowledge": "Пошук у базі знань",
    "read_note": "Читання нотатки",
}

st.set_page_config(page_title="Контракти подій", page_icon="📨", layout="wide")


@st.cache_resource
def cached_service() -> WorkbenchService:
    return build_service()


def get_service() -> WorkbenchService:
    if "service" in st.session_state:  # тести й демо підставляють свій сервіс
        return st.session_state.service
    try:
        return cached_service()
    except Exception as exc:  # немає ключа, індексу чи сховища
        st.error(f"Не вдалося запустити сервіс: {exc}")
        st.info(
            "Перевірте .env (GEMINI_API_KEY, OBSIDIAN_VAULT, CHROMA_PATH) "
            "і побудуйте індекс: uv run python -m kb.indexer"
        )
        st.stop()


def average(value: float | None, digits: int = 1) -> str:
    return "—" if value is None else f"{value:.{digits}f}"


service = get_service()
state = st.session_state
state.setdefault("messages", [])
state.setdefault("team_runs", 0)
state.setdefault("saved", {})  # {run_id: назва нотатки}

tab_ask, tab_team, tab_history = st.tabs(
    ["Питання до бази знань", "Команда агентів", "Історія і метрики"]
)

with tab_ask:
    st.caption("Кожне питання незалежне: попередніх відповідей асистент не бачить.")
    for message in state.messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])
    if question := st.chat_input("Наприклад: коли обирати quorum queue?"):
        with st.chat_message("user"):
            st.markdown(question)
        with st.status("Асистент шукає в базі знань…") as status:

            def show_tools(event: dict) -> None:
                for tool in event["tool_calls"]:
                    status.write(TOOL_LABELS.get(tool, tool))

            try:
                answer = service.ask(question, on_event=show_tools)
            except Exception as exc:
                status.update(label="Помилка", state="error")
                st.error(f"Запит не виконано, спробуйте ще раз: {exc}")
                st.stop()
        content = answer.text
        if answer.sources:
            content += "\n\n**Фрагменти, знайдені асистентом:**\n" + "\n".join(
                f"- [{s['label']}]({s['url']})" for s in answer.sources
            )
        if answer.invalid_citations:
            content += "\n\n:warning: Непідтверджені посилання: " + ", ".join(
                answer.invalid_citations
            )
        state.messages += [
            {"role": "user", "content": question},
            {"role": "assistant", "content": content},
        ]
        st.rerun()

with tab_team:
    with st.form("team_form"):
        request = st.text_area(
            "Опис події",
            height=120,
            placeholder="Що сталося, хто публікує подію, хто її читає і навіщо, "
            "навантаження, чи важливий порядок",
        )
        submitted = st.form_submit_button(
            "Спроєктувати контракт", disabled=state.team_runs >= MAX_TEAM_RUNS
        )
    if submitted and not request.strip():
        st.warning("Опишіть подію.")
    elif submitted:
        state.team_runs += 1
        state.pop("last_run", None)  # після збою не показувати попередній контракт
        with st.status("Команда працює…", expanded=True) as status:

            def show_node(event: dict) -> None:
                if label := NODE_LABELS.get(event["node"]):
                    route = ROUTE_LABELS.get(event["route"], "")
                    status.write(label + (f" → {route}" if route else ""))

            try:
                state.last_run = service.run_team(request.strip(), on_event=show_node)
                status.update(label="Готово", state="complete", expanded=False)
            except Exception as exc:
                status.update(label="Помилка", state="error")
                st.error(f"Команда не завершила роботу, спробуйте ще раз: {exc}")

    run = state.get("last_run")
    if run and not run.contract:
        st.warning(run.report)
    elif run:
        cols = st.columns(4)
        cols[0].metric("Чернеток", run.result.state["drafts"])
        cols[1].metric("Викликів LLM", sum(run.result.llm_calls.values()))
        cols[2].metric("Токенів", run.result.tokens)
        cols[3].metric("Час, с", run.result.seconds)
        if run.result.state.get("stop_reason") != "approved":
            st.warning("Архітектор не погодив контракт: перевірте зауваження у звіті.")
        if run.result.state.get("format_issues"):
            st.warning("У контракті лишилися формальні помилки, їх перелічено у звіті.")
        with st.expander("Звіт команди", expanded=True):
            st.markdown(run.linked_report)
        with st.expander("Специфікація asyncapi.yaml"):
            st.code(run.asyncapi, language="yaml")
        left, right = st.columns(2)
        left.download_button(
            "Завантажити asyncapi.yaml",
            run.asyncapi,
            file_name=f"{run.file_stem}.asyncapi.yaml",
            on_click="ignore",
        )
        right.download_button(
            "Завантажити звіт .md",
            run.report,
            file_name=f"{run.file_stem}.md",
            on_click="ignore",
        )

        st.subheader("Перевірка людиною")
        saved = state.saved.get(run.run_id)
        reviewer = st.text_input("Ваше ім'я")
        confirmed = st.checkbox(
            "Я перевірив(-ла) поля, тип черги й ризики", key=f"confirm_{run.run_id}"
        )
        if st.button(
            "Зберегти в Obsidian (Inbox)",
            disabled=bool(saved) or not (confirmed and reviewer.strip()),
        ):
            state.saved[run.run_id] = service.save_contract(run, reviewer).name
            st.rerun()
        if saved:
            st.success(
                f"Збережено: Inbox/{saved}. Щоб команда враховувала контракт, "
                "перенесіть нотатку з Inbox у папку сховища і переіндексуйте базу."
            )
        st.caption("Чи придатний результат?")
        rating = st.feedback("thumbs", key=f"rate_{run.run_id}")
        if rating is not None:
            service.rate(run.run_id, positive=bool(rating))

with tab_history:
    for kind, title in (("team", "Команда агентів"), ("ask", "Питання до бази знань")):
        summary = service.summary(kind)
        st.subheader(title)
        cols = st.columns(5)
        cols[0].metric("Запусків", summary["runs"])
        cols[1].metric("Сер. викликів LLM", average(summary["avg_calls"]))
        cols[2].metric("Сер. токенів", average(summary["avg_tokens"], 0))
        cols[3].metric("Сер. час, с", average(summary["avg_seconds"]))
        if kind == "team":
            share = summary["positive_share"]
            cols[4].metric(
                "Позитивних оцінок", "—" if share is None else f"{share:.0%}"
            )
    if rows := service.runs():
        frame = pd.DataFrame(rows)
        st.dataframe(frame, hide_index=True)
        st.download_button(
            "Експорт CSV",
            frame.to_csv(index=False),
            file_name="runs.csv",
            on_click="ignore",
        )
    else:
        st.caption("Запусків ще немає.")

# Бічну панель малюємо останньою, щоб лічильник урахував поточний запуск.
with st.sidebar:
    st.header("Робоче місце розробника бекенду")
    st.caption("Етап ЖЦ ПЗ: проєктування. Артефакт: контракт події AsyncAPI")
    st.metric("Запусків команди в сесії", f"{state.team_runs} / {MAX_TEAM_RUNS}")
    st.caption(f"Сховище Obsidian: {service.vault_name}")
