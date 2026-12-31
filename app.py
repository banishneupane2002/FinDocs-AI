import os
import sys
import json
import re
import math
import time
import html
import base64
import subprocess
import urllib.parse
import lancedb
import streamlit as st
from sentence_transformers import SentenceTransformer
from groq import Groq

# 1. Modular Imports from styles and core package
from styles import (
    CUSTOM_CSS,
    inject_sidebar_backdrop,
    USER_CHAT_BUBBLE_COLOR,
    USER_CHAT_TEXT_COLOR,
    VERIFIED_SOURCES_BADGE_BG,
    VERIFIED_SOURCES_BADGE_TEXT,
    VERIFIED_SOURCES_BADGE_BORDER
)
from core import (
    decode_preeti_text,
    extract_query_years,
    clean_query_for_search,
    build_document_year_map,
    prioritize_matching_document,
    expand_query_crosslingual,
    hybrid_search,
    call_groq_with_retry,
    extract_cited_sources,
    detect_query_disambiguation,
    build_rag_prompt,
    run_ingestion,
    check_filesystem_out_of_sync,
    delete_document,
    get_file_metadata,
    categorize_file,
    get_unified_directive_for_page,
    MODELS_TO_TRY
)
from core.context import route_query, search_for_question, build_page_context
from core.query_log import (log_event, new_id, answer_status, read_log,
                            questions_with_feedback, backend_name, sheet_status,
                            test_sheet_connection, LOCAL_LOG)


def _record_feedback(log_id: str, question: str, widget_key: str):
    """Called when an employee clicks 👍/👎 under an answer."""
    value = st.session_state.get(widget_key)
    if value is not None:
        log_event(id=log_id, event="feedback", question=question, feedback="👍" if value == 1 else "👎")

# 2. Page Configuration
st.set_page_config(
    page_title="Best Finance Regulatory Intelligence",
    page_icon="https://bestfinance.com.np/image/catalog/logo/favicon.png",
    layout="wide",
    initial_sidebar_state="collapsed"
)

# Inject Institutional Theme Stylesheet & Sidebar Backdrop Controller
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)
inject_sidebar_backdrop()

@st.cache_data
def get_brand_logo_b64():
    p = os.path.join(os.path.dirname(__file__), "best_finance_logo.png")
    if os.path.exists(p):
        with open(p, "rb") as f:
            return base64.b64encode(f.read()).decode("utf-8")
    return ""

brand_logo_b64 = get_brand_logo_b64()

# 3. Read Groq API Key
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
if not GROQ_API_KEY:
    try:
        GROQ_API_KEY = st.secrets.get("GROQ_API_KEY", "")
    except Exception:
        pass
if not GROQ_API_KEY and os.path.exists(".env"):
    with open(".env", "r", encoding="utf-8") as f:
        for line in f:
            if line.startswith("GROQ_API_KEY="):
                GROQ_API_KEY = line.strip().split("=", 1)[1].strip()

if not GROQ_API_KEY:
    GROQ_API_KEY = ""

MODEL_NAME = MODELS_TO_TRY[0]

# Session State Initializations
if "groq_api_key" not in st.session_state:
    st.session_state.groq_api_key = GROQ_API_KEY
if "translation_cache" not in st.session_state:
    st.session_state.translation_cache = {}
if "model_usage" not in st.session_state:
    st.session_state.model_usage = {}
if "model_status" not in st.session_state:
    st.session_state.model_status = {}

# 4. Cached ML Resources
@st.cache_resource(show_spinner=False)
def load_models():
    embed = SentenceTransformer("paraphrase-multilingual-MiniLM-L12-v2")
    groq_c = Groq(api_key=GROQ_API_KEY) if GROQ_API_KEY else None
    return embed, groq_c

embedding_model, groq_client = load_models()

def get_live_table():
    db = lancedb.connect("./lancedb_data")
    return db.open_table("bank_documents")

try:
    table = get_live_table()
except Exception:
    table = None

def open_pdf_at_page(pdf_name: str, page: int):
    """Opens the local PDF on Windows directly scrolled to the specified page in Chrome or Edge."""
    pdf_path = os.path.join("File_System", pdf_name)
    if not os.path.exists(pdf_path):
        pdf_path = pdf_name
    if not os.path.exists(pdf_path):
        st.warning(f"File '{pdf_name}' not found on disk.")
        return

    abs_path = os.path.abspath(pdf_path).replace("\\", "/")
    target_url = f"file:///{abs_path}#page={page}"

    browsers = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]

    for b_path in browsers:
        if os.path.exists(b_path):
            try:
                subprocess.Popen([b_path, target_url])
                st.toast(f"Opening {pdf_name} at Page {page}...")
                return
            except Exception:
                continue

    try:
        os.startfile(os.path.abspath(pdf_path))
    except Exception as e:
        st.error(f"Error opening document: {e}")

@st.cache_data(max_entries=64, show_spinner=False)
def render_pdf_page_png(pdf_name: str, page: int):
    """One PDF page as a PNG image, shown inside the app. Works the same in every browser
    (Edge's PDF viewer often ignores '#page=N' and opens page 1). None if unavailable."""
    try:
        import pymupdf
        path = os.path.join("File_System", pdf_name)
        if not os.path.exists(path):
            return None
        with pymupdf.open(path) as doc:
            if not 1 <= int(page) <= len(doc):
                return None
            return doc[int(page) - 1].get_pixmap(dpi=110).tobytes("png")
    except Exception:
        return None


def single_page_link(pdf_name: str, page: int) -> str:
    """Path (under app/static/) of a one-page PDF containing just this page, created once in
    static/_pages/. Browsers such as Chrome and Edge often ignore '#page=N' and open page 1;
    a one-page file always shows the right page. Falls back to the full PDF with '#page=N'."""
    full = f"{urllib.parse.quote(pdf_name)}#page={page}"
    try:
        import pymupdf
        src = os.path.join("File_System", pdf_name)
        if not pdf_name.lower().endswith(".pdf") or not os.path.exists(src):
            return full
        out_dir = os.path.join("static", "_pages")   # not scanned by INGEST.PY / the watcher
        out_name = f"{os.path.splitext(pdf_name)[0]}_p{int(page)}.pdf"
        out_path = os.path.join(out_dir, out_name)
        if not os.path.exists(out_path):
            os.makedirs(out_dir, exist_ok=True)
            with pymupdf.open(src) as doc:
                if not 1 <= int(page) <= len(doc):
                    return full
                one = pymupdf.open()
                one.insert_pdf(doc, from_page=int(page) - 1, to_page=int(page) - 1)
                one.save(out_path)
                one.close()
        return f"_pages/{urllib.parse.quote(out_name)}"
    except Exception:
        return full


def render_right_sources_panel(active_msg=None, key_prefix="rs"):
    """Renders the Right Slide-Over Panel and shifts all Chatbot contents to the left."""
    cited_sources = active_msg.get("sources", []) if active_msg else []
    other_sources = active_msg.get("other_sources", []) if active_msg else []
    target_years = set(active_msg.get("target_years", [])) if (active_msg and active_msg.get("target_years")) else None
    target_doc = active_msg.get("target_doc") if active_msg else None

    num_cited = len(cited_sources)
    badge_html = f'<span class="right-sidebar-badge" style="background: #F0F7FD; color: #1c75bb; border-color: #BAE0F8;">● {num_cited} Cited</span>' if num_cited > 0 else '<span class="right-sidebar-badge" style="background: #F8FAFC; color: #64748B; border-color: #E2E8F0;">Standby</span>'

    # 1. Seamlessly shift Chatbot to left area, and limit Footer so it NEVER overlaps the Right Sidebar
    st.markdown("""
    <style>
    @media (min-width: 1024px) {
        /* Shift Chatbot Canvas to left area so user can scroll chat up and down freely */
        .block-container,
        div[data-testid="stMainBlockContainer"] {
            margin-left: auto !important;
            margin-right: 440px !important;
            max-width: 820px !important;
            width: calc(100% - 440px) !important;
        }

        /* Footer Container STOPS at the Right Sidebar (440px from right) */
        div[data-testid="stBottom"],
        footer[data-testid="stBottom"] {
            left: 0 !important;
            right: 440px !important;
            width: calc(100% - 440px) !important;
            max-width: calc(100% - 440px) !important;
            z-index: 998 !important;
        }

        /* Center the Chat Input Pill inside the left chat footer */
        div[data-testid="stChatInput"] {
            max-width: 760px !important;
            margin: 0 auto !important;
        }
    }

    /* Completely eliminate any backdrop so the main chat section is 100% scrollable and interactive */
    .drawer-backdrop,
    #right-drawer-backdrop {
        display: none !important;
        pointer-events: none !important;
    }
    </style>
    """, unsafe_allow_html=True)

    with st.container(key="right_popup_drawer_wrap"):
        # Header row: Title & badge on left, Close button on right
        col_hdr_left, col_hdr_close = st.columns([0.84, 0.16], vertical_alignment="center")
        with col_hdr_left:
            st.markdown(f"""
             <div style="display: flex; align-items: center; gap: 8px;">
                <div class="right-sidebar-icon-box">
                    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="#1c75bb" style="width: 18px; height: 18px;">
                        <path d="M19.5 21a3 3 0 0 0 3-3v-4.5a3 3 0 0 0-3-3h-15a3 3 0 0 0-3 3V18a3 3 0 0 0 3 3h15ZM1.5 10.146V6a3 3 0 0 1 3-3h5.379a2.25 2.25 0 0 1 1.59.659l2.122 2.121c.14.141.331.22.53.22H19.5a3 3 0 0 1 3 3v1.146A4.483 4.483 0 0 0 19.5 9h-15a4.483 4.483 0 0 0-3 1.146Z" />
                    </svg>
                </div>
                <span style="font-size: 1.02rem; font-weight: 700; color: #111827;">Sources & References</span>
                {badge_html}
            </div>
            <div style="font-size: 0.78rem; color: #64748B; margin-top: 4px;">Official regulatory documents and cited pages</div>
            """, unsafe_allow_html=True)

        with col_hdr_close:
            if st.button("✕", key=f"{key_prefix}_close_btn", help="Close sources sidebar"):
                st.session_state.show_right_sidebar = False
                st.session_state.active_source_msg_idx = None
                st.rerun()

        st.markdown("<div style='height: 1px; background: #E5E7EB; margin: 14px 0 16px 0;'></div>", unsafe_allow_html=True)

        if not cited_sources and not other_sources:
            st.markdown("""
            <div class="right-sidebar-empty-state">
                <div class="right-sidebar-empty-icon">
                    <svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke-width="1.8" stroke="#1c75bb" style="width: 24px; height: 24px;">
                        <path stroke-linecap="round" stroke-linejoin="round" d="M12 6.042A8.967 8.967 0 0 0 6 3.75c-1.052 0-2.062.18-3 .512v14.25A8.987 8.987 0 0 1 6 18c2.305 0 4.408.867 6 2.292m0-14.25a8.966 8.966 0 0 1 6-2.292c1.052 0 2.062.18 3 .512v14.25A8.987 8.987 0 0 0 18 18a8.967 8.967 0 0 0-6 2.292m0-14.25v14.25" />
                    </svg>
                </div>
                <div style="font-weight: 600; font-size: 0.90rem; color: #1E293B; margin-bottom: 4px;">No Active Citations</div>
                <div style="font-size: 0.78rem; color: #64748B; line-height: 1.45; margin-bottom: 16px;">
                    Ask any question about NRB directives, rules, or limits. Verified official sources and cited pages will appear in this panel.
                </div>
                <div style="background-color: #F8FAFC; border: 1px dashed #E2E8F0; border-radius: 8px; padding: 10px 12px; text-align: left; font-size: 0.75rem; color: #475569;">
                    <div style="font-weight: 600; color: #0F172A; margin-bottom: 4px;">Direct Page Links</div>
                    <div>Citations link directly to the exact page of the official PDF document on file.</div>
                </div>
            </div>
            """, unsafe_allow_html=True)
        else:
            if cited_sources:
                st.markdown("""
                <div style="font-size: 0.70rem; font-weight: 700; color: #1c75bb; letter-spacing: 0.08em; text-transform: uppercase; margin-bottom: 10px; display: flex; align-items: center; gap: 6px;">
                    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20" fill="#1c75bb" style="width: 13px; height: 13px;">
                        <path fill-rule="evenodd" d="M10 18a8 8 0 1 0 0-16 8 8 0 0 0 0 16Zm3.857-9.809a.75.75 0 0 0-1.214-.882l-3.483 4.79-1.88-1.88a.75.75 0 1 0-1.06 1.061l2.5 2.5a.75.75 0 0 0 1.137-.089l4-5.5Z" clip-rule="evenodd" />
                    </svg>
                    Primary Cited Sources
                </div>
                """, unsafe_allow_html=True)

                for idx, c in enumerate(cited_sources):
                    if isinstance(c, dict):
                        src_name = c['source']
                        pg_num = c['page']
                        snippet_text = c.get('text', '').strip()
                    else:
                        src_name = str(c).replace("**", "")
                        pg_num = 1
                        snippet_text = ""

                    safe_filename = urllib.parse.quote(src_name)

                    st.markdown(f"""
                    <div class="right-sidebar-source-item" style="margin-bottom: 6px;">
                        <div style="display: flex; align-items: flex-start; gap: 10px;">
                            <div style="background: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 6px; width: 28px; height: 28px; display: flex; align-items: center; justify-content: center; flex-shrink: 0; margin-top: 1px;">
                                <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="#1c75bb" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="width: 15px; height: 15px;">
                                    <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path>
                                    <polyline points="14 2 14 8 20 8"></polyline>
                                </svg>
                            </div>
                            <div style="flex: 1; min-width: 0;">
                                <div style="font-weight: 600; color: #0F172A; font-size: 0.84rem; word-break: break-word; line-height: 1.3;">{src_name}</div>
                                <div style="display: flex; align-items: center; gap: 6px; margin-top: 3px;">
                                    <span style="background: #F0F7FD; color: #1c75bb; font-size: 0.72rem; font-weight: 600; padding: 1px 7px; border-radius: 4px; border: 1px solid #BAE0F8;">Page {pg_num}</span>
                                </div>
                            </div>
                        </div>
                    </div>
                    """, unsafe_allow_html=True)

                    col_open, col_full = st.columns([0.62, 0.38])
                    with col_open:
                        st.link_button(
                            f"Open Page {pg_num} ↗",
                            f"/app/static/{single_page_link(src_name, pg_num)}",
                            use_container_width=True,
                            key=f"{key_prefix}_link_{idx}_{pg_num}"
                        )
                    with col_full:
                        st.link_button(
                            "Full PDF ↗",
                            f"/app/static/{safe_filename}#page={pg_num}",
                            use_container_width=True,
                            key=f"{key_prefix}_full_{idx}_{pg_num}"
                        )

                    # The exact page, shown here in the app (does not depend on the browser's PDF viewer)
                    if str(src_name).lower().endswith(".pdf"):
                        with st.expander(f"View page {pg_num} here", key=f"{key_prefix}_page_{idx}_{pg_num}", expanded=(idx == 0)):
                            page_png = render_pdf_page_png(src_name, pg_num)
                            if page_png:
                                st.image(page_png, width="stretch")
                            else:
                                st.caption("Page preview not available.")

                    if snippet_text:
                        with st.expander("View extracted text", key=f"{key_prefix}_exp_{idx}_{pg_num}", expanded=False):
                            escaped_text = html.escape(snippet_text)
                            st.markdown(
                                f'<div class="extracted-text-box" style="font-size: 0.80rem; max-height: 180px; overflow-y: auto; white-space: pre-wrap; word-break: break-word; background: #F8FAFC; padding: 8px 10px; border-radius: 6px; border: 1px solid #E2E8F0; color: #334155;">{escaped_text}</div>',
                                unsafe_allow_html=True
                            )
                    st.markdown("<div style='height: 8px;'></div>", unsafe_allow_html=True)

            if other_sources:
                cited_keys = {(c['source'], c['page']) for c in cited_sources if isinstance(c, dict)}
                remaining = [c for c in other_sources if (c['source'], c['page']) not in cited_keys]
                if remaining:
                    def other_sort_key(c):
                        src = c['source']
                        ym = re.search(r'(20[78][0-9]|20[12][0-9])', src)
                        yr = int(ym.group(1)) if ym else 0
                        target_match = 0
                        if target_doc:
                            if isinstance(target_doc, (list, set, tuple)) and src in target_doc:
                                target_match = 0
                            elif isinstance(target_doc, str) and src == target_doc:
                                target_match = 0
                        elif target_years and yr in target_years:
                            target_match = 0
                        else:
                            target_match = 1
                        return (target_match, -yr if not target_years else 0, c.get('page', 0))

                    remaining.sort(key=other_sort_key)

                    st.markdown("<div style='height: 10px;'></div>", unsafe_allow_html=True)
                    with st.expander(f"Other reference pages ({len(remaining)})", key=f"{key_prefix}_other_exp", expanded=False):
                        for idx, c in enumerate(remaining):
                            src_name = c['source']
                            pg_num = c['page']
                            safe_filename = urllib.parse.quote(src_name)

                            st.markdown(f"""
                            <div style="padding: 6px 0 2px 0; border-bottom: 1px solid #F1F5F9; font-size: 0.80rem;">
                                <div style="font-weight: 500; color: #1E293B; word-break: break-word;">{src_name}</div>
                                <div style="color: #64748B; font-size: 0.74rem;">Page {pg_num}</div>
                            </div>
                            """, unsafe_allow_html=True)
                            st.link_button(
                                f"Open Page {pg_num} ↗",
                                f"/app/static/{single_page_link(src_name, pg_num)}",
                                use_container_width=True,
                                key=f"{key_prefix}_rem_{idx}_{pg_num}"
                            )

# Backward-compatibility alias
render_verified_sources = render_right_sources_panel

# 5. Live Repository State (Fast cached source metadata without heavy vector loading)
@st.cache_data(ttl=60, show_spinner=False)
def get_cached_sources():
    try:
        t = get_live_table()
        df_src = t.search().select(["source"]).to_pandas()
        return df_src["source"].value_counts().to_dict()
    except Exception:
        return {}

sources_summary = get_cached_sources()
doc_options = ["All Documents"] + list(sources_summary.keys())
all_disk_files = [f for f in os.listdir("File_System") if f.lower().endswith((".pdf", ".docx", ".txt"))] if os.path.exists("File_System") else []


# ==========================================
# PAGE 1: REGULATORY ASSISTANT (/)
# ==========================================
def render_assistant_page():

    # Top Unified Institutional Navbar (Logo Left, Title Centered, Badge Right)
    st.markdown(f"""
    <div class="institutional-navbar">
        <div class="navbar-left">
            <a href="https://bestfinance.com.np" target="_blank" class="navbar-brand-link">
                <img src="data:image/png;base64,{brand_logo_b64}" 
                     alt="Best Finance Company Ltd." 
                     class="navbar-brand-logo">
            </a>
        </div>
        <div class="navbar-center">
            <div class="navbar-title-container">
                <div class="navbar-title-icon">
                    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="white" style="width: 20px; height: 20px;">
                        <path fill-rule="evenodd" d="M12.516 2.17a.75.75 0 0 0-1.032 0 11.209 11.209 0 0 1-7.877 3.08.75.75 0 0 0-.722.515A12.74 12.74 0 0 0 2.25 9.75c0 5.942 4.064 10.933 9.563 12.348a.749.749 0 0 0 .374 0c5.499-1.415 9.563-6.406 9.563-12.348 0-1.39-.223-2.73-.635-3.985a.75.75 0 0 0-.722-.516l-.143.001c-2.996 0-5.717-1.17-7.734-3.08Zm3.094 8.016a.75.75 0 1 0-1.22-.872l-3.236 4.53L9.53 12.22a.75.75 0 0 0-1.06 1.06l2.25 2.25a.75.75 0 0 0 1.14-.094l3.75-5.25Z" clip-rule="evenodd" />
                    </svg>
                </div>
                <div class="navbar-title-content">
                    <div class="navbar-title-heading">Regulatory & Directive Assistant</div>
                    </div>
            </div>
        </div>
        <div class="navbar-right">
            <div class="navbar-status-badge">
                <span class="status-pulse-dot"></span>
                <span class="status-badge-text">Verified sources only</span>
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    # Sidebar Filters & Chat Controls (Positioned Below Best Finance Logo)
    with st.sidebar:
        # Page Navigation Links (Directly Below Logo!)
        with st.container(key="nav_active_link"):
            st.page_link(assistant_page, label="Regulatory Assistant", icon=":material/chat:")
        with st.container(key="nav_inactive_link"):
            st.page_link(admin_page, label="Document Management", icon=":material/folder:")

        st.markdown("<div style='height: 14px;'></div>", unsafe_allow_html=True)
        st.markdown("""
        <div style="font-size: 0.72rem; font-weight: 600; letter-spacing: 0.06em; color: #FFFFFF; text-transform: uppercase; margin-bottom: 8px; display: flex; align-items: center; gap: 6px;">
            <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20" fill="#FFFFFF" style="width: 13px; height: 13px;">
                <path fill-rule="evenodd" d="M2.628 1.601C5.028 1.206 7.49 1 10 1s4.973.206 7.372.601a.75.75 0 0 1 .628.74v2.288a2.25 2.25 0 0 1-.659 1.59l-4.682 4.683a2.25 2.25 0 0 0-.659 1.59v3.037c0 .684-.31 1.33-.844 1.757l-1.937 1.55A.75.75 0 0 1 8 18.25v-5.757a2.25 2.25 0 0 0-.659-1.591L2.659 6.22A2.25 2.25 0 0 1 2 4.629V2.34a.75.75 0 0 1 .628-.74Z" clip-rule="evenodd" />
            </svg>
            Scope & Filter
        </div>
        """, unsafe_allow_html=True)

        CATEGORY_OPTIONS = {
            "all": "All categories (Auto)",
            "unified": "Unified Directives (एकीकृत निर्देशन)",
            "payment": "Payment Directives (भुक्तानी निर्देशन)",
            "report": "Supervision Reports (सुपरीवेक्षण प्रतिवेदन)",
            "other": "Circulars & Other (अन्य परिपत्र)"
        }

        selected_cat = st.selectbox(
            "Category scope",
            options=list(CATEGORY_OPTIONS.keys()),
            format_func=lambda k: CATEGORY_OPTIONS[k],
            index=0,
            label_visibility="visible"
        )

        all_available_docs = list(sources_summary.keys())
        if selected_cat == "all":
            category_docs = all_available_docs
            doc_dropdown_options = ["All documents (Global)"] + all_available_docs
        else:
            category_docs = [f for f in all_available_docs if categorize_file(f) == selected_cat]
            if category_docs:
                doc_dropdown_options = [f"All Documents in this Category ({len(category_docs)})"] + category_docs
            else:
                doc_dropdown_options = ["No documents found in this category"]

        selected_doc_choice = st.selectbox(
            "Document",
            options=doc_dropdown_options,
            index=0,
            label_visibility="visible"
        )

        st.caption("AI auto-detects the directive and fiscal year from your question if selected 'Auto'.")

        if selected_cat == "all" and selected_doc_choice.startswith("All documents"):
            selected_doc = "All Documents"
        elif selected_doc_choice.startswith("All Documents in this Category"):
            selected_doc = category_docs
        elif selected_doc_choice.startswith("No documents"):
            selected_doc = "All Documents"
        else:
            selected_doc = selected_doc_choice

        st.divider()

        # Chat Actions
        if st.button("Clear Chat History", use_container_width=True):
            st.session_state.messages = [
                {
                    "role": "assistant",
                    "content": "नमस्ते! म बेष्ट फाइनान्स कम्पनी लि. (Best Finance Company Ltd.) को आधिकारिक नियामक सहायक हुँ। तपाईं नेपाल राष्ट्र बैंकका परिपत्र, निर्देशन, कारोबार सीमा वा शुल्कबारे कुनै पनि प्रश्न सोध्न सक्नुहुन्छ।",
                    "sources": [],
                    "latency": None
                }
            ]
            st.session_state.active_source_msg_idx = None
            st.session_state.show_right_sidebar = False
            st.rerun()

    # Chat History in Session State
    if "messages" not in st.session_state:
        st.session_state.messages = [
            {
                "role": "assistant",
                "content": "नमस्ते! म बेष्ट फाइनान्स कम्पनी लि. (Best Finance Company Ltd.) को आधिकारिक नियामक सहायक हुँ। तपाईं नेपाल राष्ट्र बैंकका परिपत्र, निर्देशन, कारोबार सीमा वा शुल्कबारे कुनै पनि प्रश्न सोध्न सक्नुहुन्छ।",
                "sources": [],
                "other_sources": [],
                "target_years": [],
                "target_doc": None,
                "latency": None
            }
        ]

    # Display Previous Messages (Lovable Layout: Clean Pill on Right, Shield Avatar on Left)
    for i, msg in enumerate(st.session_state.messages):
        if msg["role"] == "user":
            st.markdown(f"""
            <div style="display: flex; justify-content: flex-end; margin: 12px 0 16px 0;">
                <div style="background-color: {USER_CHAT_BUBBLE_COLOR}; color: {USER_CHAT_TEXT_COLOR}; border-radius: 24px; padding: 10px 22px; font-weight: 500; font-size: 0.94rem; max-width: 80%; box-shadow: 0 2px 8px rgba(0, 165, 79, 0.22);">
                    {msg["content"]}
                </div>
            </div>
            """, unsafe_allow_html=True)
        else:
            col_av, col_body = st.columns([0.045, 0.955])
            with col_av:
                st.markdown("""
                <div style="width: 34px; height: 34px; border-radius: 50%; background: linear-gradient(135deg, #1c75bb 0%, #00a54f 100%); display: flex; align-items: center; justify-content: center; box-shadow: 0 2px 8px rgba(0, 165, 79, 0.25); margin-top: 4px;">
                    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="white" style="width: 18px; height: 18px;">
                        <path fill-rule="evenodd" d="M12.516 2.17a.75.75 0 0 0-1.032 0 11.209 11.209 0 0 1-7.877 3.08.75.75 0 0 0-.722.515A12.74 12.74 0 0 0 2.25 9.75c0 5.942 4.064 10.933 9.563 12.348a.749.749 0 0 0 .374 0c5.499-1.415 9.563-6.406 9.563-12.348 0-1.39-.223-2.73-.635-3.985a.75.75 0 0 0-.722-.516l-.143.001c-2.996 0-5.717-1.17-7.734-3.08Zm3.094 8.016a.75.75 0 1 0-1.22-.872l-3.236 4.53L9.53 12.22a.75.75 0 0 0-1.06 1.06l2.25 2.25a.75.75 0 0 0 1.14-.094l3.75-5.25Z" clip-rule="evenodd" />
                    </svg>
                </div>
                """, unsafe_allow_html=True)
            with col_body:
                if msg.get("clarification_options"):
                    c_title = msg.get("clarification_title", "स्पष्टीकरण आवश्यक (Clarification)")

                    st.markdown(f"""
                    <div class="clarification-card">
                        <div class="clarification-card-header">
                            <span class="clarification-card-title">{c_title}</span>
                        </div>
                        <div class="clarification-card-body">
                            {msg["content"]}
                        </div>
                    </div>
                    """, unsafe_allow_html=True)

                    opts = msg.get("clarification_options", [])
                    for opt_idx, opt in enumerate(opts):
                        btn_key = f"clarif_btn_{i}_{opt_idx}"
                        if st.button(opt["label"], key=btn_key, use_container_width=True):
                            st.session_state.pending_query = opt["query"]
                            if opt.get("category"):
                                st.session_state.pending_category = opt["category"]
                            st.rerun()

                    if msg.get("latency"):
                        st.caption(f"{msg['latency']}")
                else:
                    st.markdown(msg["content"], unsafe_allow_html=True)
                    if msg.get("latency"):
                        st.caption(f"{msg['latency']}")
                    if msg.get("sources") or msg.get("other_sources"):
                        num_s = len(msg.get("sources", []))
                        col_ind, col_view = st.columns([0.65, 0.35], vertical_alignment="center")
                        with col_ind:
                            st.markdown(f"""
                            <div style="display: inline-flex; align-items: center; gap: 6px; background-color: {VERIFIED_SOURCES_BADGE_BG}; border: 1px solid {VERIFIED_SOURCES_BADGE_BORDER}; border-radius: 20px; padding: 4px 12px; margin-top: 6px;">
                                <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20" fill="{VERIFIED_SOURCES_BADGE_TEXT}" style="width: 14px; height: 14px;">
                                    <path fill-rule="evenodd" d="M15.621 4.379a3 3 0 0 0-4.242 0l-7 7a3 3 0 0 0 4.241 4.243h.001l.497-.5a.75.75 0 0 1 1.064 1.057l-.498.501-.002.002a4.5 4.5 0 0 1-6.364-6.364l7-7a4.5 4.5 0 0 1 6.368 6.36l-3.455 3.553A2.625 2.625 0 1 1 9.52 9.52l3.45-3.451a.75.75 0 1 1 1.061 1.06l-3.45 3.451a1.125 1.125 0 0 0 1.587 1.595l3.454-3.553a3 3 0 0 0 0-4.242Z" clip-rule="evenodd" />
                                </svg>
                                <span style="font-size: 0.80rem; font-weight: 600; color: {VERIFIED_SOURCES_BADGE_TEXT};">
                                    {num_s} verified source(s) cited
                                </span>
                            </div>
                            """, unsafe_allow_html=True)
                        with col_view:
                            if st.button("View in sidebar →", key=f"btn_src_{i}", type="secondary"):
                                st.session_state.show_right_sidebar = True
                                st.session_state.active_source_msg_idx = i
                    # Was this answer correct? (feeds the question log on the admin page)
                    if msg.get("log_id"):
                        fb_key = f"fb_{msg['log_id']}"
                        st.feedback("thumbs", key=fb_key, on_change=_record_feedback,
                                    args=(msg["log_id"], msg.get("question", ""), fb_key))

    # Input Box ALWAYS AT BOTTOM OF SCREEN
    pending_q = st.session_state.pop("pending_query", None)
    pending_cat = st.session_state.pop("pending_category", None)
    active_query = st.chat_input("Ask a question about NRB directives, rules, or limits (उदा: स्वःघोषणासम्बन्धी व्यवस्था)...")

    if not active_query and pending_q:
        active_query = pending_q

    if active_query:
        start_time = time.time()
        # Reset any active drawer so new query takes focus
        st.session_state.show_right_sidebar = False
        st.session_state.active_source_msg_idx = None

        # Clean up any interrupted or trailing orphaned user message before appending new query
        while st.session_state.messages and st.session_state.messages[-1].get("role") == "user":
            st.session_state.messages.pop()

        st.session_state.messages.append({"role": "user", "content": active_query})
        st.markdown(f"""
        <div style="display: flex; justify-content: flex-end; margin: 12px 0 16px 0;">
            <div style="background-color: {USER_CHAT_BUBBLE_COLOR}; color: {USER_CHAT_TEXT_COLOR}; border-radius: 24px; padding: 10px 22px; font-weight: 500; font-size: 0.94rem; max-width: 80%; box-shadow: 0 2px 8px rgba(0, 165, 79, 0.22);">
                {active_query}
            </div>
        </div>
        """, unsafe_allow_html=True)

        # Immediate visual feedback so the UI never feels frozen
        status_placeholder = st.empty()
        status_placeholder.markdown("""
        <div class="system-status-indicator">
            <span class="status-pulse-dot"></span>
            <span>Searching regulatory directives and supervision reports...</span>
        </div>
        """, unsafe_allow_html=True)

        try:
            live_table = table if table is not None else get_live_table()
            doc_year_map = build_document_year_map(live_table)
            matched_years, effective_doc, routed_badge, search_query = route_query(
                active_query, doc_year_map, selected_doc=selected_doc,
                pending_cat=pending_cat, category_labels=CATEGORY_OPTIONS
            )

            status_placeholder.markdown("""
            <div class="system-status-indicator">
                <span class="status-pulse-dot"></span>
                <span>Extracting relevant provisions, clauses, and tables...</span>
            </div>
            """, unsafe_allow_html=True)

            # Cross-Lingual Dual-Pass Hybrid Retrieval
            translated_terms = expand_query_crosslingual(search_query, groq_client, cache=st.session_state.translation_cache)
            results = search_for_question(search_query, live_table, embedding_model, translated_terms,
                                          effective_doc, matched_years, doc_year_map, top_k=8)

            # Check if query is ambiguous or needs clarification across directives / sub-topics (0 Groq tokens)
            is_ambiguous, disambig_info = detect_query_disambiguation(active_query, results, selected_cat=selected_cat, table=live_table)
            if is_ambiguous and disambig_info:
                status_placeholder.empty()
                log_event(id=new_id(), event="question", question=active_query, status="card",
                          scope=effective_doc or "All Documents",
                          answer_preview=" | ".join(o.get("label", "") for o in disambig_info.get("options", [])))
                st.session_state.messages.append({
                    "role": "assistant",
                    "content": disambig_info["message"],
                    "clarification_title": disambig_info.get("title", "स्पष्टीकरण आवश्यक"),
                    "clarification_type": disambig_info.get("type", "disambiguation"),
                    "clarification_options": disambig_info.get("options", []),
                    "sources": [],
                    "other_sources": [],
                    "target_years": [],
                    "target_doc": None,
                    "latency": "Clarification detected (0 Groq tokens • Deterministic)"
                })
                st.rerun()


            # Parent Document Context Windowing with Preeti decoding
            context_text, full_page_map = build_page_context(results, live_table)
            system_prompt = build_rag_prompt(context_text)

            status_placeholder.markdown("""
            <div class="system-status-indicator">
                <span class="status-pulse-dot"></span>
                <span>Synthesizing regulatory answer...</span>
            </div>
            """, unsafe_allow_html=True)

            # Stream Groq Response to UI (Lovable Shield Avatar Layout)
            col_av, col_body = st.columns([0.045, 0.955])
            with col_av:
                st.markdown("""
                <div style="width: 34px; height: 34px; border-radius: 50%; background: linear-gradient(135deg, #1c75bb 0%, #00a54f 100%); display: flex; align-items: center; justify-content: center; box-shadow: 0 2px 8px rgba(0, 165, 79, 0.25); margin-top: 4px;">
                    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="white" style="width: 18px; height: 18px;">
                        <path fill-rule="evenodd" d="M12.516 2.17a.75.75 0 0 0-1.032 0 11.209 11.209 0 0 1-7.877 3.08.75.75 0 0 0-.722.515A12.74 12.74 0 0 0 2.25 9.75c0 5.942 4.064 10.933 9.563 12.348a.749.749 0 0 0 .374 0c5.499-1.415 9.563-6.406 9.563-12.348 0-1.39-.223-2.73-.635-3.985a.75.75 0 0 0-.722-.516l-.143.001c-2.996 0-5.717-1.17-7.734-3.08Zm3.094 8.016a.75.75 0 1 0-1.22-.872l-3.236 4.53L9.53 12.22a.75.75 0 0 0-1.06 1.06l2.25 2.25a.75.75 0 0 0 1.14-.094l3.75-5.25Z" clip-rule="evenodd" />
                    </svg>
                </div>
                """, unsafe_allow_html=True)
            with col_body:
                response_placeholder = st.empty()
                full_response = ""
                active_model_used = None

                # Immediate visible thinking badge inside response area
                response_placeholder.markdown("""
                <div class="system-status-indicator" style="margin-top: 4px;">
                    <span class="status-pulse-dot"></span>
                    <span>System is thinking & analyzing regulatory directives</span>
                    <span class="thinking-dots">
                        <span class="thinking-dot"></span>
                        <span class="thinking-dot"></span>
                        <span class="thinking-dot"></span>
                    </span>
                </div>
                """, unsafe_allow_html=True)

                stream, active_model_used = call_groq_with_retry(
                    groq_client,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": active_query}
                    ],
                    temperature=0.0,
                    max_tokens=2500,
                    stream=True
                )

                first_token_received = False
                for chunk in stream:
                    choice = chunk.choices[0]
                    token = choice.delta.content or ""
                    if token:
                        if not first_token_received:
                            first_token_received = True
                            status_placeholder.empty()
                        full_response += token
                        response_placeholder.markdown(full_response + "▌", unsafe_allow_html=True)
                    elif not full_response:
                        response_placeholder.markdown("""
                        <div class="system-status-indicator" style="margin-top: 4px;">
                            <span class="status-pulse-dot"></span>
                            <span>System is thinking & analyzing regulatory directives</span>
                            <span class="thinking-dots">
                                <span class="thinking-dot"></span>
                                <span class="thinking-dot"></span>
                                <span class="thinking-dot"></span>
                            </span>
                        </div>
                        """, unsafe_allow_html=True)

                status_placeholder.empty()
                if full_response.strip():
                    response_placeholder.markdown(full_response, unsafe_allow_html=True)
                else:
                    full_response = "उपलब्ध कागजातमा यो जानकारी फेला परेन / Information not found in the documents."
                    response_placeholder.markdown(full_response, unsafe_allow_html=True)

                # Track tokens used in session
                approx_tokens = (len(system_prompt) + len(active_query) + len(full_response)) // 4
                if active_model_used:
                    st.session_state.model_usage[active_model_used] = st.session_state.model_usage.get(active_model_used, 0) + approx_tokens

                elapsed_sec = time.time() - start_time
                latency_str = f"Answered in {elapsed_sec:.2f}s via {active_model_used} on Groq LPU"
                st.caption(f"{latency_str}")

                # Extract verified sources cited strictly based on answer and target
                cited_sources = extract_cited_sources(
                    full_response, 
                    results, 
                    full_page_map, 
                    live_table=live_table,
                    target_years=matched_years,
                    target_doc=effective_doc
                )

                # Collect other retrieved candidates so all citations & related pages are accessible
                other_candidates = []
                seen_cand = set()
                for r in results:
                    k = (r['source'], r['page'])
                    if k not in seen_cand:
                        seen_cand.add(k)
                        other_candidates.append({
                            'source': r['source'],
                            'page': r['page'],
                            'text': full_page_map.get(k, r.get('text', ''))
                        })

                # Record the question (for finding unanswered questions later)
                log_id = new_id()
                log_event(id=log_id, event="question", question=active_query,
                          status=answer_status(full_response),
                          scope=effective_doc or "All Documents",
                          pages=list(full_page_map.keys()), model=active_model_used,
                          latency_s=round(elapsed_sec, 2), answer_preview=full_response)

                # Save to Session State
                st.session_state.messages.append({
                    "role": "assistant",
                    "content": full_response,
                    "sources": cited_sources,
                    "other_sources": other_candidates,
                    "target_years": list(matched_years) if matched_years else [],
                    "target_doc": effective_doc if isinstance(effective_doc, (str, list)) else None,
                    "latency": latency_str,
                    "log_id": log_id,
                    "question": active_query
                })

                # Automatically slide open the right sidebar with the latest source
                st.session_state.show_right_sidebar = True
                st.session_state.active_source_msg_idx = len(st.session_state.messages) - 1

                # Seamlessly mount new message into the uniform messages loop
                st.rerun()

        except Exception as e:
            status_placeholder.empty()
            err_msg = f"⚠️ अनुरोध प्रशोधन गर्दा समस्या आयो ({str(e)})। कृपया पुनः प्रयास गर्नुहोस्।"
            st.error(err_msg)
            log_event(id=new_id(), event="question", question=active_query, status="error",
                      answer_preview=str(e))
            st.session_state.messages.append({
                "role": "assistant",
                "content": err_msg,
                "sources": [],
                "other_sources": [],
                "target_years": [],
                "target_doc": None,
                "latency": None
            })
            st.rerun()

    # Slide-Over Right Sidebar Drawer: ONLY pops up if user clicked "View in sidebar"
    if st.session_state.get("show_right_sidebar", False):
        active_idx = st.session_state.get("active_source_msg_idx", None)
        if active_idx is not None and 0 <= active_idx < len(st.session_state.messages):
            active_source_msg = st.session_state.messages[active_idx]
        else:
            assistant_with_sources = [m for m in st.session_state.messages if m.get("role") == "assistant" and (m.get("sources") or m.get("other_sources"))]
            active_source_msg = assistant_with_sources[-1] if assistant_with_sources else None

        render_right_sources_panel(active_source_msg, key_prefix="rs_drawer")

    st.caption("Questions and 👍/👎 feedback are recorded to improve this assistant.")

    # Bottom spacer so the final message and citations are never obscured by the docked input bar
    st.markdown("<div style='height: 110px;'></div>", unsafe_allow_html=True)

# ==========================================
# PAGE 2: DOCUMENT MANAGEMENT & ADMIN (/admin)
# ==========================================
def render_admin_page():
    # Set Admin dashboard canvas width to centered 980px
    st.markdown("<style>div[data-testid='stMainBlockContainer'], .block-container { max-width: 980px !important; }</style>", unsafe_allow_html=True)

    # 0. Automatic Full Database Synchronization on Any File System Changes
    if check_filesystem_out_of_sync():
        with st.spinner("🔄 File system changes detected. Automatically synchronizing database..."):
            res = run_ingestion()
            if res.returncode == 0:
                st.toast("✅ Database automatically synchronized with files on disk!")
                time.sleep(0.6)
                st.rerun()

    @st.cache_data(ttl=60, show_spinner=False)
    def load_admin_data():
        try:
            t = get_live_table()
            return t.to_pandas()
        except Exception:
            return None

    df = load_admin_data()
    total_docs = len(all_disk_files)
    total_chunks = len(df) if df is not None else 0

    # Top Unified Institutional Navbar (Responsive: Logo Left, Admin Header Centered, Status Right)
    st.markdown(f"""
    <div class="institutional-navbar">
        <div class="navbar-left">
            <a href="https://bestfinance.com.np" target="_blank" class="navbar-brand-link">
                <img src="data:image/png;base64,{brand_logo_b64}" 
                     alt="Best Finance Company Ltd." 
                     class="navbar-brand-logo">
            </a>
        </div>
        <div class="navbar-center">
            <div class="navbar-title-container">
                <div class="navbar-title-icon">
                    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="white" style="width: 20px; height: 20px;">
                        <path d="M19.5 21a3 3 0 0 0 3-3v-4.5a3 3 0 0 0-3-3h-15a3 3 0 0 0-3 3V18a3 3 0 0 0 3 3h15ZM1.5 10.146V6a3 3 0 0 1 3-3h5.379a2.25 2.25 0 0 1 1.59.659l2.122 2.121c.14.141.331.22.53.22H19.5a3 3 0 0 1 3 3v1.146A4.483 4.483 0 0 0 19.5 9h-15a4.483 4.483 0 0 0-3 1.146Z" />
                    </svg>
                </div>
                <div class="navbar-title-content">
                    <div class="navbar-title-heading">Document Management & Admin</div>
                </div>
            </div>
        </div>
        <div class="navbar-right">
            <div class="navbar-status-badge">
                <span class="status-pulse-dot"></span>
                <span class="status-badge-text">Auto-Sync Active</span>
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    # Sidebar Status (Positioned Below Best Finance Logo)
    with st.sidebar:
        with st.container(key="nav_inactive_link"):
            st.page_link(assistant_page, label="Regulatory Assistant", icon=":material/chat:")
        with st.container(key="nav_active_link"):
            st.page_link(admin_page, label="Document Management", icon=":material/folder:")

        st.markdown("<div style='height: 14px;'></div>", unsafe_allow_html=True)
        st.markdown("<div style='font-size: 0.88rem; font-weight: 700; color: #FFFFFF; margin-top: 10px;'>Database Synchronization</div>", unsafe_allow_html=True)
        st.markdown("<div style='color: #FFFFFF; font-size: 0.80rem; font-weight: 500; margin-top: 4px;'><span style='color: #00a54f;'>●</span> Auto-Sync Active</div>", unsafe_allow_html=True)
        st.caption("The database automatically stays synchronized whenever documents are added, modified, or deleted .")

    # Category definitions with human-friendly bilingual titles & material icons
    CATEGORY_SECTIONS = [
        {
            "id": "unified",
            "title_en": "Unified Directives",
            "title_np": "बैंक तथा वित्तीय संस्था सम्बन्धी एकीकृत निर्देशन",
            "icon": "account_balance",
            "description": "Comprehensive prudential regulations, capital adequacy, credit classification, and governance directives."
        },
        {
            "id": "payment",
            "title_en": "Payment System Directives",
            "title_np": "भुक्तानी प्रणाली सम्बन्धी एकीकृत निर्देशन",
            "icon": "credit_card",
            "description": "Digital payments, wallet limits, interchange fees, settlement, and PSP/PSO regulations."
        },
        {
            "id": "report",
            "title_en": "Annual Supervision Reports",
            "title_np": "वार्षिक सुपरिवेक्षण तथा निरीक्षण प्रतिवेदन",
            "icon": "bar_chart",
            "description": "Official annual banking supervision reports, balance sheets, and sector reviews."
        },
        {
            "id": "other",
            "title_en": "Circulars & Other Documents",
            "title_np": "अन्य परिपत्र तथा सूचनाहरू",
            "icon": "description",
            "description": "General circulars, press releases, AML/CFT guidelines, and custom uploaded manuals."
        }
    ]

    st.markdown("<div style='margin-bottom: 0.5rem;'></div>", unsafe_allow_html=True)

    # 1. Summary Metrics (3-column layout matching design)
    col_m1, col_m2, col_m3 = st.columns(3)
    with col_m1:
        st.markdown(f"""
        <div class="admin-stat-card">
            <div class="admin-stat-header">
                <svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke-width="1.8" stroke="#059669" class="admin-stat-icon">
                    <path stroke-linecap="round" stroke-linejoin="round" d="M19.5 14.25v-2.625a3.375 3.375 0 0 0-3.375-3.375h-1.5A1.125 1.125 0 0 1 13.5 7.125v-1.5a3.375 3.375 0 0 0-3.375-3.375H8.25m2.25 0H5.625c-.621 0-1.125.504-1.125 1.125v17.25c0 .621.504 1.125 1.125 1.125h12.75c.621 0 1.125-.504 1.125-1.125V11.25a9 9 0 0 0-9-9Z" />
                </svg>
                <span class="admin-stat-label">TOTAL DOCUMENTS</span>
            </div>
            <div class="admin-stat-value">{total_docs} files</div>
        </div>
        """, unsafe_allow_html=True)
    with col_m2:
        st.markdown(f"""
        <div class="admin-stat-card">
            <div class="admin-stat-header">
                <svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke-width="1.8" stroke="#059669" class="admin-stat-icon">
                    <path stroke-linecap="round" stroke-linejoin="round" d="M6.429 9.75 2.25 12l4.179 2.25m0-4.5 5.571 3 5.571-3m-11.142 0L2.25 7.5 12 2.25l9.75 5.25-4.179 2.25m0 0L21.75 12l-4.179 2.25m0 0 4.179 2.25L12 21.75 2.25 16.5l4.179-2.25m11.142 0-5.571 3-5.571-3" />
                </svg>
                <span class="admin-stat-label">INDEXED CHUNKS</span>
            </div>
            <div class="admin-stat-value">{total_chunks:,}</div>
        </div>
        """, unsafe_allow_html=True)
    with col_m3:
        st.markdown(f"""
        <div class="admin-stat-card">
            <div class="admin-stat-header">
                <svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke-width="1.8" stroke="#059669" class="admin-stat-icon">
                    <path stroke-linecap="round" stroke-linejoin="round" d="M2.25 12.75V12A2.25 2.25 0 0 1 4.5 9.75h15A2.25 2.25 0 0 1 21.75 12v.75m-8.69-6.44-2.12-2.12a1.5 1.5 0 0 0-1.061-.44H4.5A2.25 2.25 0 0 0 2.25 6v12a2.25 2.25 0 0 0 2.25 2.25h15A2.25 2.25 0 0 0 21.75 18V9a2.25 2.25 0 0 0-2.25-2.25h-5.379a1.5 1.5 0 0 1-1.06-.44Z" />
                </svg>
                <span class="admin-stat-label">CATEGORIES</span>
            </div>
            <div class="admin-stat-value">{len(CATEGORY_SECTIONS)}</div>
        </div>
        """, unsafe_allow_html=True)

    # 2. Add New Documents Card (Upload & Indexing)
    st.markdown("<div style='height: 18px;'></div>", unsafe_allow_html=True)
    with st.container(border=True):
        st.markdown("""
        <div style="margin-bottom: 14px;">
            <h3 style="font-family: var(--font-helvetica-bold); font-size: 1.15rem; font-weight: 700; color: #111827; margin: 0 0 4px 0;">Add new documents</h3>
            <p style="font-size: 0.85rem; color: #64748B; margin: 0;">PDF, DOCX or TXT, up to 200 MB each. New files are indexed automatically.</p>
        </div>
        """, unsafe_allow_html=True)

        uploaded_files = st.file_uploader(
            "Drop files here or browse",
            type=["pdf", "docx", "txt"],
            accept_multiple_files=True,
            key="admin_doc_uploader",
            label_visibility="collapsed"
        )
        if uploaded_files:
            new_saved = []
            for up_file in uploaded_files:
                save_path = os.path.join("File_System", up_file.name)
                if not os.path.exists(save_path):
                    with open(save_path, "wb") as f:
                        f.write(up_file.getbuffer())
                    new_saved.append(up_file.name)
            if new_saved:
                with st.spinner(f"⚡ Ingesting and indexing {len(new_saved)} new document(s) into database..."):
                    res = run_ingestion()
                    if res.returncode == 0:
                        st.toast(f"✅ Successfully saved and indexed {len(new_saved)} document(s)!")
                        time.sleep(0.6)
                        st.rerun()
                    else:
                        st.error(f"Error during ingestion: {res.stderr[:300]}")

        if st.button("✨ Ingest & index documents", use_container_width=True, type="primary", key="admin_ingest_btn"):
            with st.spinner("Extracting text, resolving Preeti fonts, generating embeddings, and updating LanceDB..."):
                res = run_ingestion()
                if res.returncode == 0:
                    st.success("✅ Successfully indexed all documents into database!")
                    time.sleep(1)
                    st.rerun()
                else:
                    st.error(f"Error during ingestion: {res.stderr[:300]}")

    # 3. Organized Document Catalog
    st.markdown("<div style='height: 24px;'></div>", unsafe_allow_html=True)
    col_cat_header, col_cat_search = st.columns([1.3, 1.0], vertical_alignment="bottom")
    with col_cat_header:
        st.markdown("""
        <div style="margin-bottom: 6px;">
            <div style="font-size: 0.72rem; font-weight: 700; color: #64748B; letter-spacing: 0.08em; text-transform: uppercase;">Catalogue</div>
            <h2 style="font-family: var(--font-helvetica-bold); font-size: 1.25rem; font-weight: 700; color: #111827; margin: 2px 0 0 0;">Documents by category</h2>
        </div>
        """, unsafe_allow_html=True)
    with col_cat_search:
        admin_filter = st.text_input(
            "Filter documents",
            placeholder="Filter by name or year (e.g. 2082)",
            key="admin_search_input",
            label_visibility="collapsed"
        ).strip().lower()

    filter_words = admin_filter.split() if admin_filter else []

    # Build metadata for all files in File_System
    all_metadata = [get_file_metadata(f, sources_summary, df=df) for f in all_disk_files]
    live_table_for_delete = get_live_table()

    def doc_matches_filter(doc, words, cat_title=""):
        if not words:
            return True
        name_clean = doc["filename"].replace("_", " ").replace("-", " ")
        searchable = f"{doc['filename']} {name_clean} {doc['years_str']} {doc['category']} {cat_title}".lower()
        return all(w in searchable for w in words)

    total_matched_docs = 0
    if filter_words:
        for m in all_metadata:
            c_title = next((f"{c['title_en']} {c['title_np']}" for c in CATEGORY_SECTIONS if c["id"] == m["category"]), "")
            if doc_matches_filter(m, filter_words, c_title):
                total_matched_docs += 1
        if total_matched_docs == 0:
            st.info(f"🔍 No documents found matching '{admin_filter}'. Try searching by year (e.g. 2082), category, or keyword.")
        else:
            st.caption(f"Found **{total_matched_docs}** matching document(s) for '**{admin_filter}**':")

    st.markdown("<div style='height: 10px;'></div>", unsafe_allow_html=True)

    for cat in CATEGORY_SECTIONS:
        cat_docs = [m for m in all_metadata if m["category"] == cat["id"]]
        if filter_words:
            cat_title_full = f"{cat['title_en']} {cat['title_np']}"
            cat_docs = [m for m in cat_docs if doc_matches_filter(m, filter_words, cat_title_full)]

        cat_docs.sort(key=lambda m: (m["years_str"], m["filename"]), reverse=True)

        is_expanded = bool(filter_words and len(cat_docs) > 0)
        exp_label = f"**{cat['title_en']}**  \n{cat['title_np']}  •  {len(cat_docs)} docs"
        
        with st.expander(exp_label, icon=f":material/{cat['icon']}:", expanded=is_expanded):
            st.markdown(f"<div style='color: #64748B; font-size: 0.84rem; margin-bottom: 12px;'>{cat['description']}</div>", unsafe_allow_html=True)
            
            if not cat_docs:
                st.info("No documents currently in this category.")
                continue

            # Table Header
            col_h1, col_h2, col_h3, col_h4, col_h5 = st.columns([3.8, 1.2, 1.3, 1.4, 1.1], vertical_alignment="center")
            with col_h1: st.caption("**DOCUMENT NAME**")
            with col_h2: st.caption("**FILE SIZE**")
            with col_h3: st.caption("**CHUNKS**")
            with col_h4: st.caption("**VIEW PDF**")
            with col_h5: st.caption("**ACTION**")

            st.markdown("<div style='border-bottom: 1px solid #F1F5F9; margin-bottom: 6px;'></div>", unsafe_allow_html=True)

            for doc in cat_docs:
                fname = doc["filename"]
                safe_name = urllib.parse.quote(fname)
                c1, c2, c3, c4, c5 = st.columns([3.8, 1.2, 1.3, 1.4, 1.1], vertical_alignment="center")
                
                with c1:
                    st.markdown(f"""
                    <div style="display: flex; align-items: center; gap: 8px;">
                        <svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke-width="1.8" stroke="#059669" style="width: 17px; height: 17px; flex-shrink: 0;">
                            <path stroke-linecap="round" stroke-linejoin="round" d="M19.5 14.25v-2.625a3.375 3.375 0 0 0-3.375-3.375h-1.5A1.125 1.125 0 0 1 13.5 7.125v-1.5a3.375 3.375 0 0 0-3.375-3.375H8.25m0 12.75h7.5m-7.5 3H12M10.5 2.25H5.625c-.621 0-1.125.504-1.125 1.125v17.25c0 .621.504 1.125 1.125 1.125h12.75c.621 0 1.125-.504 1.125-1.125V11.25a9 9 0 0 0-9-9Z" />
                        </svg>
                        <span style="font-weight: 600; color: #1E293B; font-size: 0.88rem; word-break: break-word;">{fname}</span>
                    </div>
                    """, unsafe_allow_html=True)
                with c2:
                    st.markdown(f"<span class='admin-badge-size'>{doc['size_mb']:.2f} MB</span>", unsafe_allow_html=True)
                with c3:
                    if doc['chunk_count'] > 0:
                        st.markdown(f"<span class='admin-badge-chunks'>{doc['chunk_count']:,} chunks</span>", unsafe_allow_html=True)
                    else:
                        st.markdown("<span style='color: #94A3B8; font-size: 0.80rem; font-style: italic;'>Not indexed</span>", unsafe_allow_html=True)
                with c4:
                    st.link_button("View PDF ↗", f"/app/static/{safe_name}", use_container_width=True)
                with c5:
                    if st.button("Delete", key=f"del_btn_{fname}", help=f"Delete '{fname}' from system and database", type="secondary", use_container_width=True):
                        success = delete_document(fname, live_table=live_table_for_delete)
                        if success:
                            st.toast(f"Removed '{fname}' from system and database!")
                            time.sleep(0.6)
                            st.rerun()

    render_question_log()


def render_question_log():
    """Admin: questions people asked, with the ones that need attention first."""
    st.markdown("<div style='height: 24px;'></div>", unsafe_allow_html=True)
    st.markdown("""
    <div style="margin-bottom: 6px;">
        <div style="font-size: 0.72rem; font-weight: 700; color: #64748B; letter-spacing: 0.08em; text-transform: uppercase;">Usage</div>
        <h2 style="font-family: var(--font-helvetica-bold); font-size: 1.25rem; font-weight: 700; color: #111827; margin: 2px 0 0 0;">Question log</h2>
    </div>
    """, unsafe_allow_html=True)

    # Where questions are saved, and why the Google Sheet is not used if it is not
    connected, status_msg = sheet_status()
    col_status, col_test = st.columns([0.75, 0.25], vertical_alignment="center")
    with col_status:
        if connected:
            st.success("Questions are saved to the Google Sheet.")
        else:
            st.warning(f"Questions are saved to a local file ({LOCAL_LOG}), not the Google Sheet. "
                       f"Reason: {status_msg}")
    with col_test:
        if st.button("Test connection", key="test_sheet_btn", width="stretch"):
            ok, msg = test_sheet_connection()
            (st.success if ok else st.error)(msg)

    rows = questions_with_feedback(read_log())
    st.caption("Questions marked for review: not found, 👎, error, or a clarification card.")
    if not rows:
        st.info("No questions recorded yet.")
        return

    review = [r for r in rows if r["needs_review"]]
    c1, c2, c3 = st.columns(3)
    c1.metric("Questions asked", len(rows))
    c2.metric("Need review", len(review))
    c3.metric("👎 feedback", sum(1 for r in rows if r.get("feedback") == "👎"))

    view_cols = ["timestamp", "question", "status", "feedback", "pages", "answer_preview"]
    st.markdown("**Needs review**")
    if review:
        st.dataframe([{c: r.get(c, "") for c in view_cols} for r in review], width="stretch", hide_index=True)
    else:
        st.success("Nothing to review: every recorded question was answered and none got 👎.")

    with st.expander(f"All questions ({len(rows)})"):
        st.dataframe([{c: r.get(c, "") for c in view_cols} for r in rows], width="stretch", hide_index=True)

    import csv, io
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=view_cols + ["model", "latency_s", "scope", "id"], extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    st.download_button("Download question log (CSV)", buf.getvalue().encode("utf-8-sig"),
                       file_name="question_log.csv", mime="text/csv")


# ==========================================
# 6. STREAMLIT MULTI-PAGE NAVIGATION ROUTER
# ==========================================
assistant_page = st.Page(
    render_assistant_page,
    title="Regulatory Assistant",
    icon=":material/chat:",
    default=True
)

admin_page = st.Page(
    render_admin_page,
    title="Document Management",
    icon=":material/folder:",
    url_path="admin"
)

pg = st.navigation([assistant_page, admin_page], position="hidden")
pg.run()

