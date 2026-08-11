"""Engrafo Streamlit frontend.

A single app that renders the Employee or HR experience based on the JWT role
claim. All state (tokens, current user, chat history) lives in st.session_state;
every backend call goes through the api_* helpers, which attach the bearer token
and transparently refresh it once on a 401.
"""

import os

import requests
import streamlit as st

API_BASE_URL = os.environ.get("API_BASE_URL", "http://localhost:8000")
TIMEOUT = 60

st.set_page_config(page_title="Engrafo", page_icon="🌿", layout="wide")


# --------------------------------------------------------------------------- #
# Styling (modern / vibrant, teal, cursive wordmark; adapts to light + dark)   #
# --------------------------------------------------------------------------- #

def inject_styles() -> None:
    st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Dancing+Script:wght@700&display=swap');

        /* Vibrant teal buttons with a bit of lift. */
        .stButton > button {
            border-radius: 10px;
            font-weight: 600;
            border: none;
            transition: transform .05s ease, box-shadow .15s ease;
        }
        .stButton > button:hover { transform: translateY(-1px); }
        .stButton > button[kind="primary"] {
            background: linear-gradient(90deg, #0E9B84 0%, #14b8a6 100%);
            box-shadow: 0 3px 10px rgba(14,155,132,.35);
        }

        /* Gradient header banner. */
        .engrafo-header {
            background: linear-gradient(100deg, #0E7C6B 0%, #14b8a6 55%, #0EA5A0 100%);
            padding: 18px 26px;
            border-radius: 16px;
            margin-bottom: 18px;
            box-shadow: 0 6px 20px rgba(14,124,107,.30);
        }
        .engrafo-logo {
            font-family: 'Dancing Script', 'Brush Script MT', cursive;
            font-size: 2.6rem;
            line-height: 1;
            color: #ffffff;
            margin: 0;
        }
        .engrafo-tagline {
            color: rgba(255,255,255,.92);
            font-size: .95rem;
            margin: 2px 0 0 2px;
        }

        /* Citation chips. */
        .citation-hint { color: #6b7280; font-size: .85rem; margin: .25rem 0; }
        </style>
        """,
        unsafe_allow_html=True,
    )


def header(tagline: str) -> None:
    st.markdown(
        f"""
        <div class="engrafo-header">
            <div class="engrafo-logo">Engrafo</div>
            <div class="engrafo-tagline">{tagline}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


# --------------------------------------------------------------------------- #
# API client                                                                   #
# --------------------------------------------------------------------------- #

def _auth_headers() -> dict:
    token = st.session_state.get("access_token")
    return {"Authorization": f"Bearer {token}"} if token else {}


def _try_refresh() -> bool:
    refresh_token = st.session_state.get("refresh_token")
    if not refresh_token:
        return False
    resp = requests.post(
        f"{API_BASE_URL}/auth/refresh",
        json={"refresh_token": refresh_token},
        timeout=TIMEOUT,
    )
    if resp.status_code == 200:
        st.session_state["access_token"] = resp.json()["access_token"]
        return True
    return False


def api_request(method: str, path: str, *, retry: bool = True, **kwargs) -> requests.Response:
    headers = {**_auth_headers(), **kwargs.pop("headers", {})}
    resp = requests.request(method, f"{API_BASE_URL}{path}", headers=headers, timeout=TIMEOUT, **kwargs)
    if resp.status_code == 401 and retry:
        if _try_refresh():
            return api_request(method, path, retry=False, **kwargs)
        logout()
    return resp


def api_get(path: str, **kwargs) -> requests.Response:
    return api_request("GET", path, **kwargs)


def api_post(path: str, **kwargs) -> requests.Response:
    return api_request("POST", path, **kwargs)


# --------------------------------------------------------------------------- #
# Auth                                                                         #
# --------------------------------------------------------------------------- #

def logout() -> None:
    for key in ("access_token", "refresh_token", "user", "analytics_history"):
        st.session_state.pop(key, None)
    st.rerun()


def login_view() -> None:
    inject_styles()
    header("Your HR knowledge assistant")
    st.subheader("Sign in")
    with st.form("login"):
        email = st.text_input("Email")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Sign in", type="primary")
    if submitted:
        resp = requests.post(
            f"{API_BASE_URL}/auth/login",
            data={"username": email, "password": password},
            timeout=TIMEOUT,
        )
        if resp.status_code != 200:
            st.error("Incorrect email or password.")
            return
        tokens = resp.json()
        st.session_state["access_token"] = tokens["access_token"]
        st.session_state["refresh_token"] = tokens["refresh_token"]
        me = api_get("/auth/me")
        if me.status_code != 200:
            st.error("Could not load your profile.")
            return
        st.session_state["user"] = me.json()
        st.rerun()
    st.caption("Seeded demo accounts: hr@engrafo.com / hr12345 · alex@engrafo.com / emp12345")


# --------------------------------------------------------------------------- #
# Shared: citations + in-app PDF viewer                                        #
# --------------------------------------------------------------------------- #

@st.dialog("Source preview", width="large")
def citation_viewer_dialog(citation: dict) -> None:
    st.caption(f"{citation['document_title']} — page {citation['page_number']}")
    resp = api_get(f"/pdf/highlight/{citation['document_id']}/{citation['chunk_id']}?crop=true")
    if resp.status_code == 200:
        st.image(resp.content, use_container_width=True)
    else:
        st.warning("Couldn't load the highlighted page for this citation.")
    if st.button("Close"):
        st.rerun()


def render_citations(citations: list) -> None:
    if not citations:
        return
    st.markdown('<div class="citation-hint">Sources</div>', unsafe_allow_html=True)
    columns = st.columns(min(len(citations), 3))
    for index, citation in enumerate(citations):
        column = columns[index % len(columns)]
        label = f"📄 {citation['document_title']} · p.{citation['page_number']}"
        if column.button(label, key=f"cite-{citation['chunk_id']}"):
            citation_viewer_dialog(citation)


# --------------------------------------------------------------------------- #
# Employee views                                                               #
# --------------------------------------------------------------------------- #

def employee_notifications_banner() -> None:
    resp = api_get("/notifications/unread")
    if resp.status_code != 200:
        return
    for note in resp.json():
        container = st.container()
        left, right = container.columns([6, 1])
        left.success(f"🔔 {note['message']}")
        if right.button("Dismiss", key=f"note-{note['id']}"):
            api_post(f"/notifications/{note['id']}/read")
            st.rerun()


def employee_ask_page() -> None:
    header("Ask HR anything — answered from the official documents")
    employee_notifications_banner()

    st.session_state.setdefault("chat_history", [])
    for turn in st.session_state["chat_history"]:
        with st.chat_message(turn["role"]):
            st.write(turn["content"])
            if turn.get("citations"):
                render_citations(turn["citations"])
            if turn.get("escalated"):
                st.info("This has been forwarded to HR. You'll be notified when they reply.")

    question = st.chat_input("e.g. How many paid leave days do I get per year?")
    if not question:
        return

    st.session_state["chat_history"].append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.write(question)

    with st.chat_message("assistant"):
        with st.spinner("Searching the HR documents…"):
            resp = api_post("/chat/ask", json={"question": question})
        if resp.status_code != 200:
            st.error("Something went wrong answering your question.")
            return
        data = resp.json()
        st.write(data["answer_text"])
        render_citations(data["citations"])
        if data["escalation_id"]:
            st.info("This has been forwarded to HR. You'll be notified when they reply.")

    st.session_state["chat_history"].append(
        {
            "role": "assistant",
            "content": data["answer_text"],
            "citations": data["citations"],
            "escalated": bool(data["escalation_id"]),
        }
    )


# --------------------------------------------------------------------------- #
# HR views                                                                     #
# --------------------------------------------------------------------------- #

def hr_escalation_queue_page() -> None:
    header("Escalation queue — questions the documents couldn't answer")
    show_resolved = st.toggle("Show resolved", value=False)
    status_filter = "resolved" if show_resolved else "open"
    resp = api_get(f"/escalations?status_filter={status_filter}")
    if resp.status_code != 200:
        st.error("Couldn't load escalations.")
        return
    escalations = resp.json()
    if not escalations:
        st.success("Nothing here — no {} escalations.".format(status_filter))
        return

    for escalation in escalations:
        with st.container(border=True):
            st.markdown(f"**{escalation['representative_question']}**")
            st.caption(f"👥 {escalation['linked_query_count']} employee(s) asked this")
            if escalation["status"] == "resolved":
                st.write(escalation["hr_response_text"])
                st.caption("Resolved")
                continue
            with st.form(f"resolve-{escalation['id']}"):
                answer = st.text_area("Your response", key=f"ans-{escalation['id']}")
                submitted = st.form_submit_button("Resolve & notify employees", type="primary")
            if submitted:
                if not answer.strip():
                    st.warning("Please write a response first.")
                else:
                    r = api_post(
                        f"/escalations/{escalation['id']}/resolve",
                        json={"hr_response_text": answer},
                    )
                    if r.status_code == 200:
                        st.success("Resolved. Employees have been notified by app and email.")
                        st.rerun()
                    else:
                        st.error("Could not resolve this escalation.")


def hr_documents_page() -> None:
    header("Knowledge base — upload and manage HR documents")
    with st.form("upload", clear_on_submit=True):
        uploaded = st.file_uploader("Upload a PDF", type=["pdf"])
        title = st.text_input("Title (optional)")
        submitted = st.form_submit_button("Upload & index", type="primary")
    if submitted and uploaded is not None:
        with st.spinner("Indexing document…"):
            resp = api_post(
                "/documents/upload",
                files={"file": (uploaded.name, uploaded.getvalue(), "application/pdf")},
                data={"title": title} if title else None,
            )
        if resp.status_code in (200, 201):
            st.success(f"Indexed “{resp.json()['title']}”.")
        else:
            st.error("Upload failed.")

    resp = api_get("/documents")
    if resp.status_code == 200 and resp.json():
        st.subheader("Active documents")
        st.dataframe(
            [
                {
                    "Title": d["title"],
                    "File": d["filename"],
                    "Version": d["version"],
                    "Pages": d["page_count"],
                    "Chunks": d["chunk_count"],
                }
                for d in resp.json()
            ],
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.caption("No documents uploaded yet.")


def hr_analytics_page() -> None:
    header("Analytics — what employees are asking about")

    resp = api_get("/analytics/summary")
    if resp.status_code == 200:
        summary = resp.json()
        col1, col2, col3 = st.columns(3)
        rate = summary["escalation_rate"]
        col1.metric("Escalation rate (30d)", f"{rate['rate_pct']}%", f"{rate['escalated']}/{rate['total_queries']} queries")
        resolution = summary["resolution_time"]
        median = resolution["median_hours"]
        col2.metric("Median resolution", f"{median}h" if median is not None else "—")
        col3.metric("Resolved (30d)", resolution["resolved_count"])

        if summary["top_topics"]:
            st.caption("Top topics (30 days)")
            st.bar_chart(
                {row["topic"]: row["count"] for row in summary["top_topics"]},
                horizontal=True,
            )

    st.divider()
    st.subheader("Ask the analytics assistant")
    st.session_state.setdefault("analytics_history", [])
    for turn in st.session_state["analytics_history"]:
        with st.chat_message(turn["role"]):
            st.write(turn["content"])

    question = st.chat_input("e.g. What are employees most concerned about?")
    if not question:
        return
    st.session_state["analytics_history"].append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.write(question)
    with st.chat_message("assistant"):
        with st.spinner("Crunching the numbers…"):
            resp = api_post("/analytics/ask", json={"question": question})
        if resp.status_code != 200:
            st.error("The analytics assistant couldn't answer that.")
            return
        answer = resp.json()["answer"]
        st.write(answer)
    st.session_state["analytics_history"].append({"role": "assistant", "content": answer})


# --------------------------------------------------------------------------- #
# Router                                                                       #
# --------------------------------------------------------------------------- #

EMPLOYEE_PAGES = {"Ask a question": employee_ask_page}
HR_PAGES = {
    "Escalations": hr_escalation_queue_page,
    "Documents": hr_documents_page,
    "Analytics": hr_analytics_page,
}


def main() -> None:
    if "access_token" not in st.session_state or "user" not in st.session_state:
        login_view()
        return

    inject_styles()
    user = st.session_state["user"]
    pages = HR_PAGES if user["role"] == "hr" else EMPLOYEE_PAGES

    with st.sidebar:
        st.markdown(f"**{user.get('full_name') or user['email']}**")
        st.caption(f"Role: {user['role']}")
        choice = st.radio("Go to", list(pages))
        st.button("Log out", on_click=logout)

    pages[choice]()


if __name__ == "__main__":
    main()
