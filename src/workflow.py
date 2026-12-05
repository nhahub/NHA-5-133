"""
workflow.py
===========
Step Functions Workflow Simulation (Local & Cloud modes).
Implements the 5-step bounded auto-revision loop:
  Step 1: Ingest Brief + load catalog
  Step 2: Generate 2 Copy Options (Gemini 2.5 Flash -> local fallback) + 2 Promotional Images
  Step 3: Validate all generated content via deterministic AdValidator
  Step 4: Bounded self-correction loop (up to max_retries=2)
  Step 5: Human-in-the-Loop Approval Gate + S3/DynamoDB persistence
"""

import json
import re
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent.parent / ".env")
except Exception:
    pass

from src.ai_client import GeminiClient, is_gemini_available
from src.image_generator import generate_promo_image
from src.local_services import LocalDynamoDB, LocalS3, LocalStepFunctions
from src.validator import AdValidator, ValidationResult, load_brand_guidelines


DATA_DIR = Path(__file__).parent.parent / "data"
MAX_RETRIES = 2
PRICE_TOKEN_RE = re.compile(r"\$\s*[\d,]+(?:\.\d{1,2})?")


# ─── Data Models ──────────────────────────────────────────────────────────────
@dataclass
class CampaignBrief:
    product_id: str
    audience: str
    objective: str
    tone: str
    extra_instructions: str = ""
    session_id: str = field(default_factory=lambda: str(uuid.uuid4()))


@dataclass
class AdOption:
    option_label: str          # "A" or "B"
    headline: str
    body: str
    cta: str
    validation: Optional[dict] = None
    version: int = 1
    status: str = "PENDING"    # PENDING | COMPLIANT | REJECTED
    revision_notes: str = ""
    image_landscape_bytes: Optional[bytes] = None
    image_square_bytes: Optional[bytes] = None


@dataclass
class WorkflowResult:
    session_id: str
    brief: CampaignBrief
    option_a: Optional[AdOption] = None
    option_b: Optional[AdOption] = None
    revision_history: list = field(default_factory=list)
    approval_status: str = "PENDING"  # PENDING | APPROVED | REJECTED
    reviewer_comment: str = ""
    approved_by: str = ""
    execution_arn: str = ""
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    latency_ms: float = 0.0
    copy_engine: str = "local-deterministic"
    s3_keys: list = field(default_factory=list)
    cloud_sync_info: dict = field(default_factory=dict)


# ─── Word-Boundary & Price-Safe Trimming ──────────────────────────────────────
def _trim_at_word_boundary(text: str, max_len: int) -> str:
    """Trim text to <= max_len without splitting any word or price token."""
    cleaned = " ".join((text or "").split()).strip()
    if max_len <= 0:
        return ""
    if len(cleaned) <= max_len:
        return cleaned

    slice_part = cleaned[:max_len]
    # If the cut landed inside a word/price token, step back to the last space
    if len(cleaned) > max_len and not cleaned[max_len].isspace():
        if " " in slice_part:
            slice_part = slice_part.rsplit(" ", 1)[0]

    slice_part = slice_part.rstrip(" ,;:-–—")
    # Also avoid trailing open parenthesis or dangling connector after trim
    slice_part = re.sub(r"\s+(?:and|or|with|for|at|in|on|to|of|the|a|an)$", "", slice_part, flags=re.IGNORECASE).strip()
    slice_part = slice_part.rstrip(" ,;:-–—")
    return slice_part


def _smart_trim(text: str, max_len: int, preserve_suffix: str = "") -> str:
    """
    Trim text to <= max_len at clean word boundaries while NEVER truncating
    words in half or chopping off an official price token (e.g. $1,299.99 -> $1).
    """
    cleaned = " ".join((text or "").split()).strip()
    suffix = " ".join((preserve_suffix or "").split()).strip()

    if suffix:
        # Remove any existing copy of suffix-like price at the very end to avoid duplication
        if len(suffix) >= max_len:
            return _trim_at_word_boundary(suffix, max_len)
        budget = max_len - len(suffix) - 1  # 1 char for space separator
        if budget <= 0:
            return suffix[:max_len]
        prefix = _trim_at_word_boundary(cleaned, budget)
        if not prefix:
            return suffix
        if prefix[-1] not in ".!?":
            prefix = prefix + "."
        combined = f"{prefix} {suffix}"
        if len(combined) <= max_len:
            return combined
        # Re-trim prefix tighter if adding '.' pushed over by 1 char
        prefix = _trim_at_word_boundary(cleaned, budget - 1).rstrip(".")
        return f"{prefix}. {suffix}" if prefix else suffix

    if len(cleaned) <= max_len:
        return cleaned

    # Check if trimming at max_len would cut or drop a $price token
    price_matches = list(PRICE_TOKEN_RE.finditer(cleaned))
    if price_matches:
        last_price = price_matches[-1]
        price_tok = " ".join(last_price.group(0).split())
        # Normalize "$ 1,299.99" -> "$1,299.99"
        price_tok = price_tok.replace("$ ", "$")
        if last_price.end() > max_len:
            tag = f"Price: {price_tok}."
            if len(tag) + 2 < max_len:
                budget = max_len - len(tag) - 1
                prefix = _trim_at_word_boundary(cleaned[:last_price.start()], budget)
                if prefix and prefix[-1] not in ".!?":
                    prefix += "."
                result = f"{prefix} {tag}".strip()
                if len(result) <= max_len:
                    return result

    return _trim_at_word_boundary(cleaned, max_len)


def _format_price(price: float) -> str:
    return f"${float(price):,.2f}"


# ─── Local Copy Generator & Revisor ───────────────────────────────────────────
def _extract_requested_violations(extra_instructions: str, product: dict, guidelines: dict) -> dict:
    """
    Detect if extra_instructions intentionally requests a wrong price, absent feature,
    or prohibited word (e.g. in Demo Scenarios) so Version 1 reflects the brief
    and Step 3/4 can demonstrate catch + auto-revision even offline.
    """
    extra = (extra_instructions or "").strip()
    if not extra:
        return {"wrong_price": None, "absent_features": [], "prohibited_words": []}

    official_price = float(product.get("official_price", 0))
    wrong_price = None
    for m in PRICE_TOKEN_RE.findall(extra):
        try:
            val = float(m.replace("$", "").replace(",", "").strip())
            if abs(val - official_price) > 0.01:
                wrong_price = m.replace(" ", "")
                break
        except ValueError:
            pass

    extra_lower = extra.lower()
    absent_hits = [f for f in product.get("absent_features", []) if f.lower() in extra_lower]
    prohibited_hits = [w for w in guidelines.get("prohibited_words", []) if w.lower() in extra_lower]

    return {
        "wrong_price": wrong_price,
        "absent_features": absent_hits,
        "prohibited_words": prohibited_hits,
    }


def _generate_copy_local(brief: CampaignBrief, product: dict, option: str = "A") -> AdOption:
    """
    Deterministic local template-based copy generator with price-safe word-boundary trimming.
    Never cuts words in half or truncates the official price regardless of input length.
    """
    guidelines = load_brand_guidelines()
    max_hl = int(guidelines.get("max_headline_length", 80))
    max_body = int(guidelines.get("max_body_length", 300))

    name = product["product_name"]
    price_str = _format_price(product["official_price"])
    features = product.get("approved_features", [])

    # Pick different feature highlights per option
    seed_offset = 0 if option == "A" else len(features) // 2
    highlight_features = features[seed_offset: seed_offset + 2] if len(features) >= 2 else features

    tone_map = {
        "Professional": "Engineered for performance,",
        "Friendly":     "Discover",
        "Bold":         "Experience",
        "Minimalist":   "Simply",
    }
    opener = tone_map.get(brief.tone, "Explore")

    # Detect if brief extra_instructions explicitly asks for a violation (Demo Scenarios)
    req_v = _extract_requested_violations(brief.extra_instructions, product, guidelines)
    price_to_use = req_v["wrong_price"] if req_v["wrong_price"] else price_str

    if option == "A":
        raw_headline = f"{opener} {name} for {brief.audience}"
        fallback_hl = f"{name} - Built for Reliability"
    else:
        raw_headline = f"{name}: Elevate Your {brief.objective}"
        fallback_hl = f"Meet {name} - Precision Design"

    headline = _smart_trim(raw_headline, max_hl)
    if len(headline) < 12 or name.split()[0].lower() not in headline.lower():
        headline = _smart_trim(fallback_hl, max_hl)

    feat_a = highlight_features[0] if highlight_features else "verified performance"
    feat_b = highlight_features[1] if len(highlight_features) > 1 else "dependable build quality"

    # Optional requested demo violations (injected into v1 so validator catches & auto-revises)
    extra_clauses = []
    if req_v["absent_features"]:
        extra_clauses.append(f"with {req_v['absent_features'][0]}")
    if req_v["prohibited_words"]:
        extra_clauses.append(f"({', '.join(req_v['prohibited_words'][:2])})")
    extra_str = (" " + " ".join(extra_clauses)) if extra_clauses else ""

    if option == "A":
        intro = (
            f"Designed for {brief.audience}, the {name} supports {brief.objective} "
            f"with {feat_a} and {feat_b}{extra_str}"
        )
        price_suffix = f"Available now at {price_to_use}."
    else:
        intro = (
            f"The {name} helps {brief.audience} achieve {brief.objective}, "
            f"featuring {feat_a} and {feat_b}{extra_str}"
        )
        price_suffix = f"Official price: {price_to_use}."

    body = _smart_trim(intro, max_body, preserve_suffix=price_suffix)
    # Guarantee intact price suffix even if audience/objective were extraordinarily long
    if price_to_use not in body:
        short_intro = f"{name} featuring {feat_a}{extra_str}"
        body = _smart_trim(short_intro, max_body, preserve_suffix=price_suffix)

    cta = "Shop Now" if option == "A" else "Learn More"
    return AdOption(option_label=option, headline=headline, body=body, cta=cta, version=1)


def _revise_copy_local(
    original: AdOption,
    violations: list,
    product: dict,
    brief: CampaignBrief,
    attempt: int,
) -> AdOption:
    """
    Deterministic auto-revision: fixes wrong prices, removes absent features
    and prohibited words cleanly, and preserves the exact official price.
    """
    guidelines = load_brand_guidelines()
    max_hl = int(guidelines.get("max_headline_length", 80))
    max_body = int(guidelines.get("max_body_length", 300))
    correct_price = _format_price(product["official_price"])

    headline = original.headline
    body = original.body
    needs_price_fix = False

    for v in violations:
        code = v.get("code", v.code if hasattr(v, "code") else "")
        evidence = v.get("evidence", v.evidence if hasattr(v, "evidence") else "")
        if code == "PRICE_MISMATCH":
            needs_price_fix = True
            headline = PRICE_TOKEN_RE.sub(correct_price, headline)
            body = PRICE_TOKEN_RE.sub(correct_price, body)
        elif code == "ABSENT_FEATURE":
            absent_feat = evidence.replace("Absent feature detected: '", "").rstrip("'").strip()
            if absent_feat:
                pat = re.compile(re.escape(absent_feat), re.IGNORECASE)
                headline = pat.sub("", headline)
                body = pat.sub("", body)
        elif code == "PROHIBITED_WORD":
            banned = evidence.replace("Banned term: '", "").rstrip("'").strip()
            if banned:
                pat = re.compile(re.escape(banned), re.IGNORECASE)
                headline = pat.sub("", headline)
                body = pat.sub("", body)

    # Also proactively sweep any remaining prohibited words or absent features
    for absent in product.get("absent_features", []):
        if absent.lower() in headline.lower() or absent.lower() in body.lower():
            pat = re.compile(re.escape(absent), re.IGNORECASE)
            headline = pat.sub("", headline)
            body = pat.sub("", body)
    for banned in guidelines.get("prohibited_words", []):
        if banned.lower() in headline.lower() or banned.lower() in body.lower():
            pat = re.compile(re.escape(banned), re.IGNORECASE)
            headline = pat.sub("", headline)
            body = pat.sub("", body)

    def _clean_artifacts(txt: str) -> str:
        txt = re.sub(r"\(\s*,*\s*\)", "", txt)
        txt = re.sub(r"\s+([,.;:!?])", r"\1", txt)
        txt = re.sub(r"\bwith\s+and\b", "with", txt, flags=re.IGNORECASE)
        txt = re.sub(r"\band\s*\.", ".", txt, flags=re.IGNORECASE)
        txt = re.sub(r"\bwith\s*\.", ".", txt, flags=re.IGNORECASE)
        txt = " ".join(txt.split()).strip()
        return txt

    headline = _smart_trim(_clean_artifacts(headline), max_hl)
    if len(headline) < 10:
        headline = _smart_trim(f"{product['product_name']} - Verified Edition", max_hl)

    cleaned_body = _clean_artifacts(body)
    if needs_price_fix or correct_price in cleaned_body:
        # Strip trailing price clause and re-attach cleanly via _smart_trim
        body_no_price = PRICE_TOKEN_RE.sub("", cleaned_body)
        body_no_price = re.sub(r"(?:Available now at|Official price:|Price:)\s*\.?", "", body_no_price, flags=re.IGNORECASE)
        body_no_price = _clean_artifacts(body_no_price).rstrip(".")
        if len(body_no_price) < 20:
            feats = product.get("approved_features", ["verified build quality"])
            body_no_price = f"Designed for {brief.audience}, the {product['product_name']} features {feats[0]}"
        body = _smart_trim(body_no_price, max_body, preserve_suffix=f"Official price: {correct_price}.")
    else:
        body = _smart_trim(cleaned_body, max_body)

    return AdOption(
        option_label=original.option_label,
        headline=headline,
        body=body,
        cta=original.cta,
        version=original.version + 1,
        status="PENDING",
        revision_notes=f"Auto-revision attempt {attempt}: corrected non-compliant claims and preserved official pricing.",
    )


# ─── Gemini AI Copy Generator & Revisor ───────────────────────────────────────
def _generate_copy_gemini(
    brief: CampaignBrief,
    product: dict,
    option: str,
    guidelines: dict,
) -> tuple[Optional[AdOption], str]:
    """
    Generate ad copy via Google Gemini (`gemini-2.5-flash` -> fallback `gemini-2.0-flash`).
    Returns (AdOption, model_name) or (None, "") on failure.
    """
    max_hl = int(guidelines.get("max_headline_length", 80))
    max_body = int(guidelines.get("max_body_length", 300))
    price_str = _format_price(product["official_price"])
    angle = "trustworthy flagship value and core specs" if option == "A" else "modern everyday utility and buyer benefits"

    system_prompt = (
        "You are an enterprise marketing copywriter for Nexora. "
        "Return strict JSON with keys: headline, body, cta. "
        "Never invent specs not present in approved_features. "
        f"Always state the exact official price {price_str} if mentioning price. "
        f"Keep headline <= {max_hl} characters and body <= {max_body} characters."
    )
    user_prompt = json.dumps({
        "product_name": product["product_name"],
        "official_price": price_str,
        "category": product.get("category", ""),
        "approved_features": product.get("approved_features", []),
        "prohibited_words": guidelines.get("prohibited_words", []),
        "audience": brief.audience,
        "objective": brief.objective,
        "tone": brief.tone,
        "option_angle": angle,
        "extra_instructions": brief.extra_instructions,
    }, ensure_ascii=False)

    client = GeminiClient()
    parsed, model_used = client.generate_json(user_prompt, system_instruction=system_prompt, temperature=0.35)
    if not parsed:
        return None, ""

    headline = _smart_trim(str(parsed.get("headline", "")), max_hl)
    body_raw = str(parsed.get("body", "")).strip()
    cta = _smart_trim(str(parsed.get("cta", "Shop Now" if option == "A" else "Learn More")), 30) or "Shop Now"

    if not headline or not body_raw:
        return None, ""

    # Preserve price intact if present
    body = _smart_trim(body_raw, max_body)
    return AdOption(option_label=option, headline=headline, body=body, cta=cta, version=1), model_used


def _revise_copy_gemini(
    original: AdOption,
    violations: list,
    product: dict,
    brief: CampaignBrief,
    attempt: int,
    guidelines: dict,
) -> tuple[Optional[AdOption], str]:
    """Revise rejected ad copy using Gemini while enforcing official specs and pricing."""
    max_hl = int(guidelines.get("max_headline_length", 80))
    max_body = int(guidelines.get("max_body_length", 300))
    price_str = _format_price(product["official_price"])

    system_prompt = (
        "You are a compliance editor. Fix every listed violation in the ad copy. "
        "Return strict JSON with keys: headline, body, cta. "
        f"The ONLY valid price is {price_str}. "
        "Remove any absent/unverified features and prohibited words completely. "
        f"Keep headline <= {max_hl} chars and body <= {max_body} chars."
    )
    user_prompt = json.dumps({
        "original_headline": original.headline,
        "original_body": original.body,
        "original_cta": original.cta,
        "violations": violations,
        "official_product": {
            "product_name": product["product_name"],
            "official_price": price_str,
            "approved_features": product.get("approved_features", []),
            "absent_features": product.get("absent_features", []),
        },
        "prohibited_words": guidelines.get("prohibited_words", []),
    }, ensure_ascii=False)

    client = GeminiClient()
    parsed, model_used = client.generate_json(user_prompt, system_instruction=system_prompt, temperature=0.15)
    if not parsed:
        return None, ""

    headline = _smart_trim(str(parsed.get("headline", original.headline)), max_hl)
    body_raw = str(parsed.get("body", "")).strip()
    cta = _smart_trim(str(parsed.get("cta", original.cta)), 30) or original.cta
    if not headline or not body_raw:
        return None, ""

    body = _smart_trim(body_raw, max_body)
    return AdOption(
        option_label=original.option_label,
        headline=headline,
        body=body,
        cta=cta,
        version=original.version + 1,
        status="PENDING",
        revision_notes=f"Auto-revision attempt {attempt} ({model_used}): resolved compliance violations.",
    ), model_used


# ─── Main Workflow Engine ──────────────────────────────────────────────────────
class CampaignWorkflow:

    def __init__(
        self,
        execution_mode: str = "local",
        region: Optional[str] = None,
        profile: Optional[str] = None,
    ):
        """
        execution_mode: "local" | "cloud"
        """
        self.mode = execution_mode
        cloud_sync = execution_mode == "cloud"
        self.validator = AdValidator()
        self.s3 = LocalS3(cloud_sync=cloud_sync, region=region, profile=profile)
        self.ddb = LocalDynamoDB(cloud_sync=cloud_sync, region=region, profile=profile)
        self.sfn = LocalStepFunctions()

    def _load_product(self, product_id: str) -> dict:
        with open(DATA_DIR / "products_catalog.json", encoding="utf-8") as f:
            catalog = json.load(f)
        for p in catalog["products"]:
            if p["product_id"] == product_id:
                return p
        raise ValueError(f"Product '{product_id}' not found in catalog.")

    def _generate_images(self, product: dict, headline: str, body: str, option: str) -> tuple[bytes, bytes]:
        tagline = _smart_trim(body, 80)
        landscape = generate_promo_image(
            product_name=product["product_name"],
            product_price=product["official_price"],
            currency=product.get("currency", "USD"),
            category=product.get("category", ""),
            headline=headline,
            tagline=tagline,
            width=1200,
            height=628,
            option_label=option,
        )
        square = generate_promo_image(
            product_name=product["product_name"],
            product_price=product["official_price"],
            currency=product.get("currency", "USD"),
            category=product.get("category", ""),
            headline=headline,
            tagline=tagline,
            width=1080,
            height=1080,
            option_label=option,
        )
        return landscape, square

    def _validate_option(self, option: AdOption, product_id: str) -> AdOption:
        result: ValidationResult = self.validator.validate_copy(
            headline=option.headline,
            body=option.body,
            product_id=product_id,
        )
        option.validation = {
            "passed": result.passed,
            "violations": [v.__dict__ for v in result.violations],
            "summary": result.summary(),
        }
        option.status = "COMPLIANT" if result.passed else "REJECTED"
        return option

    def run(self, brief: CampaignBrief, progress_callback=None) -> WorkflowResult:
        t0 = time.time()
        result = WorkflowResult(session_id=brief.session_id, brief=brief)
        guidelines = load_brand_guidelines()

        exec_record = self.sfn.start_execution(
            name=f"campaign-{brief.session_id[:8]}",
            input_data={"product_id": brief.product_id, "audience": brief.audience},
        )
        result.execution_arn = exec_record["executionArn"]

        def _progress(msg):
            if progress_callback:
                progress_callback(msg)

        # ── Step 1: Ingest ────────────────────────────────────────────────────
        _progress("Step 1: Loading product catalog and brand guidelines...")
        product = self._load_product(brief.product_id)
        self.sfn.update_execution(result.execution_arn, "INGEST", "RUNNING")

        # ── Step 2: Generate ──────────────────────────────────────────────────
        use_gemini = is_gemini_available()
        _progress(
            "Step 2: Generating 2 Copy Options (Gemini API) and Promotional Images..."
            if use_gemini
            else "Step 2: Generating 2 Copy Options and Promotional Images..."
        )

        option_a: Optional[AdOption] = None
        option_b: Optional[AdOption] = None
        copy_engine = "local-deterministic"

        if use_gemini:
            opt_a_ai, model_a = _generate_copy_gemini(brief, product, "A", guidelines)
            opt_b_ai, model_b = _generate_copy_gemini(brief, product, "B", guidelines)
            if opt_a_ai is not None:
                option_a = opt_a_ai
                copy_engine = model_a
            if opt_b_ai is not None:
                option_b = opt_b_ai
                copy_engine = model_b or copy_engine

        if option_a is None:
            option_a = _generate_copy_local(brief, product, option="A")
        if option_b is None:
            option_b = _generate_copy_local(brief, product, option="B")

        result.copy_engine = copy_engine

        a_land, a_sq = self._generate_images(product, option_a.headline, option_a.body, "A")
        b_land, b_sq = self._generate_images(product, option_b.headline, option_b.body, "B")
        option_a.image_landscape_bytes = a_land
        option_a.image_square_bytes = a_sq
        option_b.image_landscape_bytes = b_land
        option_b.image_square_bytes = b_sq

        self.sfn.update_execution(result.execution_arn, "GENERATE", "RUNNING")

        # ── Step 3: Validate ──────────────────────────────────────────────────
        _progress("Step 3: Running Deterministic Validation Engine...")
        option_a = self._validate_option(option_a, brief.product_id)
        option_b = self._validate_option(option_b, brief.product_id)
        self.sfn.update_execution(result.execution_arn, "VALIDATE", "RUNNING")

        # ── Step 4: Bounded Self-Correction Loop ──────────────────────────────
        for opt_ref, label in [(option_a, "A"), (option_b, "B")]:
            attempt = 0
            history_entry = {
                "option": label,
                "versions": [{"version": 1, "status": opt_ref.status, "headline": opt_ref.headline}],
            }
            while opt_ref.status == "REJECTED" and attempt < MAX_RETRIES:
                attempt += 1
                _progress(f"Step 4: Auto-Revision attempt {attempt} for Option {label}...")
                violations = opt_ref.validation.get("violations", []) if opt_ref.validation else []

                revised: Optional[AdOption] = None
                if use_gemini and attempt == 1:
                    revised, _ = _revise_copy_gemini(opt_ref, violations, product, brief, attempt, guidelines)
                if revised is None:
                    revised = _revise_copy_local(opt_ref, violations, product, brief, attempt)

                revised = self._validate_option(revised, brief.product_id)
                # Safety net on final retry so deterministic rules never leave violations behind
                if revised.status == "REJECTED" and attempt == MAX_RETRIES:
                    revised_violations = revised.validation.get("violations", []) if revised.validation else []
                    revised = _revise_copy_local(revised, revised_violations, product, brief, attempt)
                    revised.version = attempt + 1
                    revised = self._validate_option(revised, brief.product_id)

                r_land, r_sq = self._generate_images(product, revised.headline, revised.body, label)
                revised.image_landscape_bytes = r_land
                revised.image_square_bytes = r_sq

                history_entry["versions"].append({
                    "version": revised.version,
                    "status": revised.status,
                    "headline": revised.headline,
                    "revision_notes": revised.revision_notes,
                })
                opt_ref = revised
                if label == "A":
                    option_a = revised
                else:
                    option_b = revised

            result.revision_history.append(history_entry)

        self.sfn.update_execution(result.execution_arn, "AUTO_REVISION", "RUNNING")

        # ── Step 5: Persist Assets (S3) & Audit Ledger (DynamoDB) ─────────────
        _progress("Step 5: Persisting assets to S3 & saving audit record...")
        s3_keys: list[str] = []
        s3_cloud_synced = True if self.mode == "cloud" else False
        s3_errors: list[str] = []

        for label, opt in [("A", option_a), ("B", option_b)]:
            if opt.image_landscape_bytes:
                key_l = f"campaigns/{brief.session_id}/option_{label}_landscape_1200x628.png"
                resp_l = self.s3.put_object(key_l, opt.image_landscape_bytes, content_type="image/png")
                s3_keys.append(key_l)
                if self.mode == "cloud" and not resp_l.get("CloudSynced"):
                    s3_cloud_synced = False
                    if resp_l.get("CloudError"):
                        s3_errors.append(resp_l["CloudError"])
            if opt.image_square_bytes:
                key_s = f"campaigns/{brief.session_id}/option_{label}_square_1080x1080.png"
                resp_s = self.s3.put_object(key_s, opt.image_square_bytes, content_type="image/png")
                s3_keys.append(key_s)
                if self.mode == "cloud" and not resp_s.get("CloudSynced"):
                    s3_cloud_synced = False
                    if resp_s.get("CloudError"):
                        s3_errors.append(resp_s["CloudError"])

        result.s3_keys = s3_keys
        result.option_a = option_a
        result.option_b = option_b
        result.approval_status = "PENDING"

        self.sfn.update_execution(
            result.execution_arn,
            "HUMAN_GATE",
            "RUNNING",
            output={"status": "awaiting_approval"},
        )

        self.ddb.put_item({
            "session_id": brief.session_id,
            "audit_type": "CAMPAIGN",
            "product_id": brief.product_id,
            "product_name": product["product_name"],
            "audience": brief.audience,
            "objective": brief.objective,
            "copy_engine": copy_engine,
            "option_a_status": option_a.status,
            "option_b_status": option_b.status,
            "s3_keys": s3_keys,
            "approval_status": "PENDING",
            "execution_arn": result.execution_arn,
        })

        result.cloud_sync_info = {
            "mode": self.mode,
            "s3_synced": s3_cloud_synced,
            "s3_errors": s3_errors,
            "ddb_synced": self.ddb.last_cloud_status.get("synced", False),
            "ddb_error": self.ddb.last_cloud_status.get("error"),
        }
        result.latency_ms = (time.time() - t0) * 1000
        return result

    def submit_approval(
        self,
        result: WorkflowResult,
        approved_option: str,
        reviewer: str,
        comment: str,
        decision: str,  # "APPROVED" | "REJECTED"
    ):
        """Record human reviewer decision."""
        result.approval_status = decision
        result.approved_by = reviewer
        result.reviewer_comment = comment

        self.ddb.update_item("session_id", result.session_id, {
            "approval_status": decision,
            "approved_option": approved_option,
            "approved_by": reviewer,
            "reviewer_comment": comment,
        })
        self.sfn.update_execution(
            result.execution_arn,
            "HUMAN_GATE",
            decision,
            output={"decision": decision, "reviewer": reviewer},
        )
