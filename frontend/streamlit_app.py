"""HR Vichar Streamlit frontend.

A single app that renders the Employee or HR experience based on the JWT role
claim. Navigation, the user identity, a light/dark toggle, and logout all live in
a signage header. All state lives in st.session_state; every backend call goes
through the api_* helpers, which attach the bearer token and transparently
refresh it once on a 401.

================================ DIRECTION CONTRACT ============================
THESIS: HR Vichar is a wayfinding system. Every answer is a clear sign that
  routes the reader to its cited source; legibility and hierarchy lead, and the
  one signal color marks exactly what to act on and where the source is.
  Refuses busy texture and low-contrast decoration for maximum readability.
OWN-WORLD: Warm off-white ground, white panels, strong near-black ink (21:1
  body contrast), ONE signal color (deep signal-orange #C2410C) used only in
  solid fields: directional markers, SOURCE tags, primary actions, active nav.
  Public Sans for reading and UI, Spline Sans Mono for source codes. Flat
  rectangular panels, thick rules, generous air. Dark mode keeps the contrast.
STORY: The visitor reads a clear sign, asks a question, and receives a numbered
  ENTRY whose answer points to its exact source document and page; unanswerable
  questions are marked ESCALATED and routed to a human.
FIRST VIEWPORT: A signage header (orange marker + HR VICHAR) over a calm ground;
  the question line at the foot; answers as clean signs with a SOURCE tag.
FORM: Wayfinding / Signage system; grounded direction; seed key a9cad855
  (concept-seed --scope direction --mode operate).
FINISH: unreviewed and undocumented is unfinished; this build ends with the
  finish review, the verdict, and DESIGN.md.
===============================================================================
"""

import os
from datetime import date

import requests
import streamlit as st

API_BASE_URL = os.environ.get("API_BASE_URL", "http://localhost:8000")
COOKIE_PASSWORD = os.environ.get("COOKIE_PASSWORD", "hr-vichar-cookie-secret")
COOKIE_KEY = "refresh_token"
TIMEOUT = 60

# Set by main() each run so login/logout/restore can reach the cookie store.
# (streamlit_cookies_manager is imported lazily inside main() because importing
# it issues a Streamlit command, which must not precede st.set_page_config.)
_cookies = None

st.set_page_config(
    page_title="HR Vichar", page_icon="▸",
    layout="wide", initial_sidebar_state="expanded",
)


# --------------------------------------------------------------------------- #
# Wayfinding / Signage — palette + type                                        #
#   Warm white ground · near-black ink · one signal-orange · Public Sans.      #
# --------------------------------------------------------------------------- #

SIGNAL_L = "#C2410C"   # deep signal-orange (AA-safe with white text)
SIGNAL_D = "#EA6A2A"   # brighter signal-orange for dark mode


def _tokens(dark: bool) -> dict:
    if dark:
        return {
            "ink": "#F3F2EE", "muted": "#A2A3A7",
            "page": "#111316", "panel": "#1A1C20", "raise": "#22242A",
            "hair": "#2E3037", "line": "#F3F2EE",
            "signal": SIGNAL_D, "on_signal": "#141414",
            "shadow": "0 1px 0 #000000",
            # Liquid glass: translucent, blurred surfaces with a top rim light.
            "glass": "rgba(34,36,42,0.55)", "glass2": "rgba(48,50,58,0.72)",
            "glass_brd": "rgba(255,255,255,0.14)", "glass_hi": "rgba(255,255,255,0.20)",
            "glass_sh": "0 10px 34px rgba(0,0,0,0.55)",
            "signal_glass": "rgba(234,106,42,0.92)",
        }
    return {
        "ink": "#17181A", "muted": "#5A5B5E",
        "page": "#F5F4F1", "panel": "#FFFFFF", "raise": "#FFFFFF",
        "hair": "#DCDAD3", "line": "#17181A",
        "signal": SIGNAL_L, "on_signal": "#FFFFFF",
        "shadow": "0 1px 3px rgba(23,24,26,0.08)",
        # Liquid glass: kept light/high-luminance so ink text stays high-contrast.
        "glass": "rgba(255,255,255,0.55)", "glass2": "rgba(255,255,255,0.74)",
        "glass_brd": "rgba(255,255,255,0.70)", "glass_hi": "rgba(255,255,255,0.90)",
        "glass_sh": "0 10px 34px rgba(23,24,26,0.14)",
        "signal_glass": "rgba(194,65,12,0.92)",
    }


def theme() -> dict:
    t = _tokens(bool(st.session_state.get("dark")))
    return {"text": t["ink"], "muted": t["muted"], "border": t["hair"], "signal": t["signal"]}


def themed_bar_chart(data: dict) -> None:
    """Signage bar chart: solid signal-orange bars on the panel, square corners,
    ink axes — themed in both light and dark.

    st.bar_chart renders through Vega-Lite on Streamlit's own (always-light)
    native theme, so it ignores our CSS-only dark mode. Building the Altair
    chart ourselves lets us set a transparent ground and signage-toned axes.
    """
    import altair as alt
    import pandas as pd

    c = theme()
    df = pd.DataFrame({"topic": list(data), "count": list(data.values())})

    chart = (
        alt.Chart(df)
        .mark_bar(color=c["signal"], cornerRadiusEnd=0)
        .encode(
            x=alt.X(
                "count:Q",
                title=None,
                axis=alt.Axis(labelColor=c["muted"], gridColor=c["border"],
                              domainColor=c["border"], tickColor=c["border"]),
            ),
            y=alt.Y(
                "topic:N",
                sort="-x",
                title=None,
                axis=alt.Axis(labelColor=c["text"], domainColor=c["border"],
                              tickColor=c["border"]),
            ),
            tooltip=[alt.Tooltip("topic:N", title="Topic"),
                     alt.Tooltip("count:Q", title="Count")],
        )
        .properties(height=max(140, 38 * len(df)), background="transparent")
        .configure_view(strokeWidth=0)
    )
    st.altair_chart(chart, use_container_width=True, theme=None)


def inject_contract() -> None:
    """Emit the direction contract into the DOM so the built page is auditable
    (grep the served HTML for the seed key)."""
    st.markdown(
        "<!-- IMPECCABLE DIRECTION: Wayfinding / Signage · seed a9cad855 · "
        "mode operate · FINISH: unreviewed and undocumented is unfinished; "
        "ends with review, verdict, and DESIGN.md. -->",
        unsafe_allow_html=True,
    )


def inject_styles() -> None:
    """Wayfinding / Signage: warm off-white ground, white panels, near-black ink
    at high contrast, one deep signal-orange in solid fields, Public Sans reading
    + Spline Sans Mono source codes. Flat, legible, generous. Dark = invert."""
    dark = bool(st.session_state.get("dark"))
    t = _tokens(dark)
    st.markdown(
        f"""
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Public+Sans:ital,wght@0,400;0,500;0,600;0,700;0,800;1,400&family=Spline+Sans+Mono:wght@400;500;600&display=swap');

        /* Global type scale: 70% of default — every rem-based size shrinks 30%. */
        html {{ font-size: 70% !important; }}

        /* ---- Type: Public Sans (reading + UI), Spline Sans Mono (codes) ---- */
        html, body, .stApp, [class*="css"], [class*="st-"],
        button, input, textarea, select, [data-testid] {{
            font-family: 'Public Sans', system-ui, sans-serif !important;
        }}
        h1, h2, h3, h4, [data-testid="stHeading"],
        .stMarkdown h1, .stMarkdown h2, .stMarkdown h3, .stMarkdown h4 {{
            font-family: 'Public Sans', system-ui, sans-serif !important;
            font-weight: 800 !important; letter-spacing: -0.01em; color: {t['ink']};
            text-transform: uppercase; line-height: 1.2;
        }}
        [data-testid="stIconMaterial"], .material-icons, .material-icons-outlined,
        .material-symbols-outlined, [class*="material-icons"], span[translate="no"] {{
            font-family: 'Material Symbols Outlined', 'Material Icons' !important;
        }}

        header[data-testid="stHeader"], #MainMenu, footer {{ display: none !important; }}

        /* ---- Ground: calm, with a faint glow for glass to refract ---------- */
        .stApp {{
            background:
              radial-gradient(58vw 48vh at 88% -8%, rgba(194,65,12,0.13), transparent 60%),
              radial-gradient(52vw 44vh at -6% 108%, rgba(23,24,26,0.06), transparent 60%),
              {t['page']};
            background-attachment: fixed;
            color: {t['ink']}; overflow-x: hidden; min-height: 100vh;
        }}
        .block-container {{ padding-top: 0.5rem !important; counter-reset: hrventry; max-width: 1120px; }}
        .stApp, .stMarkdown, p, span, label, li, h5, h6 {{ color: {t['ink']}; }}
        p, li {{ font-size: 1.05rem; line-height: 1.62; }}
        .stCaption, [data-testid="stCaptionContainer"], small {{
            color: {t['muted']} !important;
            font-family: 'Spline Sans Mono', monospace !important;
            font-size: .76rem !important; letter-spacing: .02em; text-transform: uppercase;
        }}
        a, a:visited {{ color: {t['signal']}; text-underline-offset: 3px; font-weight: 600; }}

        /* Headings wear a signal wayfinding marker. */
        h2::before, h3::before {{
            content: ""; display: inline-block; width: .62em; height: .62em;
            background: {t['signal']}; margin-right: .5em; vertical-align: baseline;
        }}
        h2, h3 {{ font-size: 1.12rem !important; margin: 1.5rem 0 .9rem !important; }}
        .block-container h3:first-of-type {{ margin-top: .4rem !important; }}
        h4 {{ font-size: .78rem !important; letter-spacing: .06em !important;
              color: {t['muted']} !important; margin-bottom: .5rem !important; }}

        /* ---- One authored moment: an answer slides in behind its marker. --- */
        @keyframes hrvIn {{
            from {{ opacity: 0; transform: translateX(-8px); }}
            to   {{ opacity: 1; transform: translateX(0); }}
        }}
        @media (prefers-reduced-motion: reduce) {{
            *, *::before, *::after {{ animation-duration: .001ms !important; transition-duration: .001ms !important; }}
        }}

        /* ---- Panels: containers + forms ------------------------------------ */
        [data-testid="stVerticalBlockBorderWrapper"].st-emotion-cache-4uzi61,
        [data-testid="stForm"] {{
            background: {t['glass']} !important;
            -webkit-backdrop-filter: blur(18px) saturate(180%); backdrop-filter: blur(18px) saturate(180%);
            border: 1px solid {t['glass_brd']} !important;
            border-top: 3px solid {t['line']} !important; border-radius: 16px !important;
            box-shadow: inset 0 1px 0 {t['glass_hi']}, {t['glass_sh']}; padding: 20px 22px !important;
        }}
        [data-testid="stVerticalBlockBorderWrapper"] [data-testid="stForm"] {{
            background: transparent !important; border: none !important;
            box-shadow: none !important; padding: 0 !important;
        }}

        /* ---- Register entries: signs that route to a source ---------------- */
        [data-testid="stChatMessageAvatarUser"],
        [data-testid="stChatMessageAvatarAssistant"] {{ display: none !important; }}
        [data-testid="stChatMessage"] {{
            position: relative; background: {t['glass']} !important;
            -webkit-backdrop-filter: blur(18px) saturate(180%); backdrop-filter: blur(18px) saturate(180%);
            border: 1px solid {t['glass_brd']}; border-radius: 16px;
            box-shadow: inset 0 1px 0 {t['glass_hi']}, {t['glass_sh']};
            padding: 26px 22px 18px; margin-top: 8px;
            animation: hrvIn .28s cubic-bezier(0.16, 1, 0.3, 1) both;
        }}
        [data-testid="stChatMessage"] p, [data-testid="stChatMessage"] li {{
            font-size: 1.08rem; line-height: 1.62;
        }}
        /* Answers = numbered entries with a signal top rule + code tag. */
        [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarAssistant"]) {{
            counter-increment: hrventry; border-top: 3px solid {t['signal']};
        }}
        [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarAssistant"])::before {{
            content: "\\25b8 ENTRY " counter(hrventry, decimal-leading-zero);
            position: absolute; top: 7px; left: 22px;
            font-family: 'Spline Sans Mono', monospace; font-weight: 600;
            font-size: .72rem; letter-spacing: .06em; color: {t['signal']};
        }}
        [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) {{
            border-top: 3px solid {t['line']}; background: {t['glass2']} !important;
        }}
        [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"])::before {{
            content: "ASKED"; position: absolute; top: 7px; left: 22px;
            font-family: 'Spline Sans Mono', monospace; font-weight: 600;
            font-size: .72rem; letter-spacing: .1em; color: {t['muted']};
        }}

        /* ---- Metrics: departures-board figures ----------------------------- */
        [data-testid="stMetric"] {{
            background: {t['glass']};
            -webkit-backdrop-filter: blur(16px) saturate(180%); backdrop-filter: blur(16px) saturate(180%);
            border: 1px solid {t['glass_brd']};
            border-top: 3px solid {t['signal']}; border-radius: 14px; padding: 14px 18px;
            box-shadow: inset 0 1px 0 {t['glass_hi']}, {t['glass_sh']};
        }}
        [data-testid="stMetricValue"], [data-testid="stMetricValue"] * {{
            font-weight: 800 !important; color: {t['ink']} !important; font-size: 2rem !important;
            letter-spacing: -.02em;
        }}
        [data-testid="stMetricLabel"], [data-testid="stMetricLabel"] * {{
            color: {t['muted']} !important; font-family: 'Spline Sans Mono', monospace !important;
            text-transform: uppercase; letter-spacing: .04em; font-size: .74rem;
        }}
        [data-testid="stMetricDelta"] * {{ color: {t['muted']} !important; }}

        /* ---- Notices: clean bordered slips with a signal rule -------------- */
        [data-testid="stAlert"], [data-testid="stNotification"] {{
            background: {t['glass']} !important;
            -webkit-backdrop-filter: blur(16px) saturate(180%); backdrop-filter: blur(16px) saturate(180%);
            border: 1px solid {t['glass_brd']} !important;
            border-left: 4px solid {t['signal']} !important; border-radius: 12px !important;
            box-shadow: inset 0 1px 0 {t['glass_hi']}, {t['glass_sh']};
            color: {t['ink']} !important;
        }}

        /* ---- Signage status tags ------------------------------------------- */
        .hrv-stamp {{
            display: inline-block; font-family: 'Spline Sans Mono', monospace; font-weight: 600;
            text-transform: uppercase; letter-spacing: .06em; font-size: .72rem;
            padding: 3px 9px; border-radius: 2px; line-height: 1.3;
        }}
        .hrv-stamp--red {{ background: {t['signal']}; color: {t['on_signal']}; }}
        .hrv-stamp--brass {{ background: transparent; color: {t['ink']}; border: 1.5px solid {t['line']}; }}
        .hrv-notice {{ margin-top: .4rem; display: flex; align-items: center; gap: 12px; }}

        /* ---- Form controls: clean signage fields --------------------------- */
        .stTextInput input, .stTextArea textarea,
        [data-baseweb="input"], [data-baseweb="textarea"],
        [data-baseweb="input"] input, [data-baseweb="base-input"] {{
            background: {t['glass2']} !important; color: {t['ink']} !important;
            -webkit-backdrop-filter: blur(8px); backdrop-filter: blur(8px);
            border-radius: 10px !important; font-size: 1rem !important;
        }}
        [data-baseweb="input"], [data-baseweb="textarea"] {{
            border: 1.5px solid {t['glass_brd']} !important; border-bottom: 2.5px solid {t['line']} !important;
            border-radius: 10px !important;
        }}
        .stTextInput input:focus, .stTextArea textarea:focus,
        [data-baseweb="input"]:focus-within, [data-baseweb="textarea"]:focus-within {{
            border-color: {t['signal']} !important;
            box-shadow: 0 0 0 3px rgba(194,65,12,.20) !important;
        }}
        /* Streamlit's own "Press Enter to apply" / "Press ⌘+Enter to submit
           form" hint below text inputs and text areas — not part of the
           signage voice, so it's suppressed everywhere. */
        [data-testid="InputInstructions"] {{ display: none !important; }}
        [data-testid="stFileUploaderDropzone"] {{
            background: {t['panel']} !important; border: 2px dashed {t['signal']} !important;
            border-radius: 3px !important;
        }}
        [data-testid="stDataFrame"], [data-testid="stDataFrameResizable"] {{
            border: 1px solid {t['glass_brd']}; border-top: 3px solid {t['line']};
            border-radius: 12px; overflow: hidden; box-shadow: {t['glass_sh']};
        }}

        /* ---- The question line (chat input) -------------------------------- */
        [data-testid="stBottom"], [data-testid="stBottom"] > div,
        [data-testid="stBottomBlockContainer"] {{ background: transparent !important; }}
        [data-testid="stChatInput"] {{
            background: {t['glass2']} !important;
            -webkit-backdrop-filter: blur(16px) saturate(180%); backdrop-filter: blur(16px) saturate(180%);
            border: 1.5px solid {t['glass_brd']} !important;
            border-bottom: 3px solid {t['signal']} !important; border-radius: 14px !important;
            box-shadow: inset 0 1px 0 {t['glass_hi']}, {t['glass_sh']};
        }}
        [data-testid="stChatInput"] textarea {{ color: {t['ink']} !important; font-size: 1rem !important; }}

        /* ---- Buttons: solid signage rectangles ----------------------------- */
        .stButton > button, .stFormSubmitButton > button {{
            border-radius: 12px; font-weight: 700; letter-spacing: .01em;
            border: 1px solid {t['glass_brd']}; background: {t['glass']}; color: {t['ink']};
            -webkit-backdrop-filter: blur(12px) saturate(160%); backdrop-filter: blur(12px) saturate(160%);
            box-shadow: inset 0 1px 0 {t['glass_hi']}, 0 4px 14px rgba(23,24,26,0.10);
            transition: background .12s ease, transform .05s ease, box-shadow .15s ease;
        }}
        .stButton > button:hover, .stFormSubmitButton > button:hover {{
            background: {t['glass2']}; transform: translateY(-1px);
            box-shadow: inset 0 1px 0 {t['glass_hi']}, 0 8px 22px rgba(23,24,26,0.16);
        }}
        .stButton > button:focus-visible, .stFormSubmitButton > button:focus-visible {{
            outline: none !important; box-shadow: 0 0 0 3px rgba(194,65,12,.40) !important;
        }}
        .stButton > button[kind="primary"], .stButton > button[kind="primaryFormSubmit"],
        .stFormSubmitButton > button[kind="primaryFormSubmit"],
        .stFormSubmitButton > button[kind="primary"] {{
            background: linear-gradient(180deg, rgba(255,255,255,0.28), rgba(255,255,255,0) 46%), {t['signal_glass']} !important;
            border: 1px solid rgba(255,255,255,0.38) !important; border-radius: 12px !important;
            -webkit-backdrop-filter: blur(10px) saturate(160%); backdrop-filter: blur(10px) saturate(160%);
            box-shadow: inset 0 1px 0 rgba(255,255,255,0.55), 0 6px 18px rgba(194,65,12,0.35) !important;
            text-transform: uppercase; letter-spacing: .04em; font-weight: 800;
        }}
        .stButton > button[kind="primary"] *, .stButton > button[kind="primaryFormSubmit"] *,
        .stFormSubmitButton > button[kind="primaryFormSubmit"] *,
        .stFormSubmitButton > button[kind="primary"] * {{ color: {t['on_signal']} !important; }}
        .stButton > button[kind="primary"]:hover, .stFormSubmitButton > button[kind="primary"]:hover,
        .stFormSubmitButton > button[kind="primaryFormSubmit"]:hover {{ filter: brightness(0.92); }}

        /* ---- Signage header (row containing the wordmark) ------------------ */
        div[data-testid="stHorizontalBlock"]:has(.hr-vichar-logo) {{
            position: sticky; top: 0; z-index: 1000;
            width: 100vw; margin-left: calc(50% - 50vw);
            padding: 12px calc(50vw - 50% + 26px);
            background: {t['glass2']};
            -webkit-backdrop-filter: blur(20px) saturate(180%); backdrop-filter: blur(20px) saturate(180%);
            border-bottom: 3px solid {t['line']};
            box-shadow: 0 4px 20px rgba(23,24,26,0.10); align-items: center; margin-bottom: 22px;
            /* A role with many nav tabs (HR/admin) can outgrow the row's width;
               scroll it horizontally instead of wrapping to a second line or
               shrinking labels into overflow. */
            overflow-x: auto; overflow-y: hidden; scrollbar-width: thin;
            flex-wrap: nowrap !important;
        }}
        div[data-testid="stHorizontalBlock"]:has(.hr-vichar-logo) > [data-testid="stColumn"] {{
            min-height: 40px; display: flex; flex-direction: column; justify-content: center;
            margin-bottom: 0 !important;
            /* Never compress a label below its own content width — let the
               row's horizontal scroll (above) absorb an over-full nav instead. */
            flex-shrink: 0 !important; min-width: fit-content;
        }}
        div[data-testid="stHorizontalBlock"]:has(.hr-vichar-logo) [data-testid="stElementContainer"],
        div[data-testid="stHorizontalBlock"]:has(.hr-vichar-logo) [data-testid="stMarkdown"],
        div[data-testid="stHorizontalBlock"]:has(.hr-vichar-logo) [data-testid="stMarkdownContainer"] {{
            display: flex; align-items: center; justify-content: flex-start; margin: 0 !important;
        }}
        /* Nav = signage tabs: ink text, signal underline on hover/active. */
        div[data-testid="stHorizontalBlock"]:has(.hr-vichar-logo) .stButton > button {{
            background: transparent !important; border: none !important; box-shadow: none !important;
            color: {t['ink']} !important; border-radius: 0 !important;
            font-weight: 700; text-transform: uppercase; letter-spacing: .03em;
            font-size: .72rem; white-space: nowrap; padding: 8px 4px; min-width: 0;
            overflow: hidden; text-overflow: ellipsis; display: block;
        }}
        div[data-testid="stHorizontalBlock"]:has(.hr-vichar-logo) .stButton > button p {{
            white-space: nowrap; color: {t['ink']} !important;
            overflow: hidden; text-overflow: ellipsis;
        }}
        div[data-testid="stHorizontalBlock"]:has(.hr-vichar-logo) .stButton > button * {{ color: {t['ink']} !important; }}
        div[data-testid="stHorizontalBlock"]:has(.hr-vichar-logo) .stButton > button:hover {{
            box-shadow: inset 0 -3px 0 {t['signal']} !important;
        }}
        div[data-testid="stHorizontalBlock"]:has(.hr-vichar-logo) .stButton > button:focus-visible {{
            outline: none !important; box-shadow: 0 0 0 3px rgba(194,65,12,.40) !important;
        }}
        div[data-testid="stHorizontalBlock"]:has(.hr-vichar-logo) .stButton > button[kind="primary"] {{
            background: {t['signal']} !important; border-radius: 3px !important;
        }}
        div[data-testid="stHorizontalBlock"]:has(.hr-vichar-logo) .stButton > button[kind="primary"] * {{
            color: {t['on_signal']} !important;
        }}

        /* Wordmark: signal marker + bold caps. */
        .hr-vichar-logo {{
            font-family: 'Public Sans', sans-serif !important; font-weight: 800;
            font-size: 1.3rem; line-height: 1; color: {t['ink']} !important; margin: 0;
            letter-spacing: .02em; display: flex; align-items: center; gap: 10px;
            white-space: nowrap;
        }}
        .hr-vichar-logo .hrv-mark {{ width: 15px; height: 15px; background: {t['signal']}; display: inline-block; }}
        .hr-vichar-user {{ color: {t['ink']} !important; line-height: 1.2; margin: 0; }}
        .hr-vichar-user b {{ font-size: .82rem; font-weight: 700; color: {t['ink']} !important; }}
        .hr-vichar-user .hrv-role {{ font-family: 'Spline Sans Mono', monospace; font-size: .64rem;
            color: {t['muted']}; letter-spacing: .1em; text-transform: uppercase; }}

        /* ---- Login: an entrance sign --------------------------------------- */
        .hrv-cover {{ text-align: left; margin: 10vh 0 26px; }}
        .hrv-cover-mark {{
            font-family: 'Public Sans', sans-serif; font-weight: 800;
            font-size: clamp(2.6rem, 7vw, 4rem); letter-spacing: -.02em; text-transform: uppercase;
            color: {t['ink']}; line-height: 1; display: flex; align-items: center; gap: 16px;
        }}
        .hrv-cover-mark .hrv-mark {{ width: .5em; height: .5em; background: {t['signal']}; display: inline-block; }}
        .hrv-cover-sub {{
            font-family: 'Spline Sans Mono', monospace; font-size: .82rem;
            letter-spacing: .16em; text-transform: uppercase; color: {t['muted']};
            margin-top: 16px; padding-left: 2px;
        }}

        /* ---- Sidebar: a directory index ------------------------------------ */
        [data-testid="stSidebar"] {{
            background: {t['glass']} !important;
            -webkit-backdrop-filter: blur(22px) saturate(180%); backdrop-filter: blur(22px) saturate(180%);
            border-right: 1px solid {t['glass_brd']};
        }}
        [data-testid="stSidebarHeader"] {{ padding: 12px 14px 0 !important; height: auto !important; }}
        [data-testid="stSidebarUserContent"] {{ padding-top: 8px !important; }}
        [data-testid="stSidebar"] h4 {{
            color: {t['muted']} !important; font-family: 'Spline Sans Mono', monospace !important;
            letter-spacing: .1em; font-size: .74rem; border-bottom: 2px solid {t['line']};
            padding-bottom: .4rem; margin-bottom: .6rem;
        }}
        [data-testid="stSidebar"] .stButton > button {{
            width: 100%; text-align: left; justify-content: flex-start;
            border: 1px solid {t['glass_brd']}; background: {t['glass']}; color: {t['ink']};
            -webkit-backdrop-filter: blur(10px); backdrop-filter: blur(10px);
            box-shadow: inset 0 1px 0 {t['glass_hi']};
            font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
            border-radius: 12px;
        }}
        [data-testid="stSidebar"] .stButton > button:hover {{
            box-shadow: inset 4px 0 0 {t['signal']} !important; border-color: {t['line']};
        }}
        [data-testid="stSidebar"] .stButton > button[kind="primary"] {{
            background: {t['signal']} !important; border: 1.5px solid {t['signal']} !important;
        }}
        [data-testid="stSidebar"] .stButton > button[kind="primary"] * {{ color: {t['on_signal']} !important; }}

        hr, [data-testid="stDivider"] {{ border: none !important; border-top: 3px solid {t['line']} !important; }}
        </style>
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


def api_patch(path: str, **kwargs) -> requests.Response:
    return api_request("PATCH", path, **kwargs)


# --------------------------------------------------------------------------- #
# Auth                                                                         #
# --------------------------------------------------------------------------- #

def _persist_login(refresh_token: str) -> None:
    """Store the refresh token in an encrypted cookie so login survives refresh."""
    if _cookies is not None and _cookies.ready():
        _cookies[COOKIE_KEY] = refresh_token
        _cookies.save()


def _clear_persisted_login() -> None:
    # Overwrite with an empty value rather than delete: the component's delete
    # path is unreliable here (the queued delete is lost when the run's cookie
    # manager instance is discarded), whereas the set path is the same one login
    # uses and reliably persists. restore_session() treats "" as logged-out.
    if _cookies is not None and _cookies.ready():
        _cookies[COOKIE_KEY] = ""
        _cookies.save()


def restore_session() -> None:
    """Re-establish the session from the cookie after a browser refresh."""
    # Guard: once the user logs out, block restoration for the rest of this
    # session. The cookie deletion needs a browser round-trip and the cookie
    # manager fires several reruns meanwhile, so a one-shot flag isn't enough —
    # any later rerun would re-authenticate from the still-present cookie. This
    # sticky marker is cleared only on an explicit new login.
    if st.session_state.get("_signed_out"):
        return
    if st.session_state.get("access_token") and st.session_state.get("user"):
        return
    if _cookies is None or not _cookies.ready():
        return
    refresh_token = _cookies.get(COOKIE_KEY)
    if not refresh_token:
        return

    resp = requests.post(
        f"{API_BASE_URL}/auth/refresh", json={"refresh_token": refresh_token}, timeout=TIMEOUT
    )
    if resp.status_code != 200:
        _clear_persisted_login()  # expired / invalid
        return
    st.session_state["refresh_token"] = refresh_token
    st.session_state["access_token"] = resp.json()["access_token"]
    me = api_get("/auth/me")
    if me.status_code == 200:
        st.session_state["user"] = me.json()
    else:
        _clear_persisted_login()


def logout() -> None:
    # Defer the actual clear to the next run (handled at the top of main()).
    # Clearing the cookie here then calling st.rerun() would abort before the
    # cookie-delete component delta is flushed to the browser, so the cookie
    # would survive and a reload would silently log back in.
    st.session_state["_do_logout"] = True
    st.rerun()


def _perform_logout() -> None:
    """Run inside a completing render (not before a rerun) so the cookie-delete
    component actually reaches the browser and the logout persists on reload."""
    for key in ("access_token", "refresh_token", "user", "active_page",
                "active_conv_assistant", "active_conv_analytics"):
        st.session_state.pop(key, None)
    st.session_state["_signed_out"] = True  # sticky; see restore_session guard
    _clear_persisted_login()


def login_view() -> None:
    inject_styles()
    inject_contract()
    # Light/dark toggle, top-right — the same control as the signed-in header, so
    # a visitor can set their preferred theme before signing in.
    _, toggle_col = st.columns([11, 1])
    theme_toggle_button(toggle_col, "login-theme-toggle")
    _, center, _ = st.columns([1, 1.3, 1])
    with center:
        st.markdown(
            '<div class="hrv-cover">'
            '<div class="hrv-cover-mark"><span class="hrv-mark"></span>HR VICHAR</div>'
            '<div class="hrv-cover-sub">Answers from the official documents — with the source</div>'
            '</div>',
            unsafe_allow_html=True,
        )
        with st.form("login"):
            email = st.text_input("Email")
            password = st.text_input("Password", type="password")
            submitted = st.form_submit_button(
                "Sign in", type="primary", use_container_width=True
            )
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
        st.session_state.pop("_signed_out", None)  # clear the sticky logout guard
        st.session_state["access_token"] = tokens["access_token"]
        st.session_state["refresh_token"] = tokens["refresh_token"]
        me = api_get("/auth/me")
        if me.status_code != 200:
            st.error("Could not load your profile.")
            return
        st.session_state["user"] = me.json()
        _persist_login(tokens["refresh_token"])
        st.rerun()

# --------------------------------------------------------------------------- #
# Signage header (wordmark left; nav + user + theme + logout right)            #
# --------------------------------------------------------------------------- #

def theme_toggle_button(container, key: str) -> None:
    """Render the light/dark signage toggle into ``container`` (a column/sidebar).

    Kept in one place so the header and the login page stay in lockstep — both
    flip st.session_state["dark"] and rerun, which re-injects the themed styles.
    """
    dark = st.session_state.get("dark", False)
    if container.button(
        ":material/light_mode:" if dark else ":material/dark_mode:",
        key=key, use_container_width=True, help="Toggle light / dark",
    ):
        st.session_state["dark"] = not dark
        st.rerun()


def top_bar(pages: dict) -> None:
    user = st.session_state["user"]
    nav = list(pages)
    # Column layout: wordmark | user label | [nav...] | theme | logout, one row.
    # Each nav column is sized to its own label length (not a flat share) so a
    # long tab like "Ask a question" doesn't get squeezed into the same box as
    # a short one like "People" and overflow it. gap="small" keeps tabs from
    # reading as one run of text while leaving room for a role with many tabs
    # (HR/admin) to still fit the whole row without spilling or truncating.
    nav_widths = [0.5 + 0.06 * len(name) for name in nav]
    widths = [2.2, 1.5] + nav_widths + [0.5, 0.5]
    cols = st.columns(widths, vertical_alignment="center", gap="small")

    cols[0].markdown(
        '<div class="hr-vichar-logo"><span class="hrv-mark"></span>HR VICHAR</div>',
        unsafe_allow_html=True,
    )
    role_label = ROLE_LABELS.get(user["role"], user["role"].title())
    cols[1].markdown(
        f'<div class="hr-vichar-user"><b>{user.get("full_name") or user["email"]}</b>'
        f'<br><span class="hrv-role">{role_label}</span></div>',
        unsafe_allow_html=True,
    )
    for i, name in enumerate(nav):
        active = st.session_state.get("active_page") == name
        if cols[2 + i].button(name, key=f"nav-{name}", use_container_width=True,
                              type="primary" if active else "secondary"):
            st.session_state["active_page"] = name
            st.rerun()

    theme_toggle_button(cols[-2], "theme-toggle")
    if cols[-1].button(":material/logout:", key="logout-btn",
                       use_container_width=True, help="Log out"):
        logout()


def page_title(text: str) -> None:
    st.markdown(f"### {text}")


def stamp(label: str, kind: str = "red") -> str:
    """Return an inline signage status tag."""
    return f'<span class="hrv-stamp hrv-stamp--{kind}">{label}</span>'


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


def render_citations(citations: list, key_prefix: str = "") -> None:
    if not citations:
        return
    st.caption("▸ Source")
    columns = st.columns(min(len(citations), 3))
    for index, citation in enumerate(citations):
        column = columns[index % len(columns)]
        label = f":material/description: {citation['document_title']} · p.{citation['page_number']}"
        if column.button(label, key=f"cite-{key_prefix}{citation['chunk_id']}-{index}"):
            citation_viewer_dialog(citation)


# --------------------------------------------------------------------------- #
# Conversation history (register threads, backed by the API)                   #
# --------------------------------------------------------------------------- #

def _conv_key(kind: str) -> str:
    return f"active_conv_{kind}"


def conversation_sidebar(kind: str) -> None:
    """Left sidebar: a 'New entry' button + the user's past threads for this kind.

    The active thread id lives in st.session_state[_conv_key(kind)]; None means a
    not-yet-created "New entry" (the first question lazily creates the row).
    """
    key = _conv_key(kind)
    st.session_state.setdefault(key, None)
    active = st.session_state[key]

    resp = api_get(f"/conversations?kind={kind}")
    conversations = resp.json() if resp.status_code == 200 else []

    with st.sidebar:
        st.markdown("#### Entries")
        if st.button(":material/add: New entry", key=f"new-{kind}", use_container_width=True):
            st.session_state[key] = None
            st.rerun()

        for conv in conversations:
            title = conv["title"] or "Untitled entry"
            is_active = conv["id"] == active
            if st.button(
                title,
                key=f"conv-{conv['id']}",
                use_container_width=True,
                type="primary" if is_active else "secondary",
            ):
                st.session_state[key] = conv["id"]
                st.rerun()

        if active is not None:
            if st.button(":material/delete: Delete this entry", key=f"del-{kind}", use_container_width=True):
                api_request("DELETE", f"/conversations/{active}")
                st.session_state[key] = None
                st.rerun()


def render_rating_widget(query_id: str, key_prefix: str = "") -> None:
    rated_key = f"rated-{key_prefix}{query_id}"
    rated = st.session_state.get(rated_key)
    if rated:
        st.caption(f"You rated this {'👍' if rated == 'up' else '👎'}")
        return
    col_up, col_down, _ = st.columns([0.06, 0.06, 0.88])
    if col_up.button(":material/thumb_up:", key=f"up-{key_prefix}{query_id}"):
        api_post(f"/chat/{query_id}/rate", json={"rating": "up"})
        st.session_state[rated_key] = "up"
        st.rerun()
    if col_down.button(":material/thumb_down:", key=f"down-{key_prefix}{query_id}"):
        api_post(f"/chat/{query_id}/rate", json={"rating": "down"})
        st.session_state[rated_key] = "down"
        st.rerun()


def render_backend_history(kind: str, with_citations: bool) -> None:
    """Render the active thread's messages, fetched fresh from the backend."""
    active = st.session_state.get(_conv_key(kind))
    if active is None:
        return
    resp = api_get(f"/conversations/{active}/messages")
    if resp.status_code != 200:
        return
    for message in resp.json():
        with st.chat_message(message["role"]):
            st.write(message["content"])
            extra = message.get("extra") or {}
            if with_citations and extra.get("citations"):
                render_citations(extra["citations"], key_prefix=f"{message['id']}-")
            if with_citations and extra.get("escalated"):
                st.markdown(
                    f'<div class="hrv-notice">{stamp("Escalated")}'
                    "<span>Forwarded to HR — you'll be notified when they reply.</span></div>",
                    unsafe_allow_html=True,
                )
            if with_citations and message["role"] == "assistant" and extra.get("query_id"):
                render_rating_widget(extra["query_id"], key_prefix=f"{message['id']}-")


# --------------------------------------------------------------------------- #
# Employee views                                                               #
# --------------------------------------------------------------------------- #

def notifications_banner() -> None:
    resp = api_get("/notifications/unread")
    if resp.status_code != 200:
        return
    for note in resp.json():
        with st.container(border=True):
            st.markdown(
                f'<div class="hrv-notice">{stamp("Answered", "brass")}'
                "<span><b>HR has answered your question.</b></span></div>",
                unsafe_allow_html=True,
            )
            if note.get("question_text"):
                st.caption(f"You asked: {note['question_text']}")
            if note.get("answer_text"):
                st.write(note["answer_text"])
            else:
                st.write(note["message"])
            # HR-answered notifications carry a query_id: let the employee rate
            # HR's answer (helpful / not) and leave a comment. That feedback is
            # what HR sees on the Feedback page.
            if note.get("query_id") and note.get("answer_text"):
                _hr_answer_feedback_form(note)
            elif st.button("OK", key=f"note-{note['id']}"):
                api_post(f"/notifications/{note['id']}/read")
                st.rerun()


def _hr_answer_feedback_form(note: dict) -> None:
    """Collect the employee's feedback on HR's answer, then dismiss the notice."""
    with st.form(f"note-fb-{note['id']}"):
        st.caption("▸ Was HR's answer helpful?")
        # st.feedback("thumbs") returns 1 for 👍 and 0 for 👎 (None until picked).
        verdict = st.feedback("thumbs", key=f"note-fb-verdict-{note['id']}")
        comment = st.text_area(
            "Add a comment (optional)", key=f"note-fb-comment-{note['id']}"
        )
        col_send, col_skip = st.columns(2)
        sent = col_send.form_submit_button(
            "Send feedback", type="primary", use_container_width=True
        )
        skipped = col_skip.form_submit_button("Dismiss", use_container_width=True)
    if sent:
        if verdict is None:
            st.warning("Pick 👍 or 👎 first, or choose Dismiss.")
            return
        api_post(
            f"/chat/{note['query_id']}/rate",
            json={"rating": "up" if verdict == 1 else "down",
                  "comment": comment.strip() or None},
        )
        api_post(f"/notifications/{note['id']}/read")
        st.rerun()
    elif skipped:
        api_post(f"/notifications/{note['id']}/read")
        st.rerun()


def employee_ask_page() -> None:
    page_title("Ask anything you'd like to know from the official documents. Either me or a HR representative will answer.")

    conversation_sidebar("assistant")
    render_backend_history("assistant", with_citations=True)

    question = st.chat_input("e.g. How many paid leave days do I get per year?")
    if not question:
        return

    with st.chat_message("user"):
        st.write(question)
    with st.chat_message("assistant"):
        with st.spinner("Searching the HR documents…"):
            resp = api_post(
                "/chat/ask",
                json={
                    "question": question,
                    "conversation_id": st.session_state.get("active_conv_assistant"),
                },
            )
    if resp.status_code != 200:
        st.error("Something went wrong answering your question.")
        return
    # The backend persisted both turns; re-render the thread from it (single
    # source of truth — avoids double-appends across Streamlit reruns).
    st.session_state["active_conv_assistant"] = resp.json()["conversation_id"]
    st.rerun()


# --------------------------------------------------------------------------- #
# HR views                                                                     #
# --------------------------------------------------------------------------- #

def hr_escalation_queue_page() -> None:
    page_title("Escalation queue — questions the documents couldn't answer")
    show_resolved = st.toggle("Show resolved", value=False)
    status_filter = "resolved" if show_resolved else "open"
    resp = api_get(f"/escalations?status_filter={status_filter}")
    if resp.status_code != 200:
        st.error("Couldn't load escalations.")
        return
    escalations = resp.json()
    if not escalations:
        st.success(f"Nothing here — no {status_filter} escalations.")
        return

    for escalation in escalations:
        with st.container(border=True):
            st.markdown(f"**{escalation['representative_question']}**")
            st.caption(f":material/group: {escalation['linked_query_count']} employee(s) asked this")
            if escalation["status"] == "resolved":
                st.markdown(stamp("Resolved", "brass"), unsafe_allow_html=True)
                st.write(escalation["hr_response_text"])
                continue
            st.markdown(stamp("Open"), unsafe_allow_html=True)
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
    page_title("Knowledge base — upload and manage HR documents")
    resp = api_get("/documents")
    existing = resp.json() if resp.status_code == 200 else []

    with st.form("upload", clear_on_submit=True):
        uploaded = st.file_uploader("Upload a PDF", type=["pdf"])
        title = st.text_input("Title (optional)")
        effective_date = st.date_input("Effective date", value=date.today())
        replace_options = [None] + [d["id"] for d in existing]
        replaces = st.selectbox(
            "Replaces an existing document (optional)",
            replace_options,
            format_func=lambda i: "— new document —"
            if i is None
            else next(d["title"] for d in existing if d["id"] == i),
        )
        submitted = st.form_submit_button("Upload & index", type="primary")
    if submitted and uploaded is not None:
        with st.spinner("Indexing document…"):
            resp = api_post(
                "/documents/upload",
                files={"file": (uploaded.name, uploaded.getvalue(), "application/pdf")},
                data={
                    "effective_date": effective_date.isoformat(),
                    **({"title": title} if title else {}),
                    **({"replaces_document_id": replaces} if replaces else {}),
                },
            )
        if resp.status_code in (200, 201):
            st.success(f"Indexed “{resp.json()['title']}”.")
            st.rerun()
        else:
            st.error("Upload failed.")

    st.divider()
    st.subheader("Active documents")
    if existing:
        st.dataframe(
            [
                {
                    "Title": d["title"],
                    "File": d["filename"],
                    "Version": d["version"],
                    "Effective": d["effective_date"][:10],
                    "Pages": d["page_count"],
                    "Chunks": d["chunk_count"],
                }
                for d in existing
            ],
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.caption("No documents uploaded yet.")
        return

    st.subheader("Version history & lifecycle")
    picked_title = st.selectbox(
        "Document", [d["title"] for d in existing], index=None, placeholder="Choose a document"
    )
    if not picked_title:
        return
    doc = next(d for d in existing if d["title"] == picked_title)
    resp = api_get(f"/documents/{doc['id']}/versions")
    if resp.status_code != 200:
        st.error("Couldn't load version history.")
        return
    chain = resp.json()
    st.dataframe(
        [
            {
                "Version": v["version"],
                "Effective": v["effective_date"][:10],
                "Active": v["is_active"],
                "Archived": bool(v["archived_at"]),
            }
            for v in chain
        ],
        use_container_width=True,
        hide_index=True,
    )

    if len(chain) >= 2 and st.button("Compare latest two versions", key=f"cmp-{doc['id']}"):
        with st.spinner("Comparing versions…"):
            cmp_resp = api_post(
                "/documents/compare",
                json={"old_document_id": chain[-2]["id"], "new_document_id": chain[-1]["id"]},
            )
        if cmp_resp.status_code == 200:
            data = cmp_resp.json()
            st.info(data["overview"])
            for change in data["changes"]:
                st.write(f"**{change['change_type'].title()}** — {change['summary']}")
        else:
            st.error("Could not compare versions.")

    if doc["is_active"] and doc["superseded_by_id"] is None:
        if st.button("Archive this policy", key=f"archive-{doc['id']}"):
            arc = api_post(f"/documents/{doc['id']}/archive")
            if arc.status_code == 200:
                st.success("Archived.")
                st.rerun()
            else:
                st.error("Could not archive.")


_ROLES = ["employee", "manager", "hr", "admin"]


def hr_people_page() -> None:
    page_title("People — create and manage accounts, and the profile facts behind personalized answers")

    with st.form("create-user", clear_on_submit=True):
        st.subheader("New account")
        col1, col2 = st.columns(2)
        email = col1.text_input("Email")
        password = col2.text_input("Temporary password", type="password")
        role = col1.selectbox("Role", _ROLES)
        full_name = col2.text_input("Full name")
        department = col1.text_input("Department")
        level = col2.text_input("Level")
        employment_type = col1.text_input("Employment type", placeholder="full_time / contract / intern")
        work_location = col2.text_input("Work location")
        join_date = st.date_input("Join date", value=None)
        submitted = st.form_submit_button("Create account", type="primary")
    if submitted:
        if not email or not password:
            st.warning("Email and password are required.")
        else:
            resp = api_post(
                "/auth/users",
                json={
                    "email": email,
                    "password": password,
                    "role": role,
                    "full_name": full_name or None,
                    "department": department or None,
                    "employment_type": employment_type or None,
                    "work_location": work_location or None,
                    "level": level or None,
                    "join_date": join_date.isoformat() if isinstance(join_date, date) else None,
                },
            )
            if resp.status_code == 201:
                st.success(f"Created {email}.")
                st.rerun()
            else:
                st.error(resp.json().get("detail", "Could not create account."))

    st.divider()
    st.subheader("All accounts")
    resp = api_get("/auth/users")
    if resp.status_code != 200:
        st.error("Couldn't load accounts.")
        return
    users = resp.json()
    st.dataframe(
        [
            {
                "Email": u["email"],
                "Name": u["full_name"] or "—",
                "Role": u["role"],
                "Department": u["department"] or "—",
                "Level": u["level"] or "—",
                "Type": u["employment_type"] or "—",
                "Location": u["work_location"] or "—",
                "Active": u["is_active"],
            }
            for u in users
        ],
        use_container_width=True,
        hide_index=True,
    )

    st.subheader("Edit an account")
    picked = st.selectbox("Account", [u["email"] for u in users], index=None, placeholder="Choose an email")
    if not picked:
        return
    user = next(u for u in users if u["email"] == picked)
    with st.form(f"edit-{user['id']}"):
        col1, col2 = st.columns(2)
        role = col1.selectbox("Role", _ROLES, index=_ROLES.index(user["role"]))
        full_name = col2.text_input("Full name", value=user["full_name"] or "")
        department = col1.text_input("Department", value=user["department"] or "")
        level = col2.text_input("Level", value=user["level"] or "")
        employment_type = col1.text_input("Employment type", value=user["employment_type"] or "")
        work_location = col2.text_input("Work location", value=user["work_location"] or "")
        is_active = st.checkbox("Active", value=user["is_active"])
        submitted = st.form_submit_button("Save changes", type="primary")
    if submitted:
        resp = api_patch(
            f"/auth/users/{user['id']}",
            json={
                "role": role,
                "full_name": full_name or None,
                "department": department or None,
                "level": level or None,
                "employment_type": employment_type or None,
                "work_location": work_location or None,
                "is_active": is_active,
            },
        )
        if resp.status_code == 200:
            st.success("Updated.")
            st.rerun()
        else:
            st.error("Could not update account.")


def hr_conflicts_page() -> None:
    page_title("Conflicts — contradictions detected between active policy documents")
    show_resolved = st.toggle("Show resolved", value=False)
    status_filter = "resolved" if show_resolved else "open"
    resp = api_get(f"/conflicts?status_filter={status_filter}")
    if resp.status_code != 200:
        st.error("Couldn't load conflicts.")
        return
    conflicts = resp.json()
    if not conflicts:
        st.success(f"Nothing here — no {status_filter} conflicts.")
        return

    c = theme()
    for conflict in conflicts:
        with st.container(border=True):
            st.markdown(
                f"""
                <table style="width:100%; border-collapse:collapse; margin-bottom:0.5rem;">
                  <tr>
                    <th style="border:1px solid {c['border']}; padding:6px 10px; text-align:left; color:{c['text']};">Document A</th>
                    <th style="border:1px solid {c['border']}; padding:6px 10px; text-align:left; color:{c['text']};">Document B</th>
                  </tr>
                  <tr>
                    <td style="border:1px solid {c['border']}; padding:6px 10px; color:{c['text']};">{conflict['document_a_title']}</td>
                    <td style="border:1px solid {c['border']}; padding:6px 10px; color:{c['text']};">{conflict['document_b_title']}</td>
                  </tr>
                </table>
                """,
                unsafe_allow_html=True,
            )
            st.caption(f"Similarity {conflict['similarity']:.2f}")
            col1, col2 = st.columns(2)
            col1.caption(f"{conflict['document_a_title']} — page {conflict['chunk_a_page']}")
            col1.write(conflict["chunk_a_text"])
            col2.caption(f"{conflict['document_b_title']} — page {conflict['chunk_b_page']}")
            col2.write(conflict["chunk_b_text"])
            st.write(f"**Why this looks like a conflict:** {conflict['explanation']}")
            if conflict["status"] == "resolved":
                st.markdown(stamp("Resolved", "brass"), unsafe_allow_html=True)
            else:
                st.markdown(stamp("Open"), unsafe_allow_html=True)
                if st.button("Mark resolved", key=f"resolve-conflict-{conflict['id']}"):
                    r = api_post(f"/conflicts/{conflict['id']}/resolve")
                    if r.status_code == 200:
                        st.success("Marked resolved.")
                        st.rerun()
                    else:
                        st.error("Could not resolve this conflict.")


def hr_feedback_page() -> None:
    page_title("Feedback — how employees rated your answers to escalations")
    resp = api_get("/feedback/hr-answers")
    if resp.status_code != 200:
        st.error("Couldn't load feedback.")
        return
    rows = resp.json()
    if not rows:
        st.success("No HR-answered escalations yet — feedback appears here once you resolve one.")
        return

    rated = [r for r in rows if r.get("rating")]
    st.caption(
        f"{len(rated)} of {len(rows)} answered escalation(s) have employee feedback"
    )

    for row in rows:
        with st.container(border=True):
            st.markdown(f"**Q:** {row['question_text']}")
            st.write(row["answer_text"])
            if row.get("responder_name"):
                st.caption(f"Answered by {row['responder_name']}")

            rating = row.get("rating")
            if rating == "up":
                st.markdown(stamp("Helpful 👍", "brass"), unsafe_allow_html=True)
            elif rating == "down":
                st.markdown(stamp("Not helpful 👎", "red"), unsafe_allow_html=True)
            else:
                st.markdown(stamp("Awaiting feedback", "brass"), unsafe_allow_html=True)

            if row.get("rating_comment"):
                st.caption(f"Employee comment: {row['rating_comment']}")


def admin_evaluation_page() -> None:
    page_title("Evaluation — retrieval and generation quality over time")

    if st.button("Run evaluation now", type="primary"):
        with st.spinner("Scoring retrieval and generation quality…"):
            resp = api_post("/eval/run")
        if resp.status_code == 200:
            st.success("Evaluation run complete.")
            st.rerun()
        else:
            st.error("Evaluation run failed.")

    resp = api_get("/eval/runs")
    if resp.status_code != 200 or not resp.json():
        st.caption("No evaluation runs yet.")
        return
    runs = list(reversed(resp.json()))  # oldest first, for trend charts

    latest = runs[-1]
    st.caption(
        f"Latest run: {latest['golden_set_size']} golden question(s), "
        f"{latest['sample_size']} live sample(s)"
    )
    col1, col2, col3, col4, col5 = st.columns(5)
    retrieval = latest["retrieval_metrics"] or {}
    for col, key, label in zip(
        [col1, col2, col3, col4, col5],
        ["precision_at_k", "recall_at_k", "mrr", "ndcg", "map"],
        ["P@k", "R@k", "MRR", "nDCG", "MAP"],
    ):
        value = retrieval.get(key)
        col.metric(label, f"{value:.2f}" if value is not None else "—")

    generation = latest["generation_metrics"] or {}
    if generation:
        st.caption("Generation quality (latest run)")
        gcols = st.columns(len(generation))
        for col, (key, value) in zip(gcols, generation.items()):
            col.metric(key.replace("_", " ").title(), f"{value:.2f}")

    if len(runs) > 1:
        st.divider()
        st.subheader("Trend")
        metric_series = {}
        for run in runs:
            for key, value in {**(run["retrieval_metrics"] or {}), **(run["generation_metrics"] or {})}.items():
                metric_series.setdefault(key, []).append(value)
        for key, values in metric_series.items():
            if len(values) == len(runs):
                themed_bar_chart({run["run_at"][:10]: v for run, v in zip(runs, values)})
                st.caption(key.replace("_", " ").title())


def hr_analytics_page() -> None:
    page_title("Analytics — what employees are asking about")

    resp = api_get("/analytics/summary")
    if resp.status_code == 200:
        summary = resp.json()
        col1, col2, col3 = st.columns(3)
        rate = summary["escalation_rate"]
        col1.metric("Escalation rate (30d)", f"{rate['rate_pct']}%",
                    f"{rate['escalated']}/{rate['total_queries']} queries")
        resolution = summary["resolution_time"]
        median = resolution["median_hours"]
        col2.metric("Median resolution", f"{median}h" if median is not None else "—")
        col3.metric("Resolved (30d)", resolution["resolved_count"])

        if summary["top_topics"]:
            st.caption("Top topics (30 days)")
            themed_bar_chart(
                {row["topic"]: row["count"] for row in summary["top_topics"]}
            )

    st.divider()
    st.subheader("Ask the analytics assistant")

    conversation_sidebar("analytics")
    render_backend_history("analytics", with_citations=False)

    question = st.chat_input("e.g. What are employees most concerned about?")
    if not question:
        return
    with st.chat_message("user"):
        st.write(question)
    with st.chat_message("assistant"):
        with st.spinner("Crunching the numbers…"):
            resp = api_post(
                "/analytics/ask",
                json={
                    "question": question,
                    "conversation_id": st.session_state.get("active_conv_analytics"),
                },
            )
    if resp.status_code != 200:
        st.error("The analytics assistant couldn't answer that.")
        return
    st.session_state["active_conv_analytics"] = resp.json()["conversation_id"]
    st.rerun()


# --------------------------------------------------------------------------- #
# Router                                                                       #
# --------------------------------------------------------------------------- #

ROLE_LABELS = {"employee": "Employee", "manager": "Manager", "hr": "HR", "admin": "Admin"}

EMPLOYEE_PAGES = {"Ask a question": employee_ask_page}
MANAGER_PAGES = EMPLOYEE_PAGES
HR_PAGES = {
    "Ask a question": employee_ask_page,
    "Escalations": hr_escalation_queue_page,
    "Documents": hr_documents_page,
    "Conflicts": hr_conflicts_page,
    "Feedback": hr_feedback_page,
    "People": hr_people_page,
    "Analytics": hr_analytics_page,
}
ADMIN_PAGES = {**HR_PAGES, "Evaluation": admin_evaluation_page}

ROLE_PAGES = {
    "employee": EMPLOYEE_PAGES,
    "manager": MANAGER_PAGES,
    "hr": HR_PAGES,
    "admin": ADMIN_PAGES,
}


def main() -> None:
    global _cookies
    from streamlit_cookies_manager import EncryptedCookieManager

    _cookies = EncryptedCookieManager(prefix="hr-vichar/", password=COOKIE_PASSWORD)
    if not _cookies.ready():
        # Cookie component still loading; halt this run — it triggers a rerun.
        st.stop()

    # Handle a pending logout here, in a run that renders to completion, so the
    # queued cookie-delete is flushed to the browser (and logout survives reload).
    if st.session_state.pop("_do_logout", False):
        _perform_logout()

    restore_session()

    if "access_token" not in st.session_state or "user" not in st.session_state:
        login_view()
        return

    inject_styles()
    inject_contract()
    role = st.session_state["user"]["role"]
    pages = ROLE_PAGES.get(role, EMPLOYEE_PAGES)

    if st.session_state.get("active_page") not in pages:
        st.session_state["active_page"] = next(iter(pages))

    top_bar(pages)
    notifications_banner()
    pages[st.session_state["active_page"]]()


if __name__ == "__main__":
    main()
