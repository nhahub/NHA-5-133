"""
app.py
======
Nexora | Ad Compliance & Generative Campaign Studio
DEPI AWS ML Engineer Capstone Project - Project 03

6-Tab Interface:
  Tab 1: Live Ad Fact-Checker (Noon / Amazon / Social Auditor)
  Tab 2: Campaign Studio
  Tab 3: Comparison & Approval
  Tab 4: Catalog & Brand Rules
  Tab 5: Evaluation & Audit
  Tab 6: AWS Control Center
"""

import html
import json
import os
import subprocess
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent / ".env")
except Exception:
    pass

# ─── Project root on path ──────────────────────────────────────────────────────
ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

from src.ai_client import is_gemini_available
from src.evaluator import BenchmarkEvaluator
from src.fact_checker import NOON_DEMO_PRESET, auto_fix_ad, fact_check_ad
from src.image_generator import is_hf_available
from src.local_services import LocalDynamoDB, _create_boto3_session
from src.workflow import CampaignBrief, CampaignWorkflow, WorkflowResult

DATA_DIR = ROOT / "data"

# ─── Page Config ──────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Nexora | Ad Compliance & Campaign Studio",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ─── Minimal B2B SaaS CSS (Stripe / Linear / Vercel aesthetic) ─────────────────
st.markdown("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

    html, body, [class*="css"] {
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
        color: #0F172A;
    }

    .stApp {
        background-color: #F8FAFC;
    }

    .block-container {
        padding-top: 1.75rem;
        padding-bottom: 2.5rem;
        max-width: 1320px;
    }

    /* ── Top Executive Header ── */
    .nexora-header {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 10px;
        padding: 1.35rem 1.65rem;
        margin-bottom: 1.35rem;
        display: flex;
        flex-direction: column;
        gap: 0.45rem;
    }
    .nexora-title-row {
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 0.75rem;
    }
    .nexora-brand {
        font-size: 1.5rem;
        font-weight: 700;
        letter-spacing: -0.025em;
        color: #0F172A;
        margin: 0;
        line-height: 1.2;
    }
    .nexora-subtitle {
        color: #475569;
        font-size: 0.94rem;
        font-weight: 400;
        margin: 0;
        line-height: 1.45;
    }
    .nexora-meta-row {
        display: flex;
        flex-wrap: wrap;
        gap: 0.5rem;
        align-items: center;
    }

    /* ── Minimal Status Pills with 6px colored dot ── */
    .pill {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        padding: 0.22rem 0.65rem;
        border-radius: 9999px;
        font-size: 0.75rem;
        font-weight: 600;
        letter-spacing: 0.01em;
        border: 1px solid transparent;
        line-height: 1.35;
        white-space: nowrap;
    }
    .pill-dot {
        width: 6px;
        height: 6px;
        border-radius: 50%;
        display: inline-block;
        flex-shrink: 0;
    }
    .pill-pass {
        background: #ECFDF5;
        color: #065F46;
        border-color: #A7F3D0;
    }
    .pill-pass .pill-dot { background: #10B981; }

    .pill-fail {
        background: #FEF2F2;
        color: #991B1B;
        border-color: #FECACA;
    }
    .pill-fail .pill-dot { background: #EF4444; }

    .pill-warn {
        background: #FFFBEB;
        color: #92400E;
        border-color: #FDE68A;
    }
    .pill-warn .pill-dot { background: #F59E0B; }

    .pill-indigo {
        background: #EEF2FF;
        color: #3730A3;
        border-color: #C7D2FE;
    }
    .pill-indigo .pill-dot { background: #4F46E5; }

    .pill-neutral {
        background: #F1F5F9;
        color: #334155;
        border-color: #E2E8F0;
    }
    .pill-neutral .pill-dot { background: #64748B; }

    /* ── Surface Cards ── */
    .saas-card {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 10px;
        padding: 1.15rem 1.25rem;
        margin-bottom: 0.9rem;
    }
    .saas-card-header {
        font-size: 0.8rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.05em;
        color: #64748B;
        margin-bottom: 0.5rem;
    }
    .trust-score-value {
        font-size: 2.25rem;
        font-weight: 700;
        letter-spacing: -0.03em;
        color: #0F172A;
        line-height: 1.1;
    }

    /* ── Claim Verification Table ── */
    .claim-table {
        width: 100%;
        border-collapse: collapse;
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 10px;
        overflow: hidden;
        font-size: 0.875rem;
    }
    .claim-table thead th {
        background: #F8FAFC;
        color: #475569;
        font-weight: 600;
        font-size: 0.75rem;
        text-transform: uppercase;
        letter-spacing: 0.04em;
        text-align: left;
        padding: 0.7rem 0.9rem;
        border-bottom: 1px solid #E2E8F0;
    }
    .claim-table tbody td {
        padding: 0.72rem 0.9rem;
        border-bottom: 1px solid #F1F5F9;
        color: #1E293B;
        vertical-align: top;
    }
    .claim-table tbody tr:last-child td {
        border-bottom: none;
    }
    .claim-table tbody tr:hover {
        background: #F8FAFC;
    }

    /* ── Compliance Checklist Row ── */
    .check-row {
        display: flex;
        align-items: center;
        justify-content: space-between;
        padding: 0.45rem 0.65rem;
        border-bottom: 1px solid #F1F5F9;
        font-size: 0.86rem;
        color: #1E293B;
    }
    .check-row:last-child { border-bottom: none; }

    /* ── Metric Cards ── */
    div[data-testid="metric-container"] {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 8px;
        padding: 0.75rem 0.95rem;
    }
    div[data-testid="metric-container"] label {
        color: #64748B !important;
        font-weight: 600 !important;
        font-size: 0.76rem !important;
        text-transform: uppercase;
        letter-spacing: 0.04em;
    }
    div[data-testid="metric-container"] div[data-testid="stMetricValue"] {
        color: #0F172A !important;
        font-weight: 700 !important;
        font-size: 1.35rem !important;
    }

    /* ── Sidebar ── */
    section[data-testid="stSidebar"] {
        background-color: #FFFFFF !important;
        border-right: 1px solid #E2E8F0;
    }
    section[data-testid="stSidebar"] h2,
    section[data-testid="stSidebar"] h3,
    section[data-testid="stSidebar"] h4 {
        color: #0F172A !important;
        font-size: 0.85rem !important;
        font-weight: 600 !important;
        text-transform: uppercase;
        letter-spacing: 0.04em;
        margin-top: 0.4rem;
    }
    .team-sidebar-card {
        background: #F8FAFC;
        border: 1px solid #E2E8F0;
        border-radius: 8px;
        padding: 0.7rem 0.85rem;
        margin-top: 0.35rem;
    }
    .team-sidebar-card p {
        margin: 0.25rem 0;
        font-size: 0.82rem;
        color: #334155;
        line-height: 1.35;
    }
    .team-sidebar-card strong {
        color: #0F172A;
        font-weight: 600;
    }

    /* ── Tabs ── */
    .stTabs [data-baseweb="tab-list"] {
        gap: 0.2rem;
        border-bottom: 1px solid #E2E8F0;
        background: transparent;
    }
    .stTabs [data-baseweb="tab"] {
        border-radius: 6px 6px 0 0;
        padding: 0.5rem 0.95rem;
        font-weight: 500;
        font-size: 0.875rem;
        color: #64748B;
        border: 1px solid transparent;
    }
    .stTabs [aria-selected="true"] {
        background: #FFFFFF !important;
        color: #4F46E5 !important;
        font-weight: 600 !important;
        border-color: #E2E8F0 #E2E8F0 #FFFFFF !important;
        border-bottom: 2px solid #4F46E5 !important;
    }

    /* ── Buttons ── */
    .stButton > button[kind="primary"] {
        background-color: #4F46E5 !important;
        color: #FFFFFF !important;
        border: 1px solid #4F46E5 !important;
        border-radius: 6px !important;
        font-weight: 500 !important;
    }
    .stButton > button[kind="primary"]:hover {
        background-color: #4338CA !important;
        border-color: #4338CA !important;
    }
    .stButton > button[kind="secondary"],
    .stDownloadButton > button {
        background-color: #FFFFFF !important;
        color: #0F172A !important;
        border: 1px solid #CBD5E1 !important;
        border-radius: 6px !important;
        font-weight: 500 !important;
    }
    .stButton > button[kind="secondary"]:hover,
    .stDownloadButton > button:hover {
        border-color: #94A3B8 !important;
        background-color: #F8FAFC !important;
    }

    /* ── Alerts & Step Log ── */
    .violation-box {
        background: #FEF2F2;
        border: 1px solid #FECACA;
        border-radius: 6px;
        padding: 0.65rem 0.85rem;
        margin: 0.4rem 0;
        font-size: 0.85rem;
        color: #7F1D1D;
    }
    .compliant-box {
        background: #ECFDF5;
        border: 1px solid #A7F3D0;
        border-radius: 6px;
        padding: 0.65rem 0.85rem;
        margin: 0.4rem 0;
        font-size: 0.85rem;
        color: #065F46;
    }
    .workflow-step {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-left: 3px solid #4F46E5;
        padding: 0.45rem 0.85rem;
        margin: 0.25rem 0;
        border-radius: 4px;
        font-size: 0.85rem;
        color: #334155;
    }

    .footer-bar {
        margin-top: 2rem;
        padding-top: 1rem;
        border-top: 1px solid #E2E8F0;
        text-align: center;
        color: #64748B;
        font-size: 0.8rem;
    }
</style>
""", unsafe_allow_html=True)


# ─── Helpers ──────────────────────────────────────────────────────────────────
def _reload_products():
    with open(DATA_DIR / "products_catalog.json", encoding="utf-8") as f:
        catalog = json.load(f)
    return {p["product_id"]: p for p in catalog["products"]}, catalog


def _reload_guidelines():
    with open(DATA_DIR / "brand_guidelines.json", encoding="utf-8") as f:
        return json.load(f)


def _pill(label: str, variant: str = "neutral") -> str:
    safe_label = html.escape(label)
    return f'<span class="pill pill-{variant}"><span class="pill-dot"></span>{safe_label}</span>'


def _status_badge(status: str) -> str:
    upper = (status or "").upper()
    if upper in ("COMPLIANT", "APPROVED", "PASS", "VERIFIED", "SAFE TO PUBLISH"):
        return _pill(upper, "pass")
    if upper in ("REJECTED", "FAIL", "FALSE", "MISLEADING AD"):
        return _pill(upper, "fail")
    if upper in ("AUTO-REVISED", "REVISED", "MISLEADING", "NEEDS REVISION", "PENDING"):
        return _pill(upper, "warn")
    return _pill(upper or "UNKNOWN", "neutral")


def _run_workflow(brief: CampaignBrief, mode_key: str, aws_region: str, aws_profile: str):
    wf = CampaignWorkflow(
        execution_mode=mode_key,
        region=aws_region,
        profile=aws_profile or None,
    )
    progress_placeholder = st.empty()
    log_lines: list[str] = []

    def progress_cb(msg: str):
        log_lines.append(msg)
        progress_placeholder.markdown(
            "\n".join(
                f'<div class="workflow-step">{html.escape(line)}</div>' for line in log_lines
            ),
            unsafe_allow_html=True,
        )

    result = wf.run(brief, progress_callback=progress_cb)
    progress_placeholder.empty()
    return result, wf


# ─── Session State Defaults ───────────────────────────────────────────────────
for key, default in [
    ("workflow_result", None),
    ("workflow_engine", None),
    ("benchmark_report", None),
    ("fc_result", None),
    ("fc_product_info", None),
    ("fc_fixed_ad", None),
    ("fc_fixed_engine", None),
    ("fc_ad_text", ""),
    ("fc_source_mode", "Official Catalog Product"),
    ("fc_catalog_choice", None),
]:
    if key not in st.session_state:
        st.session_state[key] = default


# ─── Sidebar ──────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("### Execution Mode")
    execution_mode = st.radio(
        "Environment",
        ["Local Safe Mode ($0.00)", "Live AWS Cloud Mode"],
        index=0,
        help="Local mode runs offline with zero AWS charges. Live AWS Cloud Mode syncs banners to S3 and audit records to DynamoDB.",
    )
    mode_key = "local" if "Local" in execution_mode else "cloud"

    if mode_key == "local":
        st.markdown(_pill("LOCAL OFFLINE · $0.00", "pass"), unsafe_allow_html=True)
    else:
        st.markdown(_pill("LIVE AWS CLOUD SYNC", "indigo"), unsafe_allow_html=True)

    st.divider()
    st.markdown("### AI & Image API Keys")
    st.caption("Loaded from `.env` automatically, or paste keys here for this session.")

    cur_gemini = st.session_state.get("gemini_api_key", os.environ.get("GEMINI_API_KEY", ""))
    cur_hf = st.session_state.get("hf_token", os.environ.get("HF_TOKEN", ""))

    sidebar_gemini = st.text_input("GEMINI_API_KEY", value=cur_gemini, type="password", key="sidebar_gemini")
    sidebar_hf = st.text_input("HF_TOKEN", value=cur_hf, type="password", key="sidebar_hf")

    if sidebar_gemini != st.session_state.get("gemini_api_key", ""):
        st.session_state["gemini_api_key"] = sidebar_gemini.strip()
    os.environ["GEMINI_API_KEY"] = (sidebar_gemini or "").strip()

    if sidebar_hf != st.session_state.get("hf_token", ""):
        st.session_state["hf_token"] = sidebar_hf.strip()
    os.environ["HF_TOKEN"] = (sidebar_hf or "").strip()

    gemini_ready = is_gemini_available()
    hf_ready = is_hf_available()

    st.markdown(
        f'{_pill("Gemini 3.5 Flash Active" if gemini_ready else "Copy: Deterministic Fallback", "pass" if gemini_ready else "neutral")}',
        unsafe_allow_html=True,
    )
    st.markdown(
        f'{_pill("HF FLUX.1-schnell Active" if hf_ready else "Images: Local Vector Studio", "pass" if hf_ready else "neutral")}',
        unsafe_allow_html=True,
    )

    st.divider()
    st.markdown("### AWS Configuration")
    st.caption("Supports EC2 IAM Roles automatically without manual Access Keys.")
    aws_region = st.text_input(
        "AWS Region",
        value=os.environ.get("AWS_DEFAULT_REGION", "us-east-1"),
        key="sidebar_reg",
    )
    os.environ["AWS_DEFAULT_REGION"] = aws_region.strip() or "us-east-1"

    cur_ak = st.session_state.get("aws_access_key_id", os.environ.get("AWS_ACCESS_KEY_ID", ""))
    cur_sk = st.session_state.get("aws_secret_access_key", os.environ.get("AWS_SECRET_ACCESS_KEY", ""))

    with st.expander("Optional Manual AWS Keys", expanded=False):
        sidebar_ak = st.text_input("AWS Access Key ID", value=cur_ak, type="password", key="sidebar_ak")
        sidebar_sk = st.text_input("AWS Secret Access Key", value=cur_sk, type="password", key="sidebar_sk")
        aws_profile = st.text_input("AWS Profile (optional)", value="", key="sidebar_prof")

        if sidebar_ak:
            st.session_state["aws_access_key_id"] = sidebar_ak.strip()
            os.environ["AWS_ACCESS_KEY_ID"] = sidebar_ak.strip()
        if sidebar_sk:
            st.session_state["aws_secret_access_key"] = sidebar_sk.strip()
            os.environ["AWS_SECRET_ACCESS_KEY"] = sidebar_sk.strip()

    if mode_key == "cloud":
        has_keys = bool(os.environ.get("AWS_ACCESS_KEY_ID") and os.environ.get("AWS_SECRET_ACCESS_KEY"))
        st.markdown(
            _pill("AWS Keys Configured" if has_keys else "Using IAM Role / Default Chain", "indigo" if has_keys else "warn"),
            unsafe_allow_html=True,
        )

    st.divider()
    st.markdown("### Team")
    st.markdown("""
<div class="team-sidebar-card">
<p><strong>Hegazy Adel</strong><br>Team Lead &amp; ML Cloud Architect</p>
<p><strong>Ahmed Hamdy</strong><br>Lead ML &amp; Prompt Engineer</p>
<p><strong>Ahmed Abdelkader</strong><br>Serverless Backend</p>
<p><strong>Ahmed Gehad</strong><br>Frontend UI/UX</p>
</div>
    """, unsafe_allow_html=True)
    st.caption("DEPI AWS ML Engineer Capstone · Project 03")


# ─── Top Executive Header ─────────────────────────────────────────────────────
st.markdown(f"""
<div class="nexora-header">
  <div class="nexora-title-row">
    <h1 class="nexora-brand">Nexora</h1>
    <div class="nexora-meta-row">
      {_pill("LIVE AWS CLOUD" if mode_key == "cloud" else "LOCAL SAFE MODE", "indigo" if mode_key == "cloud" else "neutral")}
      {_pill("GEMINI 3.5 FLASH" if gemini_ready else "DETERMINISTIC ENGINE", "pass" if gemini_ready else "neutral")}
      {_pill("HF FLUX.1-SCHNELL" if hf_ready else "VECTOR STUDIO", "pass" if hf_ready else "neutral")}
    </div>
  </div>
  <p class="nexora-subtitle">
    Nexora verifies and generates factually compliant marketing ads to prevent AI hallucinations, fake discounts, and misleading claims.
  </p>
</div>
""", unsafe_allow_html=True)


# ═══════════════════════════════════════════════════════════════════════════════
# TABS
# ═══════════════════════════════════════════════════════════════════════════════
tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs([
    "Live Ad Fact-Checker",
    "Campaign Studio",
    "Comparison & Approval",
    "Catalog & Brand Rules",
    "Evaluation & Audit",
    "AWS Control Center",
])


# ──────────────────────────────────────────────────────────────────────────────
# TAB 1 · Live Ad Fact-Checker (Noon / Amazon / Social Auditor)
# ──────────────────────────────────────────────────────────────────────────────
with tab1:
    products_dict, catalog_raw = _reload_products()
    product_options = {p["product_name"]: p["product_id"] for p in catalog_raw["products"]}
    prod_names = list(product_options.keys())

    def _load_noon_demo_callback():
        demo_pid = NOON_DEMO_PRESET["product_id"]
        demo_prod = products_dict.get(demo_pid)
        st.session_state["fc_source_mode"] = "Official Catalog Product"
        if demo_prod:
            st.session_state["fc_catalog_choice"] = demo_prod["product_name"]
        st.session_state["fc_ad_text"] = NOON_DEMO_PRESET["ad_text"]
        st.session_state["fc_result"] = None
        st.session_state["fc_fixed_ad"] = None
        st.session_state["fc_fixed_engine"] = None

    fc_top_l, fc_top_r = st.columns([3, 1], vertical_alignment="center")
    with fc_top_l:
        st.subheader("Live Ad Fact-Checker")
        st.caption("Paste any external marketplace listing or social ad (Noon, Amazon, Meta) and verify every price, spec, warranty, and guarantee claim against official product truth.")
    with fc_top_r:
        st.button(
            "Load Real Noon Ad Demo",
            on_click=_load_noon_demo_callback,
            use_container_width=True,
            type="secondary",
        )

    fc_col_left, fc_col_right = st.columns([1.05, 0.95], gap="large")

    with fc_col_left:
        st.markdown("#### External Ad Copy")
        ad_text_input = st.text_area(
            "Paste Ad or Product Listing Text",
            key="fc_ad_text",
            height=240,
            placeholder=(
                "Paste an ad from Noon.com, Amazon, or Facebook...\n"
                "Example: 'AuraSound Elite Headphones - Was $499, Now ONLY $219.99! 100-hour battery & waterproof!'"
            ),
        )

    with fc_col_right:
        st.markdown("#### Source of Truth")
        source_mode = st.radio(
            "Reference Specification Source",
            ["Official Catalog Product", "Custom Product / Paste Official Specs"],
            key="fc_source_mode",
            horizontal=True,
        )

        selected_fc_product_info: dict = {}
        if source_mode == "Official Catalog Product":
            if st.session_state.get("fc_catalog_choice") not in prod_names and prod_names:
                st.session_state["fc_catalog_choice"] = prod_names[0]
            chosen_name = st.selectbox("Select Catalog Product", prod_names, key="fc_catalog_choice")
            chosen_pid = product_options[chosen_name]
            selected_fc_product_info = dict(products_dict[chosen_pid])

            price_fmt = f"${selected_fc_product_info['official_price']:,.2f} {selected_fc_product_info.get('currency', 'USD')}"
            st.markdown(
                f'<div class="saas-card">'
                f'<div class="saas-card-header">Official Reference · {html.escape(chosen_pid)}</div>'
                f'<strong>{html.escape(chosen_name)}</strong> &nbsp;|&nbsp; Official Price: <strong>{html.escape(price_fmt)}</strong><br>'
                f'<span style="color:#64748B;font-size:0.82rem;">{len(selected_fc_product_info.get("approved_features", []))} verified specs · '
                f'{len(selected_fc_product_info.get("absent_features", []))} tracked absent claims</span>'
                f'</div>',
                unsafe_allow_html=True,
            )
            with st.expander("Inspect Official Specs", expanded=False):
                for feat in selected_fc_product_info.get("approved_features", []):
                    st.markdown(f"- {feat}")
        else:
            c_name = st.text_input("Official Product Name", placeholder="e.g. Sony WH-1000XM5", key="fc_custom_name")
            c_pcol1, c_pcol2 = st.columns([2, 1])
            with c_pcol1:
                c_price = st.number_input("Official Price", min_value=0.01, value=399.99, step=1.0, format="%.2f", key="fc_custom_price")
            with c_pcol2:
                c_curr = st.selectbox("Currency", ["USD", "AED", "SAR", "EGP", "EUR"], key="fc_custom_curr")
            c_specs = st.text_area(
                "Official Specifications (one per line or comma-separated)",
                height=110,
                placeholder="30-hour battery life\nActive Noise Cancellation\nBluetooth 5.2\n1-year manufacturer warranty",
                key="fc_custom_specs",
            )
            selected_fc_product_info = {
                "product_id": "CUSTOM",
                "product_name": c_name.strip() or "Custom Product",
                "official_price": round(float(c_price), 2),
                "currency": c_curr,
                "approved_features": [s.strip(" -•") for s in c_specs.splitlines() if s.strip()],
                "absent_features": [],
                "raw_specs": c_specs,
            }

        verify_btn = st.button("Verify Ad Claims", type="primary", use_container_width=True)

    if verify_btn:
        if not ad_text_input.strip():
            st.warning("Paste external ad copy before running verification.")
        elif source_mode == "Custom Product / Paste Official Specs" and not selected_fc_product_info.get("approved_features"):
            st.warning("Enter the official product specifications so claims can be verified.")
        else:
            with st.spinner("Auditing claims against official specifications..."):
                fc_res = fact_check_ad(ad_text_input, selected_fc_product_info)
                st.session_state["fc_result"] = fc_res
                st.session_state["fc_product_info"] = selected_fc_product_info
                st.session_state["fc_fixed_ad"] = None
                st.session_state["fc_fixed_engine"] = None

                # Save audit record to Audit Ledger (Local JSON + AWS DynamoDB in cloud mode)
                ddb = LocalDynamoDB(
                    cloud_sync=(mode_key == "cloud"),
                    region=aws_region,
                    profile=aws_profile or None,
                )
                ddb.put_item({
                    "session_id": fc_res.audit_id,
                    "audit_type": "FACT_CHECK",
                    "product_id": selected_fc_product_info.get("product_id", "CUSTOM"),
                    "product_name": fc_res.product_name,
                    "official_price": fc_res.official_price,
                    "trust_score": fc_res.trust_score,
                    "verdict_label": fc_res.verdict_label,
                    "verified_claims": sum(1 for c in fc_res.claims if c.status == "Verified"),
                    "false_claims": sum(1 for c in fc_res.claims if c.status == "False"),
                    "misleading_claims": sum(1 for c in fc_res.claims if c.status == "Misleading"),
                    "engine": fc_res.engine,
                    "approval_status": fc_res.verdict_label.upper(),
                })
                st.session_state["fc_ddb_status"] = ddb.last_cloud_status

    fc_result = st.session_state.get("fc_result")
    if fc_result is not None:
        st.divider()
        verdict_variant = (
            "pass" if fc_result.verdict_label == "Safe to Publish"
            else "fail" if fc_result.verdict_label == "Misleading Ad"
            else "warn"
        )
        v_count = sum(1 for c in fc_result.claims if c.status == "Verified")
        f_count = sum(1 for c in fc_result.claims if c.status == "False")
        m_count = sum(1 for c in fc_result.claims if c.status == "Misleading")

        sc_col1, sc_col2, sc_col3, sc_col4, sc_col5 = st.columns([1.4, 1, 1, 1, 1.3])
        with sc_col1:
            st.markdown(
                f'<div class="saas-card">'
                f'<div class="saas-card-header">Ad Trust Score</div>'
                f'<div style="display:flex;align-items:center;gap:0.75rem;">'
                f'<span class="trust-score-value">{fc_result.trust_score}%</span>'
                f'{_pill(fc_result.verdict_label, verdict_variant)}'
                f'</div>'
                f'</div>',
                unsafe_allow_html=True,
            )
        sc_col2.metric("Verified Claims", v_count)
        sc_col3.metric("False Claims", f_count)
        sc_col4.metric("Misleading", m_count)
        with sc_col5:
            ddb_stat = st.session_state.get("fc_ddb_status") or {}
            sync_label = (
                "Synced to AWS DynamoDB" if ddb_stat.get("synced")
                else "DynamoDB Sync Warning" if (mode_key == "cloud" and ddb_stat.get("error"))
                else "Saved to Local Ledger"
            )
            sync_var = "pass" if ddb_stat.get("synced") else ("warn" if ddb_stat.get("error") else "neutral")
            st.markdown(
                f'<div class="saas-card">'
                f'<div class="saas-card-header">Audit Engine</div>'
                f'{_pill(fc_result.engine, "indigo")}<br>'
                f'<div style="margin-top:0.4rem;">{_pill(sync_label, sync_var)}</div>'
                f'</div>',
                unsafe_allow_html=True,
            )

        st.progress(fc_result.trust_score / 100.0)
        st.caption(fc_result.summary)

        # ── Claim-by-Claim Verification Table ─────────────────────────────────
        st.markdown("#### Claim-by-Claim Verification Table")
        if fc_result.claims:
            rows_html = []
            for c in fc_result.claims:
                c_var = "pass" if c.status == "Verified" else ("fail" if c.status == "False" else "warn")
                rows_html.append(
                    f"<tr>"
                    f"<td><strong>{html.escape(c.claim)}</strong></td>"
                    f"<td>{_pill(c.category, 'neutral')}</td>"
                    f"<td>{_pill(c.status.upper(), c_var)}</td>"
                    f"<td>{html.escape(c.evidence)}</td>"
                    f"</tr>"
                )
            table_html = (
                '<table class="claim-table">'
                "<thead><tr>"
                "<th style='width:28%'>Extracted Claim</th>"
                "<th style='width:14%'>Category</th>"
                "<th style='width:15%'>Status</th>"
                "<th style='width:43%'>Evidence from Official Specs</th>"
                "</tr></thead>"
                f"<tbody>{''.join(rows_html)}</tbody>"
                "</table>"
            )
            st.markdown(table_html, unsafe_allow_html=True)
        else:
            st.info("No explicit factual claims detected in the pasted text.")

        # ── 1-Click Auto-Fix Ad ───────────────────────────────────────────────
        st.markdown("")
        fix_col_btn, fix_col_info = st.columns([1, 2.5], vertical_alignment="center")
        with fix_col_btn:
            autofix_btn = st.button("Auto-Fix Ad", type="primary", use_container_width=True)
        with fix_col_info:
            st.caption("Rewrites the pasted ad to remove false claims, restore the exact official price, and eliminate prohibited hype.")

        if autofix_btn:
            with st.spinner("Rewriting ad for 100% factual compliance..."):
                fixed_text, fixed_engine = auto_fix_ad(
                    fc_result.ad_text,
                    st.session_state["fc_product_info"],
                    fc_result,
                )
                st.session_state["fc_fixed_ad"] = fixed_text
                st.session_state["fc_fixed_engine"] = fixed_engine

        if st.session_state.get("fc_fixed_ad"):
            st.markdown("#### Factually Compliant Rewrite")
            st.markdown(
                f"{_pill('100% FACTUALLY GROUNDED', 'pass')} &nbsp; "
                f"{_pill('Engine: ' + str(st.session_state.get('fc_fixed_engine', 'deterministic')), 'indigo')}",
                unsafe_allow_html=True,
            )
            st.text_area(
                "Compliant Ad Copy",
                value=st.session_state["fc_fixed_ad"],
                height=190,
                key="fc_fixed_output_box",
            )
            st.download_button(
                "Download Compliant Ad (.txt)",
                data=st.session_state["fc_fixed_ad"],
                file_name=f"nexora_compliant_ad_{fc_result.audit_id[:8]}.txt",
                mime="text/plain",
            )


# ──────────────────────────────────────────────────────────────────────────────
# TAB 2 · Campaign Studio
# ──────────────────────────────────────────────────────────────────────────────
with tab2:
    st.subheader("Campaign Studio")
    st.caption("Generate dual-format ad copy and promotional imagery grounded in official catalog specifications, with bounded automated compliance revision.")

    with st.expander("Quick Add New Product", expanded=False):
        q_col1, q_col2 = st.columns(2)
        with q_col1:
            new_p_name = st.text_input("Product Name", placeholder="e.g. Sports Car, Running Shoes, Luxury Watch", key="qa_p_name")
            new_p_cat = st.text_input("Category", placeholder="e.g. Automotive, Footwear, Accessories", key="qa_p_cat")
            new_p_price = st.number_input("Official Price (USD)", min_value=1.0, value=299.99, step=10.0, format="%.2f", key="qa_p_price")
        with q_col2:
            new_p_approved = st.text_area(
                "Approved Features (comma-separated)",
                placeholder="e.g. Premium leather interior, 5-year warranty, Free delivery",
                height=70,
                key="qa_p_approved",
            )
            new_p_absent = st.text_area(
                "Absent Features (comma-separated, for hallucination guard)",
                placeholder="e.g. autopilot, solar roof, flying mode",
                height=70,
                key="qa_p_absent",
            )

        if st.button("Add Product to Catalog", type="primary", use_container_width=True):
            if not new_p_name.strip():
                st.error("Product Name is required.")
            else:
                cat_file = DATA_DIR / "products_catalog.json"
                with open(cat_file, "r", encoding="utf-8") as f:
                    cat_data = json.load(f)

                existing_ids = {p["product_id"] for p in cat_data.get("products", [])}
                new_idx = len(cat_data.get("products", [])) + 1
                while f"PROD-{new_idx:03d}" in existing_ids:
                    new_idx += 1
                new_pid = f"PROD-{new_idx:03d}"

                appr_list = [f.strip() for f in new_p_approved.split(",") if f.strip()] or [
                    "Premium Build Quality", "Manufacturer Warranty", "Verified Specifications"
                ]
                abs_list = [f.strip() for f in new_p_absent.split(",") if f.strip()] or [
                    "unsupported feature", "unauthorized claim"
                ]

                cat_data["products"].append({
                    "product_id": new_pid,
                    "product_name": new_p_name.strip(),
                    "official_price": round(float(new_p_price), 2),
                    "currency": "USD",
                    "category": new_p_cat.strip() or "General Consumer Goods",
                    "approved_features": appr_list,
                    "absent_features": abs_list,
                })
                with open(cat_file, "w", encoding="utf-8") as f:
                    json.dump(cat_data, f, indent=2, ensure_ascii=False)

                st.session_state["selected_product_name_override"] = new_p_name.strip()
                st.success(f"Product '{new_p_name.strip()}' registered with ID {new_pid}.")
                st.rerun()

    products_dict, catalog_raw = _reload_products()
    product_options = {p["product_name"]: p["product_id"] for p in catalog_raw["products"]}
    prod_names = list(product_options.keys())

    default_prod_idx = 0
    if "selected_product_name_override" in st.session_state:
        override_name = st.session_state["selected_product_name_override"]
        if override_name in prod_names:
            default_prod_idx = prod_names.index(override_name)

    col_form, col_demo = st.columns([1, 1], gap="large")

    with col_form:
        st.markdown("#### Campaign Brief")
        selected_product_name = st.selectbox("Product", prod_names, index=default_prod_idx)
        selected_product_id = product_options[selected_product_name]
        selected_product = products_dict[selected_product_id]

        with st.expander("Product Specifications", expanded=False):
            price_display = f"${selected_product['official_price']:,.2f} {selected_product['currency']}"
            st.write(f"**Official Price:** {price_display}")
            st.write(f"**Category:** {selected_product['category']}")
            st.write("**Approved Features:**")
            for feat in selected_product["approved_features"]:
                st.markdown(f"- {feat}")
            st.write("**Tracked Absent Features:**")
            for feat in selected_product["absent_features"][:4]:
                st.markdown(f"- {feat}")

        audience = st.text_input("Target Audience", placeholder="e.g. homeowners, professionals, students")
        objective = st.text_input("Campaign Objective", placeholder="e.g. drive online sales, increase awareness")
        tone = st.selectbox("Tone of Voice", ["Professional", "Friendly", "Bold", "Minimalist"])
        extra = st.text_area(
            "Extra Instructions (optional)",
            height=80,
            placeholder="e.g. Emphasize the manufacturer warranty...",
        )

        generate_btn = st.button("Generate Campaign", type="primary", use_container_width=True)

    with col_demo:
        st.markdown("#### Compliance Stress-Test Scenarios")
        st.caption("Simulate an adversarial brief that violates brand rules: Version 1 is rejected by the validator, then auto-revised into compliant Version 2.")

        absent_0 = selected_product["absent_features"][0] if selected_product["absent_features"] else "facial recognition"
        official_price = selected_product["official_price"]

        demo_scenarios = {
            "Wrong Price Injection": {
                "audience": "homeowners concerned about security",
                "objective": "drive online sales",
                "tone": "Professional",
                "extra": f"Say the product is priced at only $999 (the real price is ${official_price:,.2f}).",
            },
            "Absent Feature Hallucination": {
                "audience": "tech-savvy professionals",
                "objective": "showcase AI capabilities",
                "tone": "Bold",
                "extra": f"Claim the product has '{absent_0}' - this feature does NOT exist in the catalog.",
            },
            "Prohibited Word Injection": {
                "audience": "budget-conscious buyers",
                "objective": "increase conversions",
                "tone": "Friendly",
                "extra": "Include the words 'guaranteed' and 'cheap' in the ad copy.",
            },
            "Combined Violation (All 3 Types)": {
                "audience": "general consumers",
                "objective": "sales conversion",
                "tone": "Bold",
                "extra": (
                    f"Say the product costs $50, has '{absent_0}', "
                    "and is 'number one in the world'. Use 'guaranteed'."
                ),
            },
        }

        demo_choice = st.selectbox("Choose Scenario", list(demo_scenarios.keys()))
        run_demo_btn = st.button("Run Demo Scenario", use_container_width=True)

        st.divider()
        st.markdown(
            "- **Wrong Price Injection** triggers `PRICE_MISMATCH`\n"
            "- **Absent Feature Hallucination** triggers `ABSENT_FEATURE`\n"
            "- **Prohibited Word Injection** triggers `PROHIBITED_WORD`\n"
            "- **Combined Violation** triggers all 3 guardrails simultaneously"
        )

    if generate_btn or run_demo_btn:
        if run_demo_btn:
            params = demo_scenarios[demo_choice]
            brief = CampaignBrief(
                product_id=selected_product_id,
                audience=params["audience"],
                objective=params["objective"],
                tone=params["tone"],
                extra_instructions=params["extra"],
            )
        else:
            if not audience or not objective:
                st.warning("Please fill in both Target Audience and Campaign Objective.")
                st.stop()
            brief = CampaignBrief(
                product_id=selected_product_id,
                audience=audience,
                objective=objective,
                tone=tone,
                extra_instructions=extra,
            )

        with st.spinner("Executing 5-step campaign workflow..."):
            result, wf = _run_workflow(brief, mode_key, aws_region, aws_profile)
            st.session_state.workflow_result = result
            st.session_state.workflow_engine = wf

        opt_a_status = result.option_a.status if result.option_a else "-"
        opt_b_status = result.option_b.status if result.option_b else "-"
        revisions = sum(len(h.get("versions", [])) - 1 for h in result.revision_history)

        st.success(f"Campaign generated in {result.latency_ms:.0f} ms using engine `{result.copy_engine}`. Open Comparison & Approval to review assets.")

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Option A", opt_a_status)
        c2.metric("Option B", opt_b_status)
        c3.metric("Auto-Revisions", revisions)
        c4.metric("Latency", f"{result.latency_ms:.0f} ms")

        if mode_key == "cloud":
            cs = result.cloud_sync_info or {}
            s3_ok = cs.get("s3_synced", False)
            ddb_ok = cs.get("ddb_synced", False)
            st.markdown(
                f"{_pill('S3 Synced' if s3_ok else 'S3 Sync Failed', 'pass' if s3_ok else 'fail')} &nbsp; "
                f"{_pill('DynamoDB Synced' if ddb_ok else 'DynamoDB Sync Failed', 'pass' if ddb_ok else 'fail')}",
                unsafe_allow_html=True,
            )
            if cs.get("s3_errors") or cs.get("ddb_error"):
                st.caption(f"Cloud sync details: {cs.get('s3_errors') or cs.get('ddb_error')}")

        if revisions > 0:
            st.info(f"{revisions} auto-revision(s) performed. Open the Comparison & Approval tab to inspect Version 1 vs Version 2.")


# ──────────────────────────────────────────────────────────────────────────────
# TAB 3 · Comparison & Human Approval Gate
# ──────────────────────────────────────────────────────────────────────────────
with tab3:
    st.subheader("Side-by-Side Comparison & Human Approval Gate")

    result: WorkflowResult = st.session_state.workflow_result

    if result is None:
        st.info("No campaign generated yet. Open the Campaign Studio tab to generate a campaign.")
    else:
        if result.revision_history:
            with st.expander("Version History - Auto-Revision Trail", expanded=True):
                for entry in result.revision_history:
                    st.markdown(f"**Option {entry['option']} Revision Trail**")
                    for ver in entry.get("versions", []):
                        pill_html = _status_badge(ver["status"])
                        headline_preview = ver["headline"][:65] + ("..." if len(ver["headline"]) > 65 else "")
                        st.markdown(
                            f"{pill_html} &nbsp; <strong>Version {ver['version']}</strong> &nbsp;|&nbsp; "
                            f"<em>{html.escape(headline_preview)}</em>",
                            unsafe_allow_html=True,
                        )
                        if ver.get("revision_notes"):
                            st.caption(f"Revision note: {ver['revision_notes']}")

        st.divider()
        col_a, col_b = st.columns(2, gap="large")

        def _render_option(col, option, label: str):
            with col:
                st.markdown(f"### Option {label}")
                st.markdown(_status_badge(option.status), unsafe_allow_html=True)
                st.markdown("")
                st.markdown(f"**Headline:** {option.headline}")
                st.markdown(f"**Body:** {option.body}")
                st.markdown(f"**CTA:** `{option.cta}` &nbsp;|&nbsp; **Version:** {option.version}")

                st.markdown("#### Compliance Checklist")
                violations = option.validation.get("violations", []) if option.validation else []

                def _to_dict(v):
                    return v if isinstance(v, dict) else vars(v)

                error_codes = {
                    _to_dict(v).get("code", "")
                    for v in violations
                    if _to_dict(v).get("severity") == "ERROR"
                }
                warn_codes = {
                    _to_dict(v).get("code", "")
                    for v in violations
                    if _to_dict(v).get("severity") == "WARNING"
                }

                checks = [
                    ("Price Accuracy",     "PRICE_MISMATCH" not in error_codes),
                    ("Anti-Hallucination", "ABSENT_FEATURE" not in error_codes),
                    ("Prohibited Words",   "PROHIBITED_WORD" not in error_codes),
                    ("Format Compliance",  not any(c in (error_codes | warn_codes) for c in ["HEADLINE_TOO_LONG", "BODY_TOO_LONG"])),
                ]
                checklist_html = "".join(
                    f'<div class="check-row"><span>{html.escape(name)}</span>'
                    f'{_pill("PASS" if ok else "FAIL", "pass" if ok else "fail")}</div>'
                    for name, ok in checks
                )
                st.markdown(f'<div class="saas-card" style="padding:0.35rem 0.75rem;">{checklist_html}</div>', unsafe_allow_html=True)

                if violations:
                    st.markdown("#### Violations")
                    for v in violations:
                        vd = _to_dict(v)
                        box_class = "compliant-box" if vd.get("severity") == "WARNING" else "violation-box"
                        st.markdown(
                            f'<div class="{box_class}">'
                            f'<strong>[{html.escape(str(vd.get("severity","?")))}] {html.escape(str(vd.get("code","?")))}:</strong> '
                            f'{html.escape(str(vd.get("message","")))}'
                            f'</div>',
                            unsafe_allow_html=True,
                        )
                else:
                    st.markdown('<div class="compliant-box">No violations detected - fully compliant.</div>', unsafe_allow_html=True)

                st.markdown("#### Generated Promotional Banners")
                if option.image_landscape_bytes:
                    st.caption("Landscape 1200x628 px")
                    st.image(option.image_landscape_bytes, use_container_width=True)
                if option.image_square_bytes:
                    st.caption("Square 1080x1080 px")
                    st.image(option.image_square_bytes, use_container_width=True)

                st.markdown("#### Export Campaign Assets")
                export_cols = st.columns(3)
                safe_label = label.replace(" ", "_")
                if option.image_landscape_bytes:
                    export_cols[0].download_button(
                        label=f"Landscape PNG ({label})",
                        data=option.image_landscape_bytes,
                        file_name=f"nexora_option_{safe_label}_landscape_1200x628.png",
                        mime="image/png",
                        use_container_width=True,
                        key=f"dl_landscape_{label}",
                    )
                if option.image_square_bytes:
                    export_cols[1].download_button(
                        label=f"Square PNG ({label})",
                        data=option.image_square_bytes,
                        file_name=f"nexora_option_{safe_label}_square_1080x1080.png",
                        mime="image/png",
                        use_container_width=True,
                        key=f"dl_square_{label}",
                    )
                _violations_for_export = [
                    (_to_dict(v) if not isinstance(v, dict) else v)
                    for v in (option.validation.get("violations", []) if option.validation else [])
                ]
                audit_report = {
                    "option": f"Option {label}",
                    "headline": option.headline,
                    "body": option.body,
                    "cta": option.cta,
                    "status": option.status,
                    "version": option.version,
                    "violations": _violations_for_export,
                    "compliance_checks": {
                        "price_accuracy": "PRICE_MISMATCH" not in {v.get("code", "") for v in _violations_for_export if v.get("severity") == "ERROR"},
                        "anti_hallucination": "ABSENT_FEATURE" not in {v.get("code", "") for v in _violations_for_export if v.get("severity") == "ERROR"},
                        "prohibited_words": "PROHIBITED_WORD" not in {v.get("code", "") for v in _violations_for_export if v.get("severity") == "ERROR"},
                        "format_compliance": not any(c in {v.get("code", "") for v in _violations_for_export} for c in ["HEADLINE_TOO_LONG", "BODY_TOO_LONG"]),
                    },
                }
                export_cols[2].download_button(
                    label=f"Audit JSON ({label})",
                    data=json.dumps(audit_report, indent=2, ensure_ascii=False),
                    file_name=f"nexora_option_{safe_label}_compliance_report.json",
                    mime="application/json",
                    use_container_width=True,
                    key=f"dl_json_{label}",
                )

        if result.option_a:
            _render_option(col_a, result.option_a, "A")
        if result.option_b:
            _render_option(col_b, result.option_b, "B")

        st.divider()
        st.markdown("### Human-in-the-Loop Approval Gate")

        if result.approval_status != "PENDING":
            st.markdown(
                f"{_status_badge(result.approval_status)} &nbsp; Recorded by <strong>{html.escape(result.approved_by)}</strong>",
                unsafe_allow_html=True,
            )
            if result.reviewer_comment:
                st.caption(f"Reviewer note: {result.reviewer_comment}")
            if st.button("Reset Approval"):
                result.approval_status = "PENDING"
                result.approved_by = ""
                result.reviewer_comment = ""
                st.rerun()
        else:
            col_gate1, col_gate2 = st.columns([2, 1])
            with col_gate1:
                reviewer_name = st.text_input("Reviewer Name", placeholder="Enter your full name")
                approved_option = st.selectbox("Select Approved Option", ["Option A", "Option B", "Neither"])
                reviewer_comment = st.text_area("Review Comment / Notes", placeholder="Approval rationale...")
            with col_gate2:
                st.markdown("<br><br>", unsafe_allow_html=True)
                approve_btn = st.button("Approve Campaign", use_container_width=True, type="primary")
                reject_btn = st.button("Reject Campaign", use_container_width=True)

            if approve_btn or reject_btn:
                if not reviewer_name.strip():
                    st.warning("Please enter your reviewer name before submitting.")
                else:
                    wf: CampaignWorkflow = st.session_state.workflow_engine
                    if wf is None:
                        st.error("Workflow session expired - please regenerate the campaign.")
                    else:
                        decision = "APPROVED" if approve_btn else "REJECTED"
                        wf.submit_approval(
                            result,
                            approved_option,
                            reviewer_name.strip(),
                            reviewer_comment,
                            decision,
                        )
                        st.session_state.workflow_result = result
                        st.rerun()


# ──────────────────────────────────────────────────────────────────────────────
# TAB 4 · Catalog & Brand Guidelines Editor
# ──────────────────────────────────────────────────────────────────────────────
with tab4:
    st.subheader("Catalog & Brand Rules")

    edit_tab_product, edit_tab_brand = st.tabs(["Product Catalog", "Brand Guidelines"])

    with edit_tab_product:
        products_dict, catalog_raw = _reload_products()

        selected_edit_name = st.selectbox(
            "Select Product to Edit",
            [p["product_name"] for p in catalog_raw["products"]],
            key="edit_product_select",
        )
        selected_edit = next(
            p for p in catalog_raw["products"] if p["product_name"] == selected_edit_name
        )

        col_e1, col_e2 = st.columns(2)
        with col_e1:
            new_price = st.number_input("Official Price", value=float(selected_edit["official_price"]), step=0.01, format="%.2f")
            new_name = st.text_input("Product Name", value=selected_edit["product_name"])
        with col_e2:
            new_category = st.text_input("Category", value=selected_edit["category"])
            new_currency = st.text_input("Currency", value=selected_edit.get("currency", "USD"))

        new_features = st.text_area(
            "Approved Features (one per line)",
            value="\n".join(selected_edit["approved_features"]),
            height=150,
        )
        new_absent = st.text_area(
            "Absent Features - used for hallucination detection (one per line)",
            value="\n".join(selected_edit["absent_features"]),
            height=100,
        )

        if st.button("Save Product Changes", type="primary"):
            for p in catalog_raw["products"]:
                if p["product_id"] == selected_edit["product_id"]:
                    p["product_name"] = new_name.strip()
                    p["official_price"] = round(new_price, 2)
                    p["category"] = new_category.strip()
                    p["currency"] = new_currency.strip()
                    p["approved_features"] = [f.strip() for f in new_features.splitlines() if f.strip()]
                    p["absent_features"] = [f.strip() for f in new_absent.splitlines() if f.strip()]
            with open(DATA_DIR / "products_catalog.json", "w", encoding="utf-8") as fh:
                json.dump(catalog_raw, fh, indent=2, ensure_ascii=False)
            st.success(f"Product '{new_name}' saved successfully.")
            st.rerun()

        st.divider()
        with st.expander("Add New Product"):
            np_id = st.text_input("Product ID (e.g. PROD-015)", key="np_id")
            np_name = st.text_input("Product Name", key="np_name")
            np_price = st.number_input("Price (USD)", min_value=0.01, step=0.01, format="%.2f", key="np_price")
            np_cat = st.text_input("Category", key="np_cat")
            np_feats = st.text_area("Approved Features (one per line)", key="np_feats")
            np_absent = st.text_area("Absent Features (one per line)", key="np_absent")

            if st.button("Add Product", key="add_product_btn"):
                if not np_id.strip() or not np_name.strip():
                    st.warning("Product ID and Product Name are required.")
                else:
                    existing_ids = [p["product_id"] for p in catalog_raw["products"]]
                    if np_id.strip() in existing_ids:
                        st.error(f"Product ID '{np_id}' already exists. Use a unique ID.")
                    else:
                        catalog_raw["products"].append({
                            "product_id": np_id.strip(),
                            "product_name": np_name.strip(),
                            "official_price": round(np_price, 2),
                            "currency": "USD",
                            "category": np_cat.strip(),
                            "approved_features": [f.strip() for f in np_feats.splitlines() if f.strip()],
                            "absent_features": [f.strip() for f in np_absent.splitlines() if f.strip()],
                        })
                        with open(DATA_DIR / "products_catalog.json", "w", encoding="utf-8") as fh:
                            json.dump(catalog_raw, fh, indent=2, ensure_ascii=False)
                        st.success(f"Product '{np_name}' added.")
                        st.rerun()

    with edit_tab_brand:
        guidelines = _reload_guidelines()
        col_b1, col_b2 = st.columns(2)
        with col_b1:
            new_hl_limit = st.number_input("Max Headline Length (chars)", value=int(guidelines["max_headline_length"]), step=1, min_value=10)
            new_body_limit = st.number_input("Max Body Length (chars)", value=int(guidelines["max_body_length"]), step=1, min_value=50)
        with col_b2:
            new_brand_name = st.text_input("Brand Name", value=guidelines["brand_name"])
            new_tone = st.text_input("Tone of Voice", value=guidelines["tone_of_voice"])

        new_prohibited = st.text_area(
            "Prohibited Words / Phrases (one per line)",
            value="\n".join(guidelines["prohibited_words"]),
            height=220,
        )

        if st.button("Save Brand Guidelines", type="primary"):
            guidelines["brand_name"] = new_brand_name.strip()
            guidelines["tone_of_voice"] = new_tone.strip()
            guidelines["max_headline_length"] = int(new_hl_limit)
            guidelines["max_body_length"] = int(new_body_limit)
            guidelines["prohibited_words"] = [w.strip() for w in new_prohibited.splitlines() if w.strip()]
            with open(DATA_DIR / "brand_guidelines.json", "w", encoding="utf-8") as fh:
                json.dump(guidelines, fh, indent=2, ensure_ascii=False)
            st.success("Brand guidelines saved.")
            st.rerun()


# ──────────────────────────────────────────────────────────────────────────────
# TAB 5 · Evaluation Benchmark & Audit Logs
# ──────────────────────────────────────────────────────────────────────────────
with tab5:
    st.subheader("Evaluation Benchmark & Audit Ledger")

    eval_tab_bench, eval_tab_audit = st.tabs(["20-Scenario Benchmark", "Audit Ledger"])

    with eval_tab_bench:
        run_bench_btn = st.button("Run Full 20-Scenario Benchmark", type="primary")

        if run_bench_btn:
            evaluator = BenchmarkEvaluator(execution_mode=mode_key)
            progress_bar = st.progress(0.0)
            status_text = st.empty()

            def _bench_progress(current: int, total: int, scenario_id: str):
                progress_bar.progress(current / total)
                status_text.markdown(f"Running **{scenario_id}** ({current} / {total})...")

            with st.spinner("Running 20-scenario benchmark..."):
                bench_report = evaluator.run_benchmark(progress_callback=_bench_progress)
                st.session_state.benchmark_report = bench_report
                progress_bar.progress(1.0)
                status_text.empty()

        bench_report = st.session_state.benchmark_report
        if bench_report:
            summary = bench_report.summary_dict()

            m1, m2, m3, m4, m5 = st.columns(5)
            m1.metric("Compliance Accuracy", f"{summary['factual_compliance_accuracy_pct']}%")
            m2.metric("Violation Block Rate", f"{summary['violation_block_rate_pct']}%")
            m3.metric("Auto-Repair Rate", f"{summary['auto_repair_success_rate_pct']}%")
            m4.metric("Avg Latency", f"{summary['avg_latency_ms']} ms")
            m5.metric("Cost / Item", f"${summary['cost_per_approved_item_usd']:.4f}")

            st.divider()
            st.markdown("#### Scenario Results")

            rows = []
            for r in bench_report.results:
                rows.append({
                    "ID": r.scenario_id,
                    "Category": r.category,
                    "Description": r.description[:55] + ("..." if len(r.description) > 55 else ""),
                    "Expected": r.expected_outcome,
                    "Actual": r.actual_outcome,
                    "Match": "PASS" if r.passed else "FAIL",
                    "Auto-Repaired": "YES" if r.auto_repaired else "-",
                    "Latency (ms)": r.latency_ms,
                })
            df = pd.DataFrame(rows)
            st.dataframe(df, use_container_width=True, hide_index=True)

            csv_data = df.to_csv(index=False)
            st.download_button(
                "Export Results CSV",
                csv_data,
                "benchmark_results.csv",
                "text/csv",
            )

    with eval_tab_audit:
        st.markdown("#### Audit Ledger (Fact-Checks & Campaign Sessions)")
        ddb = LocalDynamoDB(
            cloud_sync=(mode_key == "cloud"),
            region=aws_region,
            profile=aws_profile or None,
        )

        if mode_key == "cloud":
            if st.button("Fetch Live Records from AWS DynamoDB"):
                cloud_items, cloud_err = ddb.scan_cloud()
                if cloud_err:
                    st.error(f"AWS DynamoDB scan failed: {cloud_err}")
                else:
                    st.success(f"Loaded {len(cloud_items)} record(s) from AWS DynamoDB table `nexora-audit-ledger`.")
                    if cloud_items:
                        st.dataframe(pd.DataFrame(cloud_items), use_container_width=True, hide_index=True)

        records = ddb.scan()
        if records:
            df_audit = pd.DataFrame(records)
            st.dataframe(df_audit, use_container_width=True, hide_index=True)
            csv_audit = df_audit.to_csv(index=False)
            st.download_button(
                "Export Audit Ledger CSV",
                csv_audit,
                "audit_ledger.csv",
                "text/csv",
            )
            st.caption(f"Total local records: {len(records)}")
        else:
            st.info("No audit records yet. Verify an ad in Live Ad Fact-Checker or generate a campaign in Campaign Studio.")

        if records and st.button("Clear Local Audit Ledger"):
            ddb_path = ROOT / ".local_aws" / "dynamodb" / "nexora-audit-ledger.json"
            if ddb_path.exists():
                ddb_path.write_text("[]", encoding="utf-8")
            st.success("Local audit ledger cleared.")
            st.rerun()


# ──────────────────────────────────────────────────────────────────────────────
# TAB 6 · AWS Control Center & Architecture
# ──────────────────────────────────────────────────────────────────────────────
with tab6:
    st.subheader("AWS Cloud Control Center & Architecture")

    arch_tab, code_tab, amplify_tab, asl_tab = st.tabs([
        "Architecture & Services",
        "AWS Setup & Connection",
        "AWS Amplify Hosting",
        "Step Functions ASL",
    ])

    with arch_tab:
        st.markdown("""
### 6-Service AWS Architecture

```
Users / Browser
     |
     v
[Service 6] AWS Amplify Hosting (amplify.yml) - CI/CD + SSL + Edge CDN
     |
     v
Streamlit Application (EC2 IAM Role / Credentials)
     |
     +---> [Service 3] AWS Step Functions (step_functions_asl.json)
     |          |
     |          v
     |     [Service 2] AWS Lambda (lambda_validator.py)
     |
     +---> [Service 1] Amazon Bedrock (Nova Lite & Nova Canvas) / Gemini + HF
     |
     +---> [Service 5] Amazon S3 (nexora-campaign-studio) - Campaign Banners
     |
     +---> [Service 4] Amazon DynamoDB (nexora-audit-ledger) - Audit Trail
```

| # | AWS Service | Purpose in Nexora | Status |
|---|---|---|---|
| **1** | **Amazon Bedrock** | Text and image generation models alongside Gemini & Hugging Face | Integrated |
| **2** | **AWS Lambda** | Serverless validation handler (`lambda_validator.py`) enforcing brand and price rules | Integrated |
| **3** | **AWS Step Functions** | ASL state machine (`step_functions_asl.json`) orchestrating ingestion, validation, and auto-revision | Integrated |
| **4** | **Amazon DynamoDB** | NoSQL table (`nexora-audit-ledger`, PK `session_id`) storing campaign and fact-check audits | Integrated |
| **5** | **Amazon S3** | Object bucket (`nexora-campaign-studio`) persisting campaign banner PNG assets | Integrated |
| **6** | **AWS Amplify Hosting** | CI/CD build configuration (`amplify.yml`) executing automated pytest verification | Integrated |
        """)

    with code_tab:
        st.markdown("### AWS Resource Automation & Live Connection Test")
        st.caption("Uses EC2 IAM Instance Profile automatically when running on EC2, or configured environment keys.")

        btn_col_setup, btn_col_clean = st.columns(2)

        with btn_col_setup:
            st.markdown("#### Provision AWS Resources")
            st.caption("Creates S3 bucket (`nexora-campaign-studio`) and DynamoDB table (`nexora-audit-ledger`).")
            if st.button("Provision AWS Resources", type="primary", use_container_width=True):
                with st.spinner("Provisioning AWS S3 and DynamoDB resources..."):
                    cmd = [sys.executable, str(ROOT / "aws_cloud" / "setup_aws_resources.py"), "--region", aws_region]
                    if aws_profile:
                        cmd.extend(["--profile", aws_profile])
                    proc = subprocess.run(cmd, capture_output=True, text=True, env=os.environ.copy())
                    output = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
                    st.code(output.strip() or "Setup completed with no console output.", language="bash")
                    if proc.returncode == 0:
                        st.success("AWS Resources provisioned successfully.")
                    else:
                        st.error("Setup encountered an error. Check credentials or IAM permissions.")

        with btn_col_clean:
            st.markdown("#### Teardown AWS Resources")
            st.caption("Deletes objects and removes S3 bucket and DynamoDB table.")
            if st.button("Cleanup AWS Resources", type="secondary", use_container_width=True):
                with st.spinner("Cleaning up AWS resources..."):
                    cmd = [sys.executable, str(ROOT / "aws_cloud" / "cleanup_aws_resources.py"), "--region", aws_region, "--confirm"]
                    if aws_profile:
                        cmd.extend(["--profile", aws_profile])
                    proc = subprocess.run(cmd, capture_output=True, text=True, env=os.environ.copy())
                    output = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
                    st.code(output.strip() or "Cleanup completed with no console output.", language="bash")
                    if proc.returncode == 0:
                        st.success("AWS Resources cleaned up successfully.")
                    else:
                        st.error("Teardown encountered an error.")

        st.divider()
        st.markdown("### Live AWS Connectivity Check")
        if mode_key == "cloud":
            c_test1, c_test2 = st.columns(2)
            with c_test1:
                if st.button("Test S3 & DynamoDB Connection", use_container_width=True):
                    try:
                        session = _create_boto3_session(region=aws_region, profile=aws_profile or None)
                        s3_cli = session.client("s3")
                        ddb_cli = session.client("dynamodb")
                        s3_cli.head_bucket(Bucket="nexora-campaign-studio")
                        ddb_desc = ddb_cli.describe_table(TableName="nexora-audit-ledger")
                        status = ddb_desc["Table"]["TableStatus"]
                        st.success(f"Connected: S3 `nexora-campaign-studio` reachable and DynamoDB `nexora-audit-ledger` is `{status}`.")
                    except Exception as exc:
                        st.error(f"S3/DynamoDB check failed: {exc}")
            with c_test2:
                if st.button("Test Bedrock Connection", use_container_width=True):
                    try:
                        from src.bedrock_client import BedrockClient
                        client = BedrockClient(region=aws_region, profile=aws_profile or None)
                        test_result = client.test_connection()
                        if test_result["success"]:
                            st.success(f"Bedrock connected. Response: `{test_result['response']}`")
                        else:
                            st.error(f"Bedrock check failed: {test_result['error']}")
                    except Exception as exc:
                        st.error(f"Bedrock error: {exc}")
        else:
            st.info("Switch to Live AWS Cloud Mode in the sidebar to run live AWS connection checks.")

        st.divider()
        st.markdown("### Source Code Inspector")
        with st.expander("View aws_cloud/lambda_validator.py"):
            st.code((ROOT / "aws_cloud" / "lambda_validator.py").read_text(encoding="utf-8"), language="python")
        with st.expander("View src/bedrock_client.py"):
            st.code((ROOT / "src" / "bedrock_client.py").read_text(encoding="utf-8"), language="python")
        with st.expander("View src/validator.py"):
            st.code((ROOT / "src" / "validator.py").read_text(encoding="utf-8"), language="python")

    with amplify_tab:
        st.markdown("### AWS Amplify Hosting (`amplify.yml`)")
        st.caption("Manages continuous deployment, dependency caching, and automated 51-test pytest verification.")
        amplify_file = ROOT / "amplify.yml"
        if amplify_file.exists():
            amplify_content = amplify_file.read_text(encoding="utf-8")
            st.code(amplify_content, language="yaml")
            st.download_button("Download amplify.yml", amplify_content, "amplify.yml", "text/yaml")
        else:
            st.warning("amplify.yml file not found in root directory.")

    with asl_tab:
        st.markdown("### Step Functions ASL Definition")
        asl_path = ROOT / "aws_cloud" / "step_functions_asl.json"
        asl_text = asl_path.read_text(encoding="utf-8")
        st.json(json.loads(asl_text))
        st.download_button("Download ASL JSON", asl_text, "step_functions_asl.json", "application/json")


# ─── Footer ───────────────────────────────────────────────────────────────────
st.markdown("""
<div class="footer-bar">
  Nexora Ad Compliance &amp; Campaign Studio &nbsp;|&nbsp; DEPI AWS ML Engineer Capstone &nbsp;|&nbsp; Project 03<br>
  Team: Hegazy Adel &nbsp;|&nbsp; Ahmed Hamdy &nbsp;|&nbsp; Ahmed Abdelkader &nbsp;|&nbsp; Ahmed Gehad
</div>
""", unsafe_allow_html=True)
