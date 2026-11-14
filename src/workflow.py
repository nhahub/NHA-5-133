"""
workflow.py
===========
Step Functions Workflow Simulation (Local & Cloud modes).
Implements the 5-step bounded auto-revision loop described in PROJECT.md.

Step 1: Ingest Brief + load catalog
Step 2: Generate 2 Copy Options + 2 Promotional Images
Step 3: Validate all generated content
Step 4: Bounded self-correction loop (up to max_retries=2)
Step 5: Human-in-the-Loop Approval Gate
"""

import json
import uuid
import random
import textwrap
from datetime import datetime, timezone
from pathlib import Path
from dataclasses import dataclass, field, asdict
from typing import Optional

from src.validator import AdValidator, ValidationResult
from src.image_generator import generate_promo_image
from src.local_services import LocalS3, LocalDynamoDB, LocalStepFunctions


DATA_DIR = Path(__file__).parent.parent / "data"
MAX_RETRIES = 2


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


# ─── Local Copy Generator ─────────────────────────────────────────────────────
def _generate_copy_local(brief: CampaignBrief, product: dict, option: str = "A") -> AdOption:
    """
    Deterministic local template-based copy generator.
    In Local Safe Mode this replaces Bedrock.
    """
    name = product["product_name"]
    price = product["official_price"]
    currency = product.get("currency", "USD")
    features = product.get("approved_features", [])
    price_str = f"${price:,.2f}"

    # Pick different feature highlights per option
    seed_offset = 0 if option == "A" else len(features) // 2
    highlight_features = features[seed_offset: seed_offset + 3] if len(features) >= 3 else features

    tone_map = {
        "Professional": "Engineered for performance and reliability,",
        "Friendly":     "Discover the joy of",
        "Bold":         "Unleash the power of",
        "Minimalist":   "Simply",
    }
    opener = tone_map.get(brief.tone, "Experience")

    headline_templates = [
        f"{opener} {name} – Built for {brief.audience}",
        f"Elevate Your {brief.objective} with {name}",
        f"{name}: The {brief.audience}'s Choice for {brief.objective}",
        f"Meet {name} – Precision Meets Performance",
    ]
    body_templates = [
        (
            f"Designed for {brief.audience}, the {name} delivers {highlight_features[0] if highlight_features else 'outstanding performance'}. "
            f"Whether your goal is {brief.objective}, every detail has been crafted with you in mind. "
            f"Featuring {', '.join(highlight_features[:2])} and more — available now at {price_str}."
        ),
        (
            f"The {name} redefines what {brief.audience} can expect from {brief.objective}. "
            f"With {highlight_features[0] if highlight_features else 'cutting-edge technology'} and {highlight_features[1] if len(highlight_features) > 1 else 'premium build quality'}, "
            f"it's an investment in quality that pays dividends daily. Price: {price_str}."
        ),
    ]

    idx = 0 if option == "A" else 1
    headline = headline_templates[idx % len(headline_templates)]
    body = body_templates[idx % len(body_templates)]
    cta = "Shop Now" if option == "A" else "Learn More"

    # Trim to brand limits
    headline = headline[:80]
    body = body[:300]

    return AdOption(option_label=option, headline=headline, body=body, cta=cta, version=1)


def _revise_copy_local(
    original: AdOption,
    violations: list,
    product: dict,
    brief: CampaignBrief,
    attempt: int,
) -> AdOption:
    """
    Auto-revision: strips violating claims, corrects price, removes banned words.
    """
    from src.validator import load_brand_guidelines

    guidelines = load_brand_guidelines()
    prohibited = [w.lower() for w in guidelines.get("prohibited_words", [])]

    headline = original.headline
    body = original.body

    for v in violations:
        code = v.get("code", v.code if hasattr(v, "code") else "")
        if code == "PRICE_MISMATCH":
            import re
            correct_price = f"${product['official_price']:,.2f}"
            headline = re.sub(r'\$[\d,]+(?:\.\d{1,2})?', correct_price, headline)
            body = re.sub(r'\$[\d,]+(?:\.\d{1,2})?', correct_price, body)
        elif code == "ABSENT_FEATURE":
            evidence = v.get("evidence", v.evidence if hasattr(v, "evidence") else "")
            absent_feat = evidence.replace("Absent feature detected: '", "").replace("'", "").strip()
            headline = headline.replace(absent_feat, "[feature removed]")
            body = body.replace(absent_feat, "[feature removed]")
        elif code == "PROHIBITED_WORD":
            evidence = v.get("evidence", v.evidence if hasattr(v, "evidence") else "")
            banned = evidence.replace("Banned term: '", "").replace("'", "").strip()
            headline = headline.replace(banned, "")
            body = body.replace(banned, "")

    # Clean up
    headline = " ".join(headline.split()).strip()
    body = " ".join(body.split()).strip()
    headline = headline[:80]
    body = body[:300]

    return AdOption(
        option_label=original.option_label,
        headline=headline,
        body=body,
        cta=original.cta,
        version=original.version + 1,
        status="PENDING",
        revision_notes=f"Auto-revision attempt {attempt}: stripped violating claims.",
    )


# ─── Main Workflow Engine ──────────────────────────────────────────────────────
class CampaignWorkflow:

    def __init__(self, execution_mode: str = "local"):
        """
        execution_mode: "local" | "cloud"
        """
        self.mode = execution_mode
        self.validator = AdValidator()
        self.s3 = LocalS3()
        self.ddb = LocalDynamoDB()
        self.sfn = LocalStepFunctions()

    def _load_product(self, product_id: str) -> dict:
        with open(DATA_DIR / "products_catalog.json", encoding="utf-8") as f:
            catalog = json.load(f)
        for p in catalog["products"]:
            if p["product_id"] == product_id:
                return p
        raise ValueError(f"Product '{product_id}' not found in catalog.")

    def _generate_images(self, product: dict, headline: str, body: str, option: str) -> tuple[bytes, bytes]:
        landscape = generate_promo_image(
            product_name=product["product_name"],
            product_price=product["official_price"],
            currency=product.get("currency", "USD"),
            category=product.get("category", ""),
            headline=headline,
            tagline=body[:80],
            width=1200, height=628,
            option_label=option,
        )
        square = generate_promo_image(
            product_name=product["product_name"],
            product_price=product["official_price"],
            currency=product.get("currency", "USD"),
            category=product.get("category", ""),
            headline=headline,
            tagline=body[:80],
            width=1080, height=1080,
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
        import time
        t0 = time.time()

        result = WorkflowResult(session_id=brief.session_id, brief=brief)

        # Start Step Functions execution record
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
        _progress("Step 2: Generating 2 Copy Options and Promotional Images...")
        option_a = _generate_copy_local(brief, product, option="A")
        option_b = _generate_copy_local(brief, product, option="B")

        # Generate images
        a_land, a_sq = self._generate_images(product, option_a.headline, option_a.body, "A")
        b_land, b_sq = self._generate_images(product, option_b.headline, option_b.body, "B")
        option_a.image_landscape_bytes = a_land
        option_a.image_square_bytes    = a_sq
        option_b.image_landscape_bytes = b_land
        option_b.image_square_bytes    = b_sq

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
                "versions": [{"version": 1, "status": opt_ref.status, "headline": opt_ref.headline}]
            }
            while opt_ref.status == "REJECTED" and attempt < MAX_RETRIES:
                attempt += 1
                _progress(f"Step 4: Auto-Revision attempt {attempt} for Option {label}...")
                violations = opt_ref.validation.get("violations", []) if opt_ref.validation else []
                revised = _revise_copy_local(opt_ref, violations, product, brief, attempt)
                revised = self._validate_option(revised, brief.product_id)
                # Re-generate images for revised copy
                r_land, r_sq = self._generate_images(product, revised.headline, revised.body, label)
                revised.image_landscape_bytes = r_land
                revised.image_square_bytes    = r_sq
                history_entry["versions"].append({
                    "version": revised.version,
                    "status": revised.status,
                    "headline": revised.headline,
                    "revision_notes": revised.revision_notes,
                })
                if label == "A":
                    option_a = revised
                else:
                    option_b = revised

            result.revision_history.append(history_entry)

        self.sfn.update_execution(result.execution_arn, "AUTO_REVISION", "RUNNING")

        # ── Step 5: Human-in-the-Loop Gate ────────────────────────────────────
        _progress("Step 5: Workflow complete. Awaiting Human-in-the-Loop approval...")
        result.option_a = option_a
        result.option_b = option_b
        result.approval_status = "PENDING"

        self.sfn.update_execution(result.execution_arn, "HUMAN_GATE", "RUNNING",
                                  output={"status": "awaiting_approval"})

        # Save to audit ledger (DynamoDB local)
        self.ddb.put_item({
            "session_id": brief.session_id,
            "product_id": brief.product_id,
            "audience": brief.audience,
            "objective": brief.objective,
            "option_a_status": option_a.status,
            "option_b_status": option_b.status,
            "approval_status": "PENDING",
            "execution_arn": result.execution_arn,
        })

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
        self.sfn.update_execution(result.execution_arn, "HUMAN_GATE", decision,
                                  output={"decision": decision, "reviewer": reviewer})
