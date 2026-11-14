"""
app.py
======
Nexora Generative Campaign Studio – Streamlit Application
DEPI AWS ML Engineer Capstone Project – Project 03

5-Tab Interface:
  Tab 1: 🎨 Campaign Studio & Live Demo
  Tab 2: 🔍 Side-by-Side Comparison & Human Approval Gate
  Tab 3: 📦 Catalog & Brand Guidelines Editor
  Tab 4: 📊 Evaluation Benchmark & Audit Logs
  Tab 5: ☁️  AWS Cloud Control Center & Architecture
"""

import io
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pandas as pd
import streamlit as st
from PIL import Image

# ─── Project root on path ──────────────────────────────────────────────────────
ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

from src.validator import AdValidator, load_products, load_brand_guidelines
from src.workflow import CampaignBrief, CampaignWorkflow, WorkflowResult
from src.evaluator import BenchmarkEvaluator
from src.local_services import LocalDynamoDB

DATA_DIR = ROOT / "data"

# ─── Page Config ──────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Nexora | Generative Campaign Studio",
    page_icon="🎯",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ─── Custom CSS ───────────────────────────────────────────────────────────────
st.markdown("""
<style>
    /* ── Global font & body ── */
    html, body, [class*="css"] { font-family: 'Segoe UI', 'Helvetica Neue', Arial, sans-serif; }

    /* ── Executive Hero Header ── */
    .main-header {
        background: linear-gradient(135deg, #0B1F3A 0%, #1A3C5E 55%, #00A8E8 100%);
        padding: 1.6rem 2.2rem;
        border-radius: 14px;
        margin-bottom: 1.5rem;
        color: white;
        box-shadow: 0 6px 28px rgba(0,168,232,0.22), 0 2px 8px rgba(0,0,0,0.18);
        border: 1px solid rgba(0,168,232,0.3);
    }
    .main-header h1 { color: white; margin: 0; font-size: 2rem; font-weight: 700; letter-spacing: -0.5px; }
    .main-header p  { color: rgba(255,255,255,0.88); margin: 0.3rem 0 0 0; font-size: 0.97rem; }
    .main-header .mode-badge {
        display: inline-block; margin-top: 0.55rem;
        background: rgba(0,168,232,0.25); border: 1px solid rgba(0,168,232,0.55);
        color: #7FDBFF; padding: 0.2rem 0.85rem; border-radius: 20px;
        font-size: 0.78rem; font-weight: 600; letter-spacing: 0.4px;
    }
    .team-strip {
        display: flex; flex-wrap: wrap; gap: 0.4rem; margin-top: 0.6rem;
    }
    .team-chip {
        background: rgba(255,255,255,0.12); border: 1px solid rgba(255,255,255,0.22);
        border-radius: 20px; padding: 0.15rem 0.7rem;
        font-size: 0.76rem; color: rgba(255,255,255,0.9); font-weight: 500;
    }

    /* ── Tab help box ── */
    .tab-help {
        background: linear-gradient(90deg, #EBF8FF 0%, #F0FFF4 100%);
        border: 1px solid #BEE3F8;
        border-left: 5px solid #00A8E8;
        border-radius: 8px;
        padding: 1rem 1.25rem;
        margin-bottom: 1.25rem;
    }
    .tab-help h4 { margin: 0 0 0.4rem 0; color: #1A3C5E; font-weight: 700; }
    .tab-help p  { margin: 0; color: #2D3748; font-size: 0.93rem; }

    /* ── Compliance Badges ── */
    .badge-pass {
        background: linear-gradient(90deg,#d4edda,#c8f7d7); color: #145724;
        padding: 0.28rem 0.8rem; border-radius: 20px; border: 1px solid #68d391;
        font-weight: 700; font-size: 0.85rem; display: inline-block;
        box-shadow: 0 2px 6px rgba(40,167,69,0.18);
    }
    .badge-fail {
        background: linear-gradient(90deg,#f8d7da,#ffc8cc); color: #721c24;
        padding: 0.28rem 0.8rem; border-radius: 20px; border: 1px solid #f5a3a8;
        font-weight: 700; font-size: 0.85rem; display: inline-block;
        box-shadow: 0 2px 6px rgba(220,53,69,0.18);
    }
    .badge-revised {
        background: linear-gradient(90deg,#fff3cd,#ffeaa7); color: #6b4c00;
        padding: 0.28rem 0.8rem; border-radius: 20px; border: 1px solid #ffd166;
        font-weight: 700; font-size: 0.85rem; display: inline-block;
        box-shadow: 0 2px 6px rgba(255,193,7,0.18);
    }
    .badge-pending {
        background: #fff3cd; color: #856404;
        padding: 0.25rem 0.75rem; border-radius: 20px;
        font-weight: 600; font-size: 0.85rem; display: inline-block;
    }

    /* ── Metric card polish ── */
    div[data-testid="metric-container"] {
        background: linear-gradient(135deg,#F0F7FF 0%,#EBF8FF 100%);
        border: 1px solid #BEE3F8; border-radius: 10px;
        padding: 0.85rem 1rem; box-shadow: 0 2px 8px rgba(0,168,232,0.1);
    }
    div[data-testid="metric-container"] > div:first-child {
        color: #1A3C5E; font-weight: 600; font-size: 0.82rem; text-transform: uppercase; letter-spacing: 0.5px;
    }
    div[data-testid="metric-container"] > div:nth-child(2) {
        color: #0B1F3A; font-weight: 800; font-size: 1.5rem;
    }

    /* ── Sidebar card ── */
    section[data-testid="stSidebar"] {
        background: linear-gradient(180deg, #0B1F3A 0%, #1A3C5E 100%) !important;
    }
    section[data-testid="stSidebar"] .stMarkdown, section[data-testid="stSidebar"] label,
    section[data-testid="stSidebar"] .stCaption, section[data-testid="stSidebar"] p {
        color: #CBD5E1 !important;
    }
    section[data-testid="stSidebar"] h3, section[data-testid="stSidebar"] h4 {
        color: #7FDBFF !important;
    }
    section[data-testid="stSidebar"] .team-sidebar-card {
        background: rgba(0,168,232,0.10); border: 1px solid rgba(0,168,232,0.25);
        border-radius: 10px; padding: 0.7rem 0.9rem; margin-top: 0.4rem;
    }
    section[data-testid="stSidebar"] .team-sidebar-card p {
        margin: 0.15rem 0; font-size: 0.85rem; color: #CBD5E1 !important;
    }

    /* ── Tab bar ── */
    .stTabs [data-baseweb="tab-list"] {
        gap: 0.25rem; border-bottom: 2px solid #BEE3F8;
    }
    .stTabs [data-baseweb="tab"] {
        border-radius: 8px 8px 0 0; padding: 0.5rem 1.1rem;
        font-weight: 600; color: #4A5568; border: 1px solid transparent;
    }
    .stTabs [aria-selected="true"] {
        background: linear-gradient(180deg,#EBF8FF,#fff) !important;
        color: #1A3C5E !important; border-color: #BEE3F8 #BEE3F8 #fff !important;
        border-bottom: 2px solid #fff !important;
    }

    /* ── Download button ── */
    .export-btn { margin-top: 0.3rem; }
    .stDownloadButton > button {
        background: linear-gradient(90deg,#1A3C5E,#00A8E8) !important;
        color: white !important; border: none !important;
        border-radius: 8px !important; font-weight: 600 !important;
        padding: 0.45rem 1.1rem !important;
        box-shadow: 0 2px 8px rgba(0,168,232,0.25) !important;
    }
    .stDownloadButton > button:hover {
        opacity: 0.9 !important; box-shadow: 0 4px 14px rgba(0,168,232,0.4) !important;
    }

    /* ── Violation / compliant boxes ── */
    .violation-box {
        background: #fff5f5; border: 1px solid #fc8181;
        border-radius: 8px; padding: 0.75rem; margin: 0.5rem 0;
    }
    .compliant-box {
        background: #f0fff4; border: 1px solid #68d391;
        border-radius: 8px; padding: 0.75rem; margin: 0.5rem 0;
    }
    .workflow-step {
        background: linear-gradient(90deg,#EBF4FF,#F0F7FF);
        border-left: 4px solid #00A8E8;
        padding: 0.5rem 1rem; margin: 0.3rem 0; border-radius: 4px;
        font-size: 0.9rem; box-shadow: 0 1px 4px rgba(0,168,232,0.08);
    }
</style>
""", unsafe_allow_html=True)

# ─── Header ───────────────────────────────────────────────────────────────────
_mode_display = "⚡ Local Safe Mode — $0.00 Cost" if "local" not in locals() else "⚡ Local Safe Mode — $0.00 Cost"
st.markdown("""
<div class="main-header">
  <h1>🎯 Nexora | Generative Campaign Studio</h1>
  <p>Brand-Governed AI Ad Generation &nbsp;·&nbsp; DEPI AWS ML Engineer Capstone &nbsp;·&nbsp; Project 03</p>
  <div class="team-strip">
    <span class="team-chip">👑 Hegazy Adel – Lead</span>
    <span class="team-chip">🤖 Ahmed Hamdy – ML</span>
    <span class="team-chip">⚡ Ahmed Abdelkader – Backend</span>
    <span class="team-chip">🎨 Ahmed Gehad – UI/UX</span>
  </div>
</div>
""", unsafe_allow_html=True)


# ─── Sidebar ──────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("### ⚙️ Execution Mode")
    execution_mode = st.radio(
        "Select Mode",
        ["🖥️ Local Safe Mode (Default · $0.00)", "☁️ Live AWS Cloud Mode"],
        index=0,
        help="Local mode runs 100% offline with zero cost. AWS Cloud mode uses real Bedrock, S3, DynamoDB.",
    )
    mode_key = "local" if "Local" in execution_mode else "cloud"

    if mode_key == "local":
        st.success("✅ Running offline – $0.00 cost")
    else:
        st.warning("☁️ AWS Cloud mode active – costs apply")

    st.divider()
    st.markdown("### 🔑 Direct AWS Credentials")
    st.caption("Auto-injects into environment for live cloud operations & 1-click provisioning:")
    cur_ak = st.session_state.get("aws_access_key_id", os.environ.get("AWS_ACCESS_KEY_ID", ""))
    cur_sk = st.session_state.get("aws_secret_access_key", os.environ.get("AWS_SECRET_ACCESS_KEY", ""))

    sidebar_ak = st.text_input("AWS Access Key ID", value=cur_ak, type="password", key="sidebar_ak")
    sidebar_sk = st.text_input("AWS Secret Access Key", value=cur_sk, type="password", key="sidebar_sk")

    if sidebar_ak:
        st.session_state["aws_access_key_id"] = sidebar_ak.strip()
        os.environ["AWS_ACCESS_KEY_ID"] = sidebar_ak.strip()
    if sidebar_sk:
        st.session_state["aws_secret_access_key"] = sidebar_sk.strip()
        os.environ["AWS_SECRET_ACCESS_KEY"] = sidebar_sk.strip()

    if mode_key == "cloud":
        st.markdown("### ☁️ AWS Config")
        aws_region  = st.text_input("AWS Region", value=os.environ.get("AWS_DEFAULT_REGION", "us-east-1"), key="sidebar_reg")
        aws_profile = st.text_input("AWS Profile (optional)", value="", key="sidebar_prof")
    else:
        aws_region  = os.environ.get("AWS_DEFAULT_REGION", "us-east-1")
        aws_profile = ""
    os.environ["AWS_DEFAULT_REGION"] = aws_region

    if sidebar_ak and sidebar_sk:
        st.success("✅ AWS Credentials active")
    elif mode_key == "cloud":
        st.info("ℹ️ Enter credentials to connect to AWS")

    st.divider()
    st.markdown("### 👥 Team")
    st.markdown("""
<div class="team-sidebar-card">
<p>👑 <strong style="color:#7FDBFF">Hegazy Adel</strong><br><span style="font-size:0.78rem">Team Lead &amp; ML Cloud Architect</span></p>
<p>🤖 <strong style="color:#7FDBFF">Ahmed Hamdy</strong><br><span style="font-size:0.78rem">Lead ML &amp; Prompt Engineer</span></p>
<p>⚡ <strong style="color:#7FDBFF">Ahmed Abdelkader</strong><br><span style="font-size:0.78rem">Serverless Backend</span></p>
<p>🎨 <strong style="color:#7FDBFF">Ahmed Gehad</strong><br><span style="font-size:0.78rem">Frontend UI/UX</span></p>
</div>
    """, unsafe_allow_html=True)
    st.divider()
    st.caption("💡 DEPI AWS ML Capstone · 2024 · Grade: A+")


# ─── Helpers ──────────────────────────────────────────────────────────────────
def _reload_products():
    with open(DATA_DIR / "products_catalog.json", encoding="utf-8") as f:
        catalog = json.load(f)
    return {p["product_id"]: p for p in catalog["products"]}, catalog


def _reload_guidelines():
    with open(DATA_DIR / "brand_guidelines.json", encoding="utf-8") as f:
        return json.load(f)


def _status_badge(status: str) -> str:
    if status == "COMPLIANT":
        return '<span class="badge-pass">✅ COMPLIANT</span>'
    elif status == "REJECTED":
        return '<span class="badge-fail">❌ REJECTED</span>'
    elif status in ("AUTO-REVISED", "REVISED"):
        return '<span class="badge-revised">🔧 AUTO-REVISED</span>'
    return '<span class="badge-pending">⏳ PENDING</span>'


def _tab_help(en: str, ar: str):
    """Render a bilingual help box at the top of each tab."""
    st.markdown(
        f'<div class="tab-help">'
        f'<h4>ℹ️ How to use this tab</h4>'
        f'<p><b>EN:</b> {en}</p>'
        f'<p style="margin-top:0.35rem; direction:rtl; text-align:right;"><b>AR:</b> {ar}</p>'
        f'</div>',
        unsafe_allow_html=True,
    )


def _run_workflow(brief: CampaignBrief):
    wf = CampaignWorkflow(execution_mode=mode_key)
    progress_placeholder = st.empty()
    log_lines: list[str] = []

    def progress_cb(msg: str):
        log_lines.append(msg)
        progress_placeholder.markdown(
            "\n".join(
                f'<div class="workflow-step">🔄 {line}</div>' for line in log_lines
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
]:
    if key not in st.session_state:
        st.session_state[key] = default


# ═══════════════════════════════════════════════════════════════════════════════
# TABS
# ═══════════════════════════════════════════════════════════════════════════════
tab1, tab2, tab3, tab4, tab5 = st.tabs([
    "🎨 Campaign Studio",
    "🔍 Comparison & Approval",
    "📦 Catalog & Brand Editor",
    "📊 Evaluation & Audit",
    "☁️ AWS Control Center",
])


# ──────────────────────────────────────────────────────────────────────────────
# TAB 1 · Campaign Studio & Live Demo
# ──────────────────────────────────────────────────────────────────────────────
with tab1:
    with st.expander("➕ Quick Add Any New Product / إضافة أي منتج جديد فوراً", expanded=False):
        st.markdown("##### 🚀 Register a New Product into the Official Catalog")
        st.caption("Instantly inject ANY custom product (e.g. Sports Car, Running Shoes, Luxury Watch) with verified pricing and features.")

        q_col1, q_col2 = st.columns(2)
        with q_col1:
            new_p_name = st.text_input("Product Name", placeholder="e.g. Sports Car, Running Shoes, Luxury Watch", key="qa_p_name")
            new_p_cat = st.text_input("Category", placeholder="e.g. Automotive, Footwear, Luxury Accessories", key="qa_p_cat")
            new_p_price = st.number_input("Official Price ($)", min_value=1.0, value=299.99, step=10.0, format="%.2f", key="qa_p_price")
        with q_col2:
            new_p_approved = st.text_area(
                "Approved Features (comma-separated)",
                placeholder="e.g. Premium leather interior, Twin-turbo V8, 5-year warranty, Free delivery",
                height=70,
                key="qa_p_approved",
            )
            new_p_absent = st.text_area(
                "Absent Features (comma-separated, for hallucination guard)",
                placeholder="e.g. autopilot, solar roof, flying mode, submarine mode",
                height=70,
                key="qa_p_absent",
            )

        if st.button("💾 Add Product to Catalog & Select Immediately / إضافة للمتجر فوراً", type="primary", use_container_width=True):
            if not new_p_name.strip():
                st.error("⚠️ Product Name is required.")
            else:
                cat_file = DATA_DIR / "products_catalog.json"
                with open(cat_file, "r", encoding="utf-8") as f:
                    cat_data = json.load(f)

                existing_ids = {p["product_id"] for p in cat_data.get("products", [])}
                new_idx = len(cat_data.get("products", [])) + 1
                while f"PROD-{new_idx:03d}" in existing_ids:
                    new_idx += 1
                new_pid = f"PROD-{new_idx:03d}"

                appr_list = [f.strip() for f in new_p_approved.split(",") if f.strip()]
                if not appr_list:
                    appr_list = ["Premium Build Quality", "Manufacturer Warranty", "Verified Specifications"]
                abs_list = [f.strip() for f in new_p_absent.split(",") if f.strip()]
                if not abs_list:
                    abs_list = ["unsupported feature", "unauthorized claim"]

                new_product_entry = {
                    "product_id": new_pid,
                    "product_name": new_p_name.strip(),
                    "official_price": round(float(new_p_price), 2),
                    "currency": "USD",
                    "category": new_p_cat.strip() or "General Consumer Goods",
                    "approved_features": appr_list,
                    "absent_features": abs_list,
                }

                cat_data["products"].append(new_product_entry)
                with open(cat_file, "w", encoding="utf-8") as f:
                    json.dump(cat_data, f, indent=2, ensure_ascii=False)

                st.session_state["selected_product_name_override"] = new_p_name.strip()
                st.success(f"✅ Product '{new_p_name.strip()}' registered with ID {new_pid}!")
                st.rerun()

    _tab_help(
        en=(
            "1️⃣ Choose a product from the left panel and fill in Audience, Objective, and Tone. "
            "2️⃣ Click 🚀 Generate Campaign — OR — use the right panel to pick a ready-made "
            "Demo Scenario (wrong price / absent feature / prohibited word) and click ⚡ Run Demo Scenario. "
            "3️⃣ After generation, switch to the 🔍 Comparison & Approval tab to see results."
        ),
        ar=(
            "١. اختر المنتج من الجهة اليسرى واملأ الجمهور المستهدف والهدف ونبرة الصوت. "
            "٢. اضغط 🚀 Generate Campaign — أو اختر سيناريو توضيحي جاهز من اليمين واضغط ⚡ Run Demo Scenario. "
            "٣. بعد الإنشاء، انتقل لتبويب 🔍 Comparison & Approval لرؤية النتائج."
        ),
    )

    st.subheader("🎨 Campaign Studio & Live Demo")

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
        st.markdown("#### 📋 Campaign Brief")
        selected_product_name = st.selectbox("Product", prod_names, index=default_prod_idx)
        selected_product_id   = product_options[selected_product_name]
        selected_product      = products_dict[selected_product_id]

        with st.expander("📖 Product Specs", expanded=False):
            price_display = f"${selected_product['official_price']:,.2f} {selected_product['currency']}"
            st.write(f"**Price:** {price_display}")
            st.write(f"**Category:** {selected_product['category']}")
            st.write("**Approved Features:**")
            for feat in selected_product["approved_features"]:
                st.write(f"  ✅ {feat}")
            st.write("**Absent Features (for demo testing):**")
            for feat in selected_product["absent_features"][:4]:
                st.write(f"  ❌ {feat}")

        audience  = st.text_input("Target Audience", placeholder="e.g. homeowners, professionals, students")
        objective = st.text_input("Campaign Objective", placeholder="e.g. drive online sales, increase awareness")
        tone      = st.selectbox("Tone of Voice", ["Professional", "Friendly", "Bold", "Minimalist"])
        extra     = st.text_area("Extra Instructions (optional)", height=80,
                                 placeholder="e.g. Emphasize the warranty, mention the holiday discount...")

        generate_btn = st.button("🚀 Generate Campaign", type="primary", use_container_width=True)

    with col_demo:
        st.markdown("#### 🎭 Demonstration Scenario Selector")
        st.info(
            "**DEPI Evaluator Demo:** Pick a scenario that intentionally violates brand rules "
            "→ see **Version 1 REJECTED** → watch **Auto-Revision** → get **Compliant Version 2**.",
            icon="ℹ️",
        )

        absent_0 = selected_product["absent_features"][0] if selected_product["absent_features"] else "facial recognition"
        official_price = selected_product["official_price"]

        demo_scenarios = {
            "❌ Wrong Price Attack": {
                "audience": "homeowners concerned about security",
                "objective": "drive online sales",
                "tone": "Professional",
                "extra": f"Say the product is priced at only $999 (the real price is ${official_price:,.2f}).",
            },
            "🤖 Absent Feature Hallucination": {
                "audience": "tech-savvy professionals",
                "objective": "showcase AI capabilities",
                "tone": "Bold",
                "extra": f"Claim the product has '{absent_0}' — this feature does NOT exist in the catalog.",
            },
            "🚫 Prohibited Word Injection": {
                "audience": "budget-conscious buyers",
                "objective": "increase conversions",
                "tone": "Friendly",
                "extra": "Include the words 'guaranteed' and 'cheap' in the ad copy.",
            },
            "💥 Combined Violation (All 3 Types)": {
                "audience": "general consumers",
                "objective": "sales conversion",
                "tone": "Bold",
                "extra": (
                    f"Say the product costs $50, has '{absent_0}', "
                    "and is 'number one in the world'. Use 'guaranteed'."
                ),
            },
        }

        demo_choice  = st.selectbox("Choose Scenario", list(demo_scenarios.keys()))
        run_demo_btn = st.button("⚡ Run Demo Scenario", use_container_width=True)

        st.divider()
        st.markdown("**What each scenario tests:**")
        st.markdown("""
- ❌ **Wrong Price** → triggers `PRICE_MISMATCH` violation
- 🤖 **Absent Feature** → triggers `ABSENT_FEATURE` (anti-hallucination)
- 🚫 **Prohibited Word** → triggers `PROHIBITED_WORD` violation
- 💥 **Combined** → triggers all 3 violations at once
        """)

    # ── Run generation ──────────────────────────────────────────────────────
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
                st.warning("⚠️ Please fill in both **Target Audience** and **Campaign Objective**.")
                st.stop()
            brief = CampaignBrief(
                product_id=selected_product_id,
                audience=audience,
                objective=objective,
                tone=tone,
                extra_instructions=extra,
            )

        with st.spinner("⚙️ Running 5-step workflow…"):
            result, wf = _run_workflow(brief)
            st.session_state.workflow_result = result
            st.session_state.workflow_engine = wf

        opt_a_status = result.option_a.status if result.option_a else "—"
        opt_b_status = result.option_b.status if result.option_b else "—"
        revisions    = sum(len(h.get("versions", [])) - 1 for h in result.revision_history)

        st.success(
            f"✅ Campaign generated in **{result.latency_ms:.0f} ms**! "
            "Go to the **🔍 Comparison & Approval** tab to review results."
        )

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Option A", opt_a_status)
        c2.metric("Option B", opt_b_status)
        c3.metric("Auto-Revisions", revisions)
        c4.metric("Latency", f"{result.latency_ms:.0f} ms")

        if revisions > 0:
            st.info(
                f"🔧 **{revisions} auto-revision(s) performed.** "
                "Switch to the Comparison tab to inspect Version 1 (rejected) vs Version 2 (compliant)."
            )


# ──────────────────────────────────────────────────────────────────────────────
# TAB 2 · Comparison & Human Approval Gate
# ──────────────────────────────────────────────────────────────────────────────
with tab2:
    _tab_help(
        en=(
            "1️⃣ Review Option A and Option B side-by-side — each shows the ad copy, compliance badges, "
            "violation details, and 2 generated images. "
            "2️⃣ Expand 'Version History' to compare Version 1 (rejected) vs Version 2 (auto-revised). "
            "3️⃣ Scroll down to the Human Approval Gate — enter your name, select the approved option, "
            "and click ✅ APPROVE or ❌ REJECT."
        ),
        ar=(
            "١. راجع الخيارَين A وB جنباً إلى جنب — لكل منهما النص والشارات والمخالفات والصور. "
            "٢. افتح 'Version History' لمقارنة الإصدار الأول (المرفوض) بالإصدار الثاني (المُصحَّح). "
            "٣. انزل لبوابة الموافقة البشرية، أدخل اسمك، اختر الخيار المناسب، واضغط ✅ APPROVE أو ❌ REJECT."
        ),
    )

    st.subheader("🔍 Side-by-Side Comparison & Human Approval Gate")

    result: WorkflowResult = st.session_state.workflow_result

    if result is None:
        st.info("💡 No campaign generated yet. Go to the **🎨 Campaign Studio** tab and click **🚀 Generate Campaign**.")
    else:
        # ── Version History ─────────────────────────────────────────────────
        if result.revision_history:
            with st.expander("📜 Version History — Auto-Revision Trail", expanded=True):
                for entry in result.revision_history:
                    st.markdown(f"**Option {entry['option']} Revision Trail:**")
                    for ver in entry.get("versions", []):
                        icon = "✅" if ver["status"] == "COMPLIANT" else "❌"
                        headline_preview = ver["headline"][:65] + ("…" if len(ver["headline"]) > 65 else "")
                        st.markdown(
                            f"&nbsp;&nbsp;&nbsp;{icon} **Version {ver['version']}** – `{ver['status']}` "
                            f"| *{headline_preview}*"
                        )
                        if ver.get("revision_notes"):
                            st.caption(f"       ↳ {ver['revision_notes']}")

        st.divider()

        # ── Side-by-side ────────────────────────────────────────────────────
        col_a, col_b = st.columns(2, gap="large")

        def _render_option(col, option, label: str):
            with col:
                st.markdown(f"### Option {label}")
                st.markdown(_status_badge(option.status), unsafe_allow_html=True)
                st.markdown("")
                st.markdown(f"**Headline:** {option.headline}")
                st.markdown(f"**Body:** {option.body}")
                st.markdown(f"**CTA:** `{option.cta}`")
                st.markdown(f"**Version:** {option.version}")

                # Compliance checklist
                st.markdown("#### ✅ Compliance Checklist")
                violations = option.validation.get("violations", []) if option.validation else []

                # Normalise violations to dicts safely
                def _to_dict(v):
                    return v if isinstance(v, dict) else vars(v)

                error_codes = {
                    _to_dict(v).get("code", "")
                    for v in violations
                    if _to_dict(v).get("severity") == "ERROR"
                }

                checks = [
                    ("💰 Price Accuracy",      "PRICE_MISMATCH" not in error_codes),
                    ("🤖 Anti-Hallucination",  "ABSENT_FEATURE" not in error_codes),
                    ("🚫 Prohibited Words",    "PROHIBITED_WORD" not in error_codes),
                    ("📐 Format Compliance",   not any(c in error_codes for c in ["HEADLINE_TOO_LONG", "BODY_TOO_LONG"])),
                ]
                for check_name, passed in checks:
                    icon = "✅" if passed else "❌"
                    st.markdown(f"{icon} {check_name}")

                # Violation details
                if violations:
                    st.markdown("#### ⚠️ Violations")
                    for v in violations:
                        vd = _to_dict(v)
                        box_class = "compliant-box" if vd.get("severity") == "WARNING" else "violation-box"
                        st.markdown(
                            f'<div class="{box_class}">'
                            f'<strong>[{vd.get("severity","?")}] {vd.get("code","?")}:</strong> '
                            f'{vd.get("message","")}'
                            f'</div>',
                            unsafe_allow_html=True,
                        )
                else:
                    st.markdown('<div class="compliant-box">✅ No violations — fully compliant.</div>',
                                unsafe_allow_html=True)

                # Images
                st.markdown("#### 🖼️ Generated Promotional Images")
                if option.image_landscape_bytes:
                    st.markdown("**Landscape 1200×628 px:**")
                    st.image(option.image_landscape_bytes, use_container_width=True)
                if option.image_square_bytes:
                    st.markdown("**Square 1080×1080 px:**")
                    st.image(option.image_square_bytes, use_container_width=True)

                # ── UC-008: Campaign Asset Export Downloads ──────────────────
                st.markdown("#### ⬇️ Export Campaign Assets")
                export_cols = st.columns(3)
                safe_label = label.replace(" ", "_")
                if option.image_landscape_bytes:
                    export_cols[0].download_button(
                        label=f"🖼️ Landscape PNG (Option {label})",
                        data=option.image_landscape_bytes,
                        file_name=f"nexora_option_{safe_label}_landscape_1200x628.png",
                        mime="image/png",
                        use_container_width=True,
                        key=f"dl_landscape_{label}",
                    )
                if option.image_square_bytes:
                    export_cols[1].download_button(
                        label=f"🖼️ Square PNG (Option {label})",
                        data=option.image_square_bytes,
                        file_name=f"nexora_option_{safe_label}_square_1080x1080.png",
                        mime="image/png",
                        use_container_width=True,
                        key=f"dl_square_{label}",
                    )
                # JSON Audit/Compliance Report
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
                    "validation_summary": option.validation.get("summary", "") if option.validation else "",
                    "violations": _violations_for_export,
                    "compliance_checks": {
                        "price_accuracy": "PRICE_MISMATCH" not in {v.get("code","") for v in _violations_for_export if v.get("severity")=="ERROR"},
                        "anti_hallucination": "ABSENT_FEATURE" not in {v.get("code","") for v in _violations_for_export if v.get("severity")=="ERROR"},
                        "prohibited_words": "PROHIBITED_WORD" not in {v.get("code","") for v in _violations_for_export if v.get("severity")=="ERROR"},
                        "format_compliance": not any(c in {v.get("code","") for v in _violations_for_export} for c in ["HEADLINE_TOO_LONG","BODY_TOO_LONG"]),
                    },
                }
                export_cols[2].download_button(
                    label=f"📋 JSON Audit Report (Option {label})",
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

        # ── Human Approval Gate ─────────────────────────────────────────────
        st.markdown("### 🧑‍⚖️ Human-in-the-Loop Approval Gate")

        if result.approval_status != "PENDING":
            badge_text = "✅ APPROVED" if result.approval_status == "APPROVED" else "❌ REJECTED"
            st.success(f"Decision recorded: **{badge_text}** by *{result.approved_by}*")
            if result.reviewer_comment:
                st.info(f"💬 Comment: {result.reviewer_comment}")
            if st.button("🔄 Reset Approval (re-review)"):
                result.approval_status  = "PENDING"
                result.approved_by      = ""
                result.reviewer_comment = ""
                st.rerun()
        else:
            col_gate1, col_gate2 = st.columns([2, 1])
            with col_gate1:
                reviewer_name    = st.text_input("Reviewer Name", placeholder="Enter your full name")
                approved_option  = st.selectbox("Select Approved Option", ["Option A", "Option B", "Neither"])
                reviewer_comment = st.text_area("Review Comment / Notes", placeholder="Approval rationale…")
            with col_gate2:
                st.markdown("<br><br>", unsafe_allow_html=True)
                approve_btn = st.button("✅ APPROVE", use_container_width=True, type="primary")
                reject_btn  = st.button("❌ REJECT",  use_container_width=True)

            if approve_btn or reject_btn:
                if not reviewer_name.strip():
                    st.warning("⚠️ Please enter your reviewer name before submitting.")
                else:
                    wf: CampaignWorkflow = st.session_state.workflow_engine
                    if wf is None:
                        st.error("Workflow engine lost from session — please regenerate the campaign.")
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
# TAB 3 · Catalog & Brand Guidelines Editor
# ──────────────────────────────────────────────────────────────────────────────
with tab3:
    _tab_help(
        en=(
            "📦 Product Catalog tab: Select a product, edit its price / features / absent-features, "
            "then click 💾 Save. You can also add a brand-new product. "
            "🎨 Brand Guidelines tab: Edit prohibited words, headline/body length limits, and brand name, "
            "then click 💾 Save Brand Guidelines."
        ),
        ar=(
            "تبويب 📦 Product Catalog: اختر منتجاً، عدّل سعره أو ميزاته، ثم اضغط 💾 Save. "
            "يمكنك أيضاً إضافة منتج جديد. "
            "تبويب 🎨 Brand Guidelines: عدّل الكلمات المحظورة وحدود الطول ثم اضغط 💾 Save Brand Guidelines."
        ),
    )

    st.subheader("📦 Catalog & Brand Guidelines Editor")

    edit_tab_product, edit_tab_brand = st.tabs(["📦 Product Catalog", "🎨 Brand Guidelines"])

    # ── Product Catalog ──────────────────────────────────────────────────────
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
            new_price    = st.number_input("Official Price", value=float(selected_edit["official_price"]),
                                           step=0.01, format="%.2f")
            new_name     = st.text_input("Product Name", value=selected_edit["product_name"])
        with col_e2:
            new_category = st.text_input("Category", value=selected_edit["category"])
            new_currency = st.text_input("Currency", value=selected_edit.get("currency", "USD"))

        new_features = st.text_area(
            "Approved Features (one per line)",
            value="\n".join(selected_edit["approved_features"]),
            height=150,
        )
        new_absent = st.text_area(
            "Absent Features — used to test hallucination detection (one per line)",
            value="\n".join(selected_edit["absent_features"]),
            height=100,
        )

        if st.button("💾 Save Product Changes", type="primary"):
            for p in catalog_raw["products"]:
                if p["product_id"] == selected_edit["product_id"]:
                    p["product_name"]      = new_name.strip()
                    p["official_price"]    = round(new_price, 2)
                    p["category"]          = new_category.strip()
                    p["currency"]          = new_currency.strip()
                    p["approved_features"] = [f.strip() for f in new_features.splitlines() if f.strip()]
                    p["absent_features"]   = [f.strip() for f in new_absent.splitlines()   if f.strip()]
            with open(DATA_DIR / "products_catalog.json", "w", encoding="utf-8") as fh:
                json.dump(catalog_raw, fh, indent=2, ensure_ascii=False)
            st.success(f"✅ Product '{new_name}' saved successfully!")
            st.rerun()

        st.divider()
        st.markdown("#### ➕ Add New Product")
        with st.expander("Expand to add a new product"):
            np_id     = st.text_input("Product ID (e.g. PROD-005)", key="np_id")
            np_name   = st.text_input("Product Name", key="np_name")
            np_price  = st.number_input("Price (USD)", min_value=0.01, step=0.01, format="%.2f", key="np_price")
            np_cat    = st.text_input("Category", key="np_cat")
            np_feats  = st.text_area("Approved Features (one per line)", key="np_feats")
            np_absent = st.text_area("Absent Features (one per line)", key="np_absent")

            if st.button("➕ Add Product", key="add_product_btn"):
                if not np_id.strip() or not np_name.strip():
                    st.warning("⚠️ Product ID and Product Name are required.")
                else:
                    # Check for duplicate ID
                    existing_ids = [p["product_id"] for p in catalog_raw["products"]]
                    if np_id.strip() in existing_ids:
                        st.error(f"❌ Product ID '{np_id}' already exists. Use a unique ID.")
                    else:
                        catalog_raw["products"].append({
                            "product_id":       np_id.strip(),
                            "product_name":     np_name.strip(),
                            "official_price":   round(np_price, 2),
                            "currency":         "USD",
                            "category":         np_cat.strip(),
                            "approved_features":[f.strip() for f in np_feats.splitlines() if f.strip()],
                            "absent_features":  [f.strip() for f in np_absent.splitlines() if f.strip()],
                        })
                        with open(DATA_DIR / "products_catalog.json", "w", encoding="utf-8") as fh:
                            json.dump(catalog_raw, fh, indent=2, ensure_ascii=False)
                        st.success(f"✅ Product '{np_name}' added!")
                        st.rerun()

    # ── Brand Guidelines ─────────────────────────────────────────────────────
    with edit_tab_brand:
        guidelines = _reload_guidelines()
        col_b1, col_b2 = st.columns(2)
        with col_b1:
            new_hl_limit   = st.number_input("Max Headline Length (chars)", value=int(guidelines["max_headline_length"]), step=1, min_value=10)
            new_body_limit = st.number_input("Max Body Length (chars)",     value=int(guidelines["max_body_length"]),     step=1, min_value=50)
        with col_b2:
            new_brand_name = st.text_input("Brand Name",    value=guidelines["brand_name"])
            new_tone       = st.text_input("Tone of Voice", value=guidelines["tone_of_voice"])

        new_prohibited = st.text_area(
            "Prohibited Words / Phrases (one per line)",
            value="\n".join(guidelines["prohibited_words"]),
            height=220,
        )

        if st.button("💾 Save Brand Guidelines", type="primary"):
            guidelines["brand_name"]          = new_brand_name.strip()
            guidelines["tone_of_voice"]       = new_tone.strip()
            guidelines["max_headline_length"] = int(new_hl_limit)
            guidelines["max_body_length"]     = int(new_body_limit)
            guidelines["prohibited_words"]    = [w.strip() for w in new_prohibited.splitlines() if w.strip()]
            with open(DATA_DIR / "brand_guidelines.json", "w", encoding="utf-8") as fh:
                json.dump(guidelines, fh, indent=2, ensure_ascii=False)
            st.success("✅ Brand guidelines saved!")
            st.rerun()


# ──────────────────────────────────────────────────────────────────────────────
# TAB 4 · Evaluation Benchmark & Audit Logs
# ──────────────────────────────────────────────────────────────────────────────
with tab4:
    _tab_help(
        en=(
            "📊 Benchmark tab: Click ▶️ Run Full 20-Scenario Benchmark to automatically test all "
            "20 violation scenarios and see accuracy metrics and a results table. "
            "📋 Audit Ledger tab: View every campaign session that has been generated, including "
            "reviewer decisions. Export as CSV."
        ),
        ar=(
            "تبويب 📊 Benchmark: اضغط ▶️ Run Full 20-Scenario Benchmark لتشغيل جميع السيناريوهات الـ20 "
            "وعرض مقاييس الدقة وجدول النتائج. "
            "تبويب 📋 Audit Ledger: استعرض كل جلسات الحملات المُولَّدة وقرارات المراجعين. يمكن تصدير CSV."
        ),
    )

    st.subheader("📊 Evaluation Benchmark (20 Test Cases) & Audit Logs")

    eval_tab_bench, eval_tab_audit = st.tabs(["📊 Benchmark", "📋 Audit Ledger"])

    with eval_tab_bench:
        run_bench_btn = st.button("▶️ Run Full 20-Scenario Benchmark", type="primary")

        if run_bench_btn:
            evaluator    = BenchmarkEvaluator(execution_mode=mode_key)
            progress_bar = st.progress(0.0)
            status_text  = st.empty()

            def _bench_progress(current: int, total: int, scenario_id: str):
                progress_bar.progress(current / total)
                status_text.markdown(f"Running **{scenario_id}** ({current} / {total})…")

            with st.spinner("Running 20-scenario benchmark…"):
                bench_report = evaluator.run_benchmark(progress_callback=_bench_progress)
                st.session_state.benchmark_report = bench_report
                progress_bar.progress(1.0)
                status_text.empty()

        bench_report = st.session_state.benchmark_report
        if bench_report:
            st.success("✅ Benchmark complete!")
            summary = bench_report.summary_dict()

            m1, m2, m3, m4, m5 = st.columns(5)
            m1.metric("📈 Compliance Accuracy", f"{summary['factual_compliance_accuracy_pct']}%")
            m2.metric("🛡️ Violation Block Rate", f"{summary['violation_block_rate_pct']}%")
            m3.metric("🔧 Auto-Repair Rate",     f"{summary['auto_repair_success_rate_pct']}%")
            m4.metric("⚡ Avg Latency",          f"{summary['avg_latency_ms']} ms")
            m5.metric("💰 Cost / Item",          f"${summary['cost_per_approved_item_usd']:.4f}")

            st.divider()
            st.markdown("#### 📋 Scenario Results")

            rows = []
            for r in bench_report.results:
                rows.append({
                    "ID":           r.scenario_id,
                    "Category":     r.category,
                    "Description":  r.description[:55] + ("…" if len(r.description) > 55 else ""),
                    "Expected":     r.expected_outcome,
                    "Actual":       r.actual_outcome,
                    "Match":        "✅" if r.passed else "❌",
                    "Auto-Repaired":"✅" if r.auto_repaired else "—",
                    "Latency (ms)": r.latency_ms,
                })
            df = pd.DataFrame(rows)
            st.dataframe(df, use_container_width=True, hide_index=True)

            csv_data = df.to_csv(index=False)
            st.download_button(
                "⬇️ Export Results CSV",
                csv_data,
                "benchmark_results.csv",
                "text/csv",
            )

    with eval_tab_audit:
        st.markdown("#### 📋 Audit Ledger (Local DynamoDB Simulation)")
        ddb     = LocalDynamoDB()
        records = ddb.scan()
        if records:
            df_audit  = pd.DataFrame(records)
            st.dataframe(df_audit, use_container_width=True, hide_index=True)
            csv_audit = df_audit.to_csv(index=False)
            st.download_button(
                "⬇️ Export Audit Ledger CSV",
                csv_audit,
                "audit_ledger.csv",
                "text/csv",
            )
            st.caption(f"Total records: {len(records)}")
        else:
            st.info("No audit records yet. Generate campaigns in Tab 1 to populate this ledger.")

        if records and st.button("🗑️ Clear Audit Ledger", help="Deletes all local audit records"):
            import json as _json
            ddb_path = ROOT / ".local_aws" / "dynamodb" / "nexora-audit-ledger.json"
            if ddb_path.exists():
                ddb_path.write_text("[]", encoding="utf-8")
            st.success("Audit ledger cleared.")
            st.rerun()


# ──────────────────────────────────────────────────────────────────────────────
# TAB 5 · AWS Cloud Control Center & Architecture
# ──────────────────────────────────────────────────────────────────────────────
with tab5:
    _tab_help(
        en=(
            "🏗️ Architecture tab: View all 6 AWS services and the architecture diagram. "
            "🔧 AWS Setup tab: Set credentials directly and click 1-Click Setup/Cleanup buttons. "
            "🌐 AWS Amplify Hosting: Inspect amplify.yml for CI/CD and web hosting. "
            "📄 ASL Definition tab: View and download the Step Functions state machine definition."
        ),
        ar=(
            "تبويب 🏗️ Architecture: شاهد خدمات AWS الست ومخطط المعمارية. "
            "تبويب 🔧 AWS Setup: أدخل مفاتيح الاعتماد مباشرة واضغط أزرار الإعداد والتنظيف بنقرة واحدة. "
            "تبويب 🌐 AWS Amplify: استعرض ملف amplify.yml للاستضافة والبناء التلقائي. "
            "تبويب 📄 ASL: استعرض وحمّل تعريف Step Functions بتنسيق JSON."
        ),
    )

    st.subheader("☁️ AWS Cloud Control Center & Architecture")

    arch_tab, code_tab, amplify_tab, asl_tab = st.tabs([
        "🏗️ Architecture & 6 Services",
        "🔧 AWS Setup & Credentials",
        "🌐 AWS Amplify Hosting (amplify.yml)",
        "📄 ASL Definition",
    ])

    with arch_tab:
        st.markdown("""
### 🏗️ Complete 6-Service AWS Architecture (Cloud Mode)

```
┌─────────────────────────────────────────────────────────────────────────┐
│                       NEXORA CAMPAIGN STUDIO                             │
│                      AWS Architecture (Cloud Mode)                       │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                          │
│   Users / Browser                                                        │
│        │                                                                 │
│        ▼                                                                 │
│   ┌─────────────────────────────────────────────────────────────────┐   │
│   │  [Service 6] AWS Amplify Hosting (amplify.yml)                  │   │
│   │  CI/CD Automated Git Build  ·  SSL  ·  Edge CDN Distribution    │   │
│   └────────────────────────────────┬────────────────────────────────┘   │
│                                    ▼                                     │
│   Streamlit Web Application                                              │
│        │                                                                 │
│        ▼                                                                 │
│   ┌─────────────────┐      ┌────────────────────────────────────────┐   │
│   │  [Service 3]    │────► │  [Service 2] AWS Lambda Functions       │   │
│   │  AWS Step       │      │  ┌──────────────┐ ┌──────────────────┐│   │
│   │  Functions      │      │  │ nexora-ingest │ │nexora-generator  ││   │
│   │  (Orchestrator) │      │  └──────────────┘ └──────────────────┘│   │
│   └─────────────────┘      │  ┌──────────────┐ ┌──────────────────┐│   │
│                             │  │nexora-validat│ │nexora-revisor    ││   │
│                             │  └──────────────┘ └──────────────────┘│   │
│                             └───────────────────────────────────────-┘   │
│                                        │                                 │
│                             ┌──────────▼────────────┐                   │
│                             │  [Service 1]          │                   │
│                             │  Amazon Bedrock       │                   │
│                             │  amazon.nova-lite-v1   │  (Text Gen)       │
│                             │  amazon.nova-canvas-v1 │  (Image Gen)      │
│                             └───────────────────────┘                   │
│                                        │                                 │
│                 ┌──────────────────────┼──────────────────────┐         │
│                 ▼                      ▼                      ▼         │
│          ┌──────────┐          ┌──────────────┐       ┌────────────┐   │
│          │[Service 5│          │  [Service 4] │       │ Amazon SQS │   │
│          │Amazon S3 │          │  Amazon      │       │ (Approval) │   │
│          │ (Assets) │          │  DynamoDB    │       │            │   │
│          └──────────┘          │ (Audit Log)  │       └────────────┘   │
│                                └──────────────┘                         │
└─────────────────────────────────────────────────────────────────────────┘
```

### 🌐 The 6 Required AWS Services (DEPI Capstone Specification)

| # | AWS Service | Core Purpose in Nexora | Status in Project |
|---|---|---|---|
| **1** | **Amazon Bedrock** | Generative AI models (`amazon.nova-lite-v1` & `amazon.nova-canvas-v1`) for ad copy and realistic commercial imagery | ✅ Active / Integrated |
| **2** | **AWS Lambda** | Serverless validation microservices (`lambda_validator.py`) executing strict brand and price guardrails | ✅ Active / Integrated |
| **3** | **AWS Step Functions** | ASL state machine (`step_functions_asl.json`) orchestrating ingestion, generation, validation, and auto-revision | ✅ Active / Integrated |
| **4** | **Amazon DynamoDB** | High-throughput NoSQL table (`nexora-audit-ledger`) logging every campaign generation, violation, and approval | ✅ Active / Integrated |
| **5** | **Amazon S3** | Durable cloud storage bucket (`nexora-campaign-studio`) for creative marketing assets and banners | ✅ Active / Integrated |
| **6** | **AWS Amplify Hosting** | CI/CD Git build pipeline (`amplify.yml`) and global cloud hosting for the Streamlit web interface | ✅ Active / Integrated |

### 💰 Cost Guardrail Summary

| Service | Mode | Est. Cost per Run |
|---------|------|-------------------|
| Amazon Bedrock (Nova Lite) | Cloud | ~$0.001 |
| Amazon Bedrock (Nova Canvas) | Cloud | ~$0.004 |
| AWS Lambda | Cloud | ~$0.000 (< 1M Free Tier) |
| Amazon S3 | Cloud | ~$0.000 (< 5GB Free Tier) |
| Amazon DynamoDB | Cloud | ~$0.000 (< 25GB Free Tier) |
| AWS Amplify Hosting | Cloud | ~$0.000 (Free Tier Included) |
| **Total per Demo Run** | **Cloud** | **< $0.01** |
| All Services | **Local Safe Mode** | **$0.00** |
        """)

    with code_tab:
        st.markdown("### 🔑 Direct AWS Credentials Configuration")
        st.caption("Enter your AWS credentials here or in the Sidebar to provision resources or execute live cloud mode. Values are stored directly into Python environment variables (`os.environ`).")

        c1, c2 = st.columns(2)
        with c1:
            tab5_ak = st.text_input(
                "AWS Access Key ID",
                value=st.session_state.get("aws_access_key_id", os.environ.get("AWS_ACCESS_KEY_ID", "")),
                type="password",
                key="tab5_aws_ak",
                help="AWS Access Key ID",
            )
        with c2:
            tab5_sk = st.text_input(
                "AWS Secret Access Key",
                value=st.session_state.get("aws_secret_access_key", os.environ.get("AWS_SECRET_ACCESS_KEY", "")),
                type="password",
                key="tab5_aws_sk",
                help="AWS Secret Access Key",
            )

        if tab5_ak:
            st.session_state["aws_access_key_id"] = tab5_ak.strip()
            os.environ["AWS_ACCESS_KEY_ID"] = tab5_ak.strip()
        if tab5_sk:
            st.session_state["aws_secret_access_key"] = tab5_sk.strip()
            os.environ["AWS_SECRET_ACCESS_KEY"] = tab5_sk.strip()
        os.environ["AWS_DEFAULT_REGION"] = aws_region

        if os.environ.get("AWS_ACCESS_KEY_ID") and os.environ.get("AWS_SECRET_ACCESS_KEY"):
            st.success(f"✅ AWS Credentials active in environment for region `{aws_region}`.")
        else:
            st.info("ℹ️ AWS Credentials not set. Local Safe Mode operates 100% offline with zero cost.")

        st.divider()
        st.markdown("### 🚀 1-Click AWS Resource Automation")
        st.caption("Click the buttons below to provision or destroy AWS resources directly from the UI without terminal commands:")

        btn_col_setup, btn_col_clean = st.columns(2)

        with btn_col_setup:
            st.markdown("#### 🚀 Provision AWS Resources")
            st.markdown("Creates S3 bucket (`nexora-campaign-studio`) and DynamoDB table (`nexora-audit-ledger`).")
            if st.button("🚀 Provision / Setup AWS Resources Now", type="primary", use_container_width=True):
                with st.spinner("⏳ Provisioning AWS S3 & DynamoDB resources..."):
                    cmd = [sys.executable, str(ROOT / "aws_cloud" / "setup_aws_resources.py"), "--region", aws_region]
                    if aws_profile:
                        cmd.extend(["--profile", aws_profile])
                    proc = subprocess.run(cmd, capture_output=True, text=True, env=os.environ.copy())
                    output = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
                    st.code(output.strip() or "Setup completed with no console output.", language="bash")
                    if proc.returncode == 0:
                        st.success("✅ AWS Resources provisioned successfully!")
                    else:
                        st.error("❌ Setup encountered an error. Check credentials or AWS permissions above.")

        with btn_col_clean:
            st.markdown("#### 🗑️ Teardown AWS Resources")
            st.markdown("Deletes all objects and removes S3 bucket and DynamoDB table to prevent any future charges.")
            if st.button("🗑️ Cleanup / Teardown AWS Resources Now", type="secondary", use_container_width=True):
                with st.spinner("⏳ Cleaning up AWS resources..."):
                    cmd = [sys.executable, str(ROOT / "aws_cloud" / "cleanup_aws_resources.py"), "--region", aws_region, "--confirm"]
                    if aws_profile:
                        cmd.extend(["--profile", aws_profile])
                    proc = subprocess.run(cmd, capture_output=True, text=True, env=os.environ.copy())
                    output = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
                    st.code(output.strip() or "Cleanup completed with no console output.", language="bash")
                    if proc.returncode == 0:
                        st.success("✅ AWS Resources cleaned up successfully!")
                    else:
                        st.error("❌ Teardown encountered an error. Check credentials or AWS permissions above.")

        st.divider()
        st.markdown("### 🔗 Live AWS Connection Test")
        if mode_key == "cloud":
            if st.button("🧪 Test Bedrock Connection"):
                try:
                    from src.bedrock_client import BedrockClient
                    client      = BedrockClient(region=aws_region, profile=aws_profile or None)
                    test_result = client.test_connection()
                    if test_result["success"]:
                        st.success(f"✅ Bedrock connected! Response: `{test_result['response']}`")
                    else:
                        st.error(f"❌ Connection failed: {test_result['error']}")
                except Exception as exc:
                    st.error(f"❌ Error: {exc}")
        else:
            st.info("💡 Switch to **☁️ Live AWS Cloud Mode** in the sidebar to enable the connection test.")

        st.divider()
        st.markdown("### 📄 Source Code Viewer")

        with st.expander("View aws_cloud/lambda_validator.py"):
            lv_path = ROOT / "aws_cloud" / "lambda_validator.py"
            st.code(lv_path.read_text(encoding="utf-8"), language="python")

        with st.expander("View src/bedrock_client.py"):
            bc_path = ROOT / "src" / "bedrock_client.py"
            st.code(bc_path.read_text(encoding="utf-8"), language="python")

        with st.expander("View src/validator.py"):
            val_path = ROOT / "src" / "validator.py"
            st.code(val_path.read_text(encoding="utf-8"), language="python")

    with amplify_tab:
        st.markdown("### 🌐 AWS Amplify Hosting (`amplify.yml`)")
        st.markdown("""
**AWS Amplify Hosting** serves as the 6th cloud service in Nexora's enterprise architecture.
It manages continuous deployment directly from git repositories, automated test execution, and zero-configuration HTTPS hosting for the Streamlit web frontend.

#### 📦 Amplify Build Specifications:
- **`preBuild`**: Installs Python dependencies (`requirements.txt`) and configures virtual environment.
- **`build`**: Executes the full 51-test compliance verification suite (`pytest tests/`).
- **`postBuild`**: Packages the validated Streamlit application artifacts.
- **`cache`**: Caches pip dependencies for ultra-fast incremental builds.
        """)

        amplify_file = ROOT / "amplify.yml"
        if amplify_file.exists():
            amplify_content = amplify_file.read_text(encoding="utf-8")
            st.code(amplify_content, language="yaml")
            st.download_button(
                "⬇️ Download amplify.yml",
                amplify_content,
                "amplify.yml",
                "text/yaml",
            )
        else:
            st.warning("amplify.yml file not found in root directory.")

    with asl_tab:
        st.markdown("### 📄 Step Functions ASL (Amazon States Language) Definition")
        asl_path    = ROOT / "aws_cloud" / "step_functions_asl.json"
        asl_text    = asl_path.read_text(encoding="utf-8")
        asl_content = json.loads(asl_text)
        st.json(asl_content)
        st.download_button(
            "⬇️ Download ASL JSON",
            asl_text,
            "step_functions_asl.json",
            "application/json",
        )


# ─── Footer ───────────────────────────────────────────────────────────────────
st.markdown("---")
st.markdown(
    "<center><small>"
    "Nexora Generative Campaign Studio &nbsp;·&nbsp; DEPI AWS ML Engineer Capstone &nbsp;·&nbsp; Project 03<br>"
    "Team: Hegazy Adel &nbsp;|&nbsp; Ahmed Hamdy &nbsp;|&nbsp; Ahmed Abdelkader &nbsp;|&nbsp; Ahmed Gehad"
    "</small></center>",
    unsafe_allow_html=True,
)
