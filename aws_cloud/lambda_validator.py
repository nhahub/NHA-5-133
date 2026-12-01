"""
aws_cloud/lambda_validator.py
=============================
Lambda-deployable validator handler.
Identical validation logic to src/validator.py but packaged as a standalone
AWS Lambda function handler (no relative imports).
"""

import re
import json
import os


# ─── Inline brand/product loaders (Lambda has no local file access) ────────────
def load_catalog_from_env() -> dict:
    """Loads catalog from env var or inline default for demo."""
    raw = os.environ.get("PRODUCTS_CATALOG_JSON", "")
    if raw:
        catalog = json.loads(raw)
        return {p["product_id"]: p for p in catalog["products"]}
    return {}


def load_guidelines_from_env() -> dict:
    raw = os.environ.get("BRAND_GUIDELINES_JSON", "")
    if raw:
        return json.loads(raw)
    return {
        "prohibited_words": [
            "cheap", "miracle", "guaranteed", "free forever", "unbeatable",
            "number one in the world", "100% risk-free"
        ],
        "max_headline_length": 80,
        "max_body_length": 300,
    }


# ─── Validation functions (duplicated for Lambda isolation) ────────────────────
def check_price_accuracy(copy_text: str, product: dict) -> list:
    violations = []
    official_price = product.get("official_price", 0)
    price_pattern = r'\$\s*([\d,]+(?:\.\d{1,2})?)'
    found_prices = re.findall(price_pattern, copy_text)
    for p in found_prices:
        try:
            fp = float(p.replace(",", ""))
            if abs(fp - official_price) > 0.01:
                violations.append({
                    "code": "PRICE_MISMATCH",
                    "severity": "ERROR",
                    "message": f"Price ${fp:.2f} does not match official ${official_price:.2f}.",
                    "evidence": f"Found: ${fp:.2f}"
                })
        except ValueError:
            pass
    return violations


def check_feature_grounding(copy_text: str, product: dict) -> list:
    violations = []
    copy_lower = copy_text.lower()
    for absent in product.get("absent_features", []):
        if absent.lower() in copy_lower:
            violations.append({
                "code": "ABSENT_FEATURE",
                "severity": "ERROR",
                "message": f"Copy references absent feature: '{absent}'.",
                "evidence": f"Absent feature detected: '{absent}'"
            })
    return violations


def check_prohibited_words(copy_text: str, guidelines: dict) -> list:
    violations = []
    copy_lower = copy_text.lower()
    for word in guidelines.get("prohibited_words", []):
        if word.lower() in copy_lower:
            violations.append({
                "code": "PROHIBITED_WORD",
                "severity": "ERROR",
                "message": f"Copy contains prohibited term: '{word}'.",
                "evidence": f"Banned term: '{word}'"
            })
    return violations


def check_formatting(headline: str, body: str, guidelines: dict) -> list:
    violations = []
    if len(headline) > guidelines.get("max_headline_length", 80):
        violations.append({
            "code": "HEADLINE_TOO_LONG",
            "severity": "WARNING",
            "message": f"Headline {len(headline)} chars exceeds limit.",
            "evidence": headline[:40]
        })
    if len(body) > guidelines.get("max_body_length", 300):
        violations.append({
            "code": "BODY_TOO_LONG",
            "severity": "WARNING",
            "message": f"Body {len(body)} chars exceeds limit.",
            "evidence": body[:40]
        })
    return violations


# ─── Lambda Handler ────────────────────────────────────────────────────────────
def handler(event, context):
    """
    AWS Lambda handler entry point.
    Expected event shape:
    {
        "headline": "...",
        "body": "...",
        "product_id": "PROD-001",
        "full_copy": "..."   # optional
    }
    """
    headline   = event.get("headline", "")
    body       = event.get("body", "")
    product_id = event.get("product_id", "")
    full_copy  = event.get("full_copy") or f"{headline}\n{body}"

    products   = load_catalog_from_env()
    guidelines = load_guidelines_from_env()
    product    = products.get(product_id, {})

    all_violations = []
    all_violations += check_price_accuracy(full_copy, product)
    all_violations += check_feature_grounding(full_copy, product)
    all_violations += check_prohibited_words(full_copy, guidelines)
    all_violations += check_formatting(headline, body, guidelines)

    errors = [v for v in all_violations if v["severity"] == "ERROR"]
    passed = len(errors) == 0

    return {
        "statusCode": 200,
        "body": json.dumps({
            "passed": passed,
            "violations": all_violations,
            "violation_count": len(errors),
            "summary": "COMPLIANT" if passed else f"NON-COMPLIANT ({len(errors)} errors)",
        })
    }
