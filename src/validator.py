"""
validator.py
============
Independent Deterministic Validation Engine.
Never relies on an LLM to check compliance.
Checks:
  1. Price Accuracy
  2. Feature Grounding (Anti-Hallucination)
  3. Prohibited Lexicon
  4. Formatting & Image Technical QA
"""

import re
import json
from pathlib import Path
from dataclasses import dataclass, field
from typing import Optional
from PIL import Image


# ─── Data Paths ────────────────────────────────────────────────────────────────
DATA_DIR = Path(__file__).parent.parent / "data"


def load_products() -> dict:
    with open(DATA_DIR / "products_catalog.json", encoding="utf-8") as f:
        catalog = json.load(f)
    return {p["product_id"]: p for p in catalog["products"]}


def load_brand_guidelines() -> dict:
    with open(DATA_DIR / "brand_guidelines.json", encoding="utf-8") as f:
        return json.load(f)


# ─── Result Types ──────────────────────────────────────────────────────────────
@dataclass
class ViolationDetail:
    code: str          # e.g. "PRICE_MISMATCH", "ABSENT_FEATURE", "PROHIBITED_WORD"
    severity: str      # "ERROR" | "WARNING"
    message: str
    evidence: str = ""


@dataclass
class ValidationResult:
    passed: bool
    violations: list[ViolationDetail] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def summary(self) -> str:
        if self.passed:
            return "✅ COMPLIANT – All checks passed."
        lines = ["❌ NON-COMPLIANT – Violations found:"]
        for v in self.violations:
            lines.append(f"  [{v.severity}] {v.code}: {v.message}")
            if v.evidence:
                lines.append(f"    Evidence: {v.evidence}")
        return "\n".join(lines)


# ─── Core Validator ────────────────────────────────────────────────────────────
class AdValidator:
    """
    Deterministic rule-based validator.
    Instantiate once; call validate_copy() and/or validate_image() as needed.
    """

    def __init__(self, products: Optional[dict] = None, guidelines: Optional[dict] = None):
        self.products = products or load_products()
        self.guidelines = guidelines or load_brand_guidelines()

    # ── 1. Price Accuracy ──────────────────────────────────────────────────────
    def check_price_accuracy(self, copy_text: str, product_id: str) -> list[ViolationDetail]:
        violations = []
        product = self.products.get(product_id)
        if not product:
            return violations

        official_price = product["official_price"]
        # Extract all dollar amounts from the text
        price_pattern = r'\$\s*([\d,]+(?:\.\d{1,2})?)'
        found_prices = re.findall(price_pattern, copy_text)
        found_prices_float = []
        for p in found_prices:
            try:
                found_prices_float.append(float(p.replace(",", "")))
            except ValueError:
                pass

        if found_prices_float:
            for fp in found_prices_float:
                if abs(fp - official_price) > 0.01:
                    violations.append(ViolationDetail(
                        code="PRICE_MISMATCH",
                        severity="ERROR",
                        message=(
                            f"Ad copy states price ${fp:.2f} but official price is "
                            f"${official_price:.2f} for '{product['product_name']}'."
                        ),
                        evidence=f"Found in text: ${fp:.2f}"
                    ))
        return violations

    # ── 2. Feature Grounding (Anti-Hallucination) ──────────────────────────────
    def check_feature_grounding(self, copy_text: str, product_id: str) -> list[ViolationDetail]:
        violations = []
        product = self.products.get(product_id)
        if not product:
            return violations

        copy_lower = copy_text.lower()
        for absent in product.get("absent_features", []):
            if absent.lower() in copy_lower:
                violations.append(ViolationDetail(
                    code="ABSENT_FEATURE",
                    severity="ERROR",
                    message=(
                        f"Ad copy references '{absent}' which is NOT a feature of "
                        f"'{product['product_name']}'. This is a hallucinated claim."
                    ),
                    evidence=f"Absent feature detected: '{absent}'"
                ))
        return violations

    # ── 3. Prohibited Lexicon ──────────────────────────────────────────────────
    def check_prohibited_words(self, copy_text: str) -> list[ViolationDetail]:
        violations = []
        copy_lower = copy_text.lower()
        for word in self.guidelines.get("prohibited_words", []):
            if word.lower() in copy_lower:
                violations.append(ViolationDetail(
                    code="PROHIBITED_WORD",
                    severity="ERROR",
                    message=f"Ad copy contains prohibited word/phrase: '{word}'.",
                    evidence=f"Banned term: '{word}'"
                ))
        return violations

    # ── 4. Formatting QA ───────────────────────────────────────────────────────
    def check_formatting(self, headline: str, body: str) -> list[ViolationDetail]:
        violations = []
        max_hl = self.guidelines.get("max_headline_length", 80)
        max_body = self.guidelines.get("max_body_length", 300)

        if len(headline) > max_hl:
            violations.append(ViolationDetail(
                code="HEADLINE_TOO_LONG",
                severity="WARNING",
                message=f"Headline is {len(headline)} chars, exceeds max {max_hl}.",
                evidence=headline[:60] + "..."
            ))
        if len(body) > max_body:
            violations.append(ViolationDetail(
                code="BODY_TOO_LONG",
                severity="WARNING",
                message=f"Body copy is {len(body)} chars, exceeds max {max_body}.",
                evidence=body[:80] + "..."
            ))
        return violations

    # ── 5. Image Technical QA ─────────────────────────────────────────────────
    def check_image(self, image_path: str) -> list[ViolationDetail]:
        violations = []
        try:
            img = Image.open(image_path)
            width, height = img.size
            fmt = img.format  # "PNG" or "JPEG"

            allowed_dims = self.guidelines.get("required_image_dimensions", [])
            allowed_formats = self.guidelines.get("allowed_image_formats", ["PNG", "JPEG"])

            if fmt not in allowed_formats:
                violations.append(ViolationDetail(
                    code="INVALID_IMAGE_FORMAT",
                    severity="ERROR",
                    message=f"Image format '{fmt}' not in allowed formats {allowed_formats}.",
                    evidence=str(image_path)
                ))

            dim_matched = any(
                width == d[0] and height == d[1]
                for d in allowed_dims
            )
            if not dim_matched:
                violations.append(ViolationDetail(
                    code="INVALID_IMAGE_DIMENSIONS",
                    severity="ERROR",
                    message=(
                        f"Image dimensions {width}x{height} do not match any required "
                        f"dimensions: {allowed_dims}."
                    ),
                    evidence=f"Actual: {width}x{height}"
                ))
        except Exception as e:
            violations.append(ViolationDetail(
                code="IMAGE_READ_ERROR",
                severity="ERROR",
                message=f"Could not read image: {e}",
                evidence=str(image_path)
            ))
        return violations

    # ── Master Validate ────────────────────────────────────────────────────────
    def validate_copy(
        self,
        headline: str,
        body: str,
        product_id: str,
        full_copy: Optional[str] = None,
    ) -> ValidationResult:
        """
        Run all text-level checks. full_copy defaults to headline + body.
        """
        text = full_copy if full_copy is not None else f"{headline}\n{body}"
        all_violations: list[ViolationDetail] = []

        all_violations += self.check_price_accuracy(text, product_id)
        all_violations += self.check_feature_grounding(text, product_id)
        all_violations += self.check_prohibited_words(text)
        all_violations += self.check_formatting(headline, body)

        errors = [v for v in all_violations if v.severity == "ERROR"]
        warnings = [v.message for v in all_violations if v.severity == "WARNING"]

        return ValidationResult(
            passed=len(errors) == 0,
            violations=all_violations,
            warnings=warnings,
        )

    def validate_image(self, image_path: str) -> ValidationResult:
        violations = self.check_image(image_path)
        errors = [v for v in violations if v.severity == "ERROR"]
        return ValidationResult(passed=len(errors) == 0, violations=violations)
