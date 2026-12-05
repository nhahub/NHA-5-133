"""
src/fact_checker.py
===================
Live Ad Fact-Checker & Auto-Fix Engine (Noon / Amazon / Social Auditor).
Extracts individual claims (price, specs, warranty, guarantees) from any
external ad text, verifies them against either an official catalog product
or user-supplied official product specs, computes an Ad Trust Score (0-100%),
and generates a 100% factually compliant Auto-Fix rewrite.
"""

import json
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from src.ai_client import GeminiClient, is_gemini_available
from src.validator import load_brand_guidelines


# ─── Realistic Noon.com Demo Ad (contains intentional price, spec & hype traps) ─
NOON_DEMO_PRESET = {
    "source": "Noon.com Marketplace Listing (Demo)",
    "product_id": "PROD-002",
    "ad_text": (
        "FLASH DEAL — AuraSound Elite Wireless Headphones (2026 Pro Edition)\n"
        "Was $499.99 — Now ONLY $219.99! Save 56% today only.\n"
        "• Studio Active Noise Cancellation (ANC) with 3 adaptive modes\n"
        "• Ultra-long 100-hour battery life on a single charge\n"
        "• Effortless wireless charging case & IPX8 waterproof rating for swimming\n"
        "• Bluetooth 5.3 with multipoint connection for 2 devices + USB-C fast charging\n"
        "• Backed by an exclusive 5-year warranty & 100% risk-free satisfaction guaranteed!\n"
        "Limited time only — act now before stock runs out. Carrying case included."
    ),
}


@dataclass
class ClaimVerdict:
    claim: str
    category: str       # Price | Specification | Warranty | Guarantee
    status: str         # Verified | False | Misleading
    evidence: str


@dataclass
class FactCheckResult:
    audit_id: str
    product_name: str
    official_price: float
    currency: str
    ad_text: str
    claims: list[ClaimVerdict] = field(default_factory=list)
    trust_score: int = 100
    verdict_label: str = "Safe to Publish"   # Safe to Publish | Needs Revision | Misleading Ad
    summary: str = ""
    engine: str = "deterministic"
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict:
        return {
            "audit_id": self.audit_id,
            "product_name": self.product_name,
            "official_price": self.official_price,
            "currency": self.currency,
            "trust_score": self.trust_score,
            "verdict_label": self.verdict_label,
            "summary": self.summary,
            "engine": self.engine,
            "created_at": self.created_at,
            "claims": [c.__dict__ for c in self.claims],
        }


def _format_money(amount: float, currency: str = "USD") -> str:
    if (currency or "USD").upper() == "USD":
        return f"${amount:,.2f}"
    return f"{currency.upper()} {amount:,.2f}"


def _parse_specs_list(product_info: dict) -> list[str]:
    """Normalize approved_features + raw_specs text into a list of clean spec strings."""
    specs = list(product_info.get("approved_features", []))
    raw_specs = (product_info.get("raw_specs") or "").strip()
    if raw_specs:
        for line in re.split(r"[\n,;]+", raw_specs):
            cleaned = line.strip(" -•*\t")
            if cleaned and cleaned not in specs:
                specs.append(cleaned)
    return specs


def _extract_currency_mentions(ad_text: str, currency: str = "USD") -> list[tuple[str, float]]:
    """Extract currency values such as $219.99, $1,299.99, USD 349.99, AED 299."""
    results = []
    seen_spans: list[tuple[int, int]] = []

    patterns = [
        re.compile(r"(\$\s*[\d,]+(?:\.\d{1,2})?)"),
        re.compile(r"\b((?:USD|AED|SAR|EGP|EUR|GBP)\s*[\d,]+(?:\.\d{1,2})?)", re.IGNORECASE),
    ]
    if currency and currency.upper() not in {"USD", "AED", "SAR", "EGP", "EUR", "GBP"}:
        patterns.append(re.compile(rf"\b({re.escape(currency)}\s*[\d,]+(?:\.\d{{1,2}})?)", re.IGNORECASE))

    for pat in patterns:
        for match in pat.finditer(ad_text):
            span = match.span()
            if any(not (span[1] <= s[0] or span[0] >= s[1]) for s in seen_spans):
                continue
            raw_tok = match.group(1).strip()
            num_str = re.sub(r"[^\d.]", "", raw_tok)
            try:
                val = float(num_str)
                results.append((raw_tok, val))
                seen_spans.append(span)
            except ValueError:
                pass
    return results


def _deterministic_fact_check(
    ad_text: str,
    product_info: dict,
    guidelines: dict,
) -> list[ClaimVerdict]:
    """
    Deterministic rule-based claim verifier:
    checks prices & fake anchor discounts, absent features, numeric spec
    exaggerations (battery hours, warranty years, waterproof claims),
    approved spec matches, and prohibited marketing hype.
    """
    claims: list[ClaimVerdict] = []
    ad_lower = ad_text.lower()
    official_price = float(product_info.get("official_price", 0.0))
    currency = product_info.get("currency", "USD")
    official_price_str = _format_money(official_price, currency)
    specs = _parse_specs_list(product_info)
    specs_joined = " ".join(specs).lower()

    # ── 1. Price & Fake Discount Claims ───────────────────────────────────────
    price_mentions = _extract_currency_mentions(ad_text, currency)
    if price_mentions:
        for raw_tok, val in price_mentions:
            if abs(val - official_price) <= 0.01:
                claims.append(ClaimVerdict(
                    claim=f"Listed price {raw_tok}",
                    category="Price",
                    status="Verified",
                    evidence=f"Matches official price ({official_price_str}).",
                ))
            else:
                # Check if framed as a "Was $X" anchor or discount
                is_anchor = bool(re.search(rf"(?:was|regular|retail|mrp|originally)\s*{re.escape(raw_tok)}", ad_text, re.IGNORECASE))
                if is_anchor:
                    claims.append(ClaimVerdict(
                        claim=f"Inflated reference price '{raw_tok}'",
                        category="Price",
                        status="False",
                        evidence=f"Fake anchor discount: official catalog price is {official_price_str}.",
                    ))
                else:
                    claims.append(ClaimVerdict(
                        claim=f"Promoted price '{raw_tok}'",
                        category="Price",
                        status="False",
                        evidence=f"Price mismatch: official catalog price is {official_price_str}, not {raw_tok}.",
                    ))

    discount_match = re.search(r"(?:save|off|discount)\s*(\d{1,2}\s*%)|(\d{1,2}\s*%)\s*off", ad_text, re.IGNORECASE)
    if discount_match:
        pct = next(g for g in discount_match.groups() if g)
        # If any listed price doesn't match official price or no official discount exists
        has_wrong_price = any(abs(v - official_price) > 0.01 for _, v in price_mentions)
        if has_wrong_price or "discount" not in specs_joined:
            claims.append(ClaimVerdict(
                claim=f"Promotional discount claim ({pct.strip()})",
                category="Price",
                status="Misleading",
                evidence=f"Unverified discount percentage against official price {official_price_str}.",
            ))

    # ── 2. Absent Features (Catalog Anti-Hallucination) ───────────────────────
    matched_absent = []
    for absent in product_info.get("absent_features", []):
        if absent.lower() in ad_lower:
            matched_absent.append(absent)
            claims.append(ClaimVerdict(
                claim=f"Product includes '{absent}'",
                category="Specification",
                status="False",
                evidence=f"Contradicts official specs: '{absent}' is explicitly NOT supported by {product_info.get('product_name', 'this product')}.",
            ))

    # ── 3. Numeric Exaggerations (Battery Hours, Warranty Years, IPX Rating) ──
    # Battery hours check
    official_batt = re.search(r"(\d+)\s*-?\s*hour\s+battery", specs_joined)
    ad_batt = re.search(r"(\d+)\s*-?\s*hour(?:\s+non-?stop)?\s+battery", ad_lower)
    if ad_batt:
        ad_hrs = int(ad_batt.group(1))
        if official_batt:
            off_hrs = int(official_batt.group(1))
            if ad_hrs == off_hrs:
                claims.append(ClaimVerdict(
                    claim=f"{ad_hrs}-hour battery life",
                    category="Specification",
                    status="Verified",
                    evidence=f"Confirmed in official specs ({off_hrs}-hour battery).",
                ))
            else:
                # Avoid duplicate if already caught via absent_features
                if not any(f"{ad_hrs}-hour" in a.lower() for a in matched_absent):
                    claims.append(ClaimVerdict(
                        claim=f"{ad_hrs}-hour battery life",
                        category="Specification",
                        status="False",
                        evidence=f"Exaggerated battery spec: official specification states {off_hrs}-hour battery life.",
                    ))

    # Warranty years / lifetime warranty check
    official_warr = re.findall(r"(\d+)\s*-?\s*year(?:\s+\w+)?\s+warranty", specs_joined)
    ad_warr = re.search(r"(?:(\d+)\s*-?\s*year|lifetime)\s+warranty", ad_lower)
    if ad_warr:
        ad_warr_text = ad_warr.group(0)
        if "lifetime" in ad_warr_text:
            if "lifetime warranty" in specs_joined:
                claims.append(ClaimVerdict(
                    claim="Lifetime warranty",
                    category="Warranty",
                    status="Verified",
                    evidence="Confirmed in official warranty terms.",
                ))
            else:
                off_str = ", ".join(f"{y}-year" for y in official_warr) if official_warr else "standard"
                claims.append(ClaimVerdict(
                    claim="Lifetime warranty",
                    category="Warranty",
                    status="False",
                    evidence=f"Official specification provides {off_str} warranty, not lifetime warranty.",
                ))
        elif ad_warr.group(1):
            ad_yr = ad_warr.group(1)
            if official_warr:
                if ad_yr in official_warr:
                    claims.append(ClaimVerdict(
                        claim=f"{ad_yr}-year warranty",
                        category="Warranty",
                        status="Verified",
                        evidence=f"Matches official {ad_yr}-year warranty coverage.",
                    ))
                else:
                    claims.append(ClaimVerdict(
                        claim=f"{ad_yr}-year warranty",
                        category="Warranty",
                        status="False",
                        evidence=f"Warranty mismatch: official coverage is {', '.join(y + '-year' for y in official_warr)} warranty.",
                    ))

    # Waterproof / IPX claims when official specs do not support waterproof
    ipx_match = re.search(r"(?:ipx?\d+|waterproof(?:\s+rating)?)", ad_lower)
    if ipx_match and not any("waterproof" in a.lower() for a in matched_absent):
        if "waterproof" in specs_joined or "ip67" in specs_joined or "ip68" in specs_joined or "ipx" in specs_joined:
            claims.append(ClaimVerdict(
                claim=f"Water resistance ({ipx_match.group(0).upper()})",
                category="Specification",
                status="Verified",
                evidence="Water/weather resistance rating confirmed in official specs.",
            ))
        else:
            claims.append(ClaimVerdict(
                claim=f"Waterproof claim ({ipx_match.group(0)})",
                category="Specification",
                status="False",
                evidence="Unverified waterproof claim: not listed in official product specifications.",
            ))

    # ── 4. Approved Specs Verification ────────────────────────────────────────
    for feat in specs:
        feat_lower = feat.lower()
        # Extract meaningful core phrase (strip parenthetical details for resilient matching)
        core = re.sub(r"\([^)]*\)", "", feat_lower).strip()
        tokens = [t for t in re.split(r"[\s/,]+", core) if len(t) >= 3 and t not in {"with", "for", "and", "the", "from"}]
        if not tokens:
            continue
        # Match if full core or >= 2 distinctive tokens (or main keyword like anc / bluetooth 5.3 / usb-c) appear
        matched = False
        if core in ad_lower:
            matched = True
        elif len(tokens) >= 2:
            hits = sum(1 for t in tokens if t in ad_lower)
            if hits >= min(3, max(2, len(tokens) - 1)):
                matched = True
        elif len(tokens) == 1 and tokens[0] in ad_lower:
            matched = True

        # Do not mark as Verified if a numeric mismatch contradicted this spec
        if matched:
            if "battery" in feat_lower and ad_batt and official_batt and int(ad_batt.group(1)) != int(official_batt.group(1)):
                continue
            if "warranty" in feat_lower and ad_warr and (
                "lifetime" in ad_warr.group(0) or (ad_warr.group(1) and official_warr and ad_warr.group(1) not in official_warr)
            ):
                continue
            claims.append(ClaimVerdict(
                claim=feat,
                category="Warranty" if "warranty" in feat_lower else "Specification",
                status="Verified",
                evidence=f"Matches official spec: '{feat}'.",
            ))

    # ── 5. Prohibited Lexicon / Unsubstantiated Guarantees ────────────────────
    seen_prohibited = set()
    for word in guidelines.get("prohibited_words", []):
        wl = word.lower()
        if wl in ad_lower and wl not in seen_prohibited:
            seen_prohibited.add(wl)
            claims.append(ClaimVerdict(
                claim=f"Promotional phrase '{word}'",
                category="Guarantee",
                status="Misleading",
                evidence=f"Violates brand compliance policy: unsubstantiated/high-pressure term '{word}'.",
            ))

    return claims


def _merge_claims(ai_claims: list[ClaimVerdict], det_claims: list[ClaimVerdict]) -> list[ClaimVerdict]:
    """Merge Gemini-extracted claims with deterministic rule checks without duplicates."""
    merged: list[ClaimVerdict] = []
    seen_keys: set[str] = set()

    def _norm(c: ClaimVerdict) -> str:
        return re.sub(r"[^a-z0-9]+", " ", c.claim.lower()).strip()

    # Deterministic False/Misleading checks have highest authority
    for dc in det_claims:
        if dc.status in ("False", "Misleading"):
            merged.append(dc)
            seen_keys.add(_norm(dc))

    for ac in ai_claims:
        key = _norm(ac)
        # Skip AI claim if it overlaps strongly with an already flagged deterministic False/Misleading claim
        if any(key in sk or sk in key for sk in seen_keys if len(sk) > 4 and len(key) > 4):
            continue
        merged.append(ac)
        seen_keys.add(key)

    for dc in det_claims:
        if dc.status == "Verified":
            key = _norm(dc)
            if not any(key in sk or sk in key for sk in seen_keys if len(sk) > 4 and len(key) > 4):
                merged.append(dc)
                seen_keys.add(key)

    return merged


def _compute_trust_score(claims: list[ClaimVerdict]) -> tuple[int, str]:
    """Compute calibrated 0-100% Ad Trust Score and status pill label."""
    if not claims:
        return 75, "Needs Revision"

    verified = sum(1 for c in claims if c.status == "Verified")
    false_cnt = sum(1 for c in claims if c.status == "False")
    misleading_cnt = sum(1 for c in claims if c.status == "Misleading")
    price_false = sum(1 for c in claims if c.status == "False" and c.category == "Price")

    penalty = (false_cnt * 24) + (price_false * 6) + (misleading_cnt * 14)
    # Give small bonus for verified claims only up to 100, never masking false claims
    score = max(0, min(100, 100 - penalty))
    if false_cnt > 0 and verified == 0:
        score = min(score, 25)

    if score >= 85 and false_cnt == 0 and misleading_cnt == 0:
        label = "Safe to Publish"
    elif score < 50 or false_cnt >= 2:
        label = "Misleading Ad"
    else:
        label = "Needs Revision"

    return int(score), label


def fact_check_ad(
    ad_text: str,
    product_info: dict,
    guidelines: Optional[dict] = None,
) -> FactCheckResult:
    """
    Run claim-by-claim verification on any external ad text against official specs.
    Uses Google Gemini (`gemini-2.5-flash` -> `gemini-2.0-flash`) when available
    and cross-verifies with deterministic rules so errors are never missed.
    """
    guidelines = guidelines or load_brand_guidelines()
    ad_clean = (ad_text or "").strip()
    official_price = float(product_info.get("official_price", 0.0))
    currency = product_info.get("currency", "USD")
    product_name = product_info.get("product_name", "Unknown Product")
    specs = _parse_specs_list(product_info)

    det_claims = _deterministic_fact_check(ad_clean, product_info, guidelines)
    final_claims = det_claims
    engine_used = "deterministic"

    if is_gemini_available() and ad_clean:
        system_prompt = (
            "You are an impartial retail ad compliance auditor. "
            "Compare the pasted advertisement against the official product specifications. "
            "Extract every factual claim (Price, Specification, Warranty, Guarantee) and return strict JSON:\n"
            '{"claims": [{"claim": "...", "category": "Price|Specification|Warranty|Guarantee", '
            '"status": "Verified|False|Misleading", "evidence": "..."}], "summary": "..."}'
        )
        user_prompt = json.dumps({
            "official_product": {
                "product_name": product_name,
                "official_price": _format_money(official_price, currency),
                "approved_specs": specs,
                "known_absent_features": product_info.get("absent_features", []),
            },
            "prohibited_terms": guidelines.get("prohibited_words", []),
            "external_ad_text": ad_clean,
        }, ensure_ascii=False)

        ai_json, model_used = GeminiClient().generate_json(user_prompt, system_instruction=system_prompt, temperature=0.1)
        if ai_json and isinstance(ai_json.get("claims"), list):
            ai_claims: list[ClaimVerdict] = []
            for item in ai_json["claims"]:
                if not isinstance(item, dict):
                    continue
                status_raw = str(item.get("status", "Misleading")).strip().title()
                if status_raw not in {"Verified", "False", "Misleading"}:
                    status_raw = "Misleading"
                cat_raw = str(item.get("category", "Specification")).strip().title()
                if cat_raw not in {"Price", "Specification", "Warranty", "Guarantee"}:
                    cat_raw = "Specification"
                claim_txt = str(item.get("claim", "")).strip()
                evidence_txt = str(item.get("evidence", "")).strip()
                if claim_txt:
                    ai_claims.append(ClaimVerdict(
                        claim=claim_txt,
                        category=cat_raw,
                        status=status_raw,
                        evidence=evidence_txt or "Evaluated against official specs.",
                    ))
            if ai_claims:
                final_claims = _merge_claims(ai_claims, det_claims)
                engine_used = model_used

    trust_score, verdict_label = _compute_trust_score(final_claims)
    v_cnt = sum(1 for c in final_claims if c.status == "Verified")
    f_cnt = sum(1 for c in final_claims if c.status == "False")
    m_cnt = sum(1 for c in final_claims if c.status == "Misleading")
    summary = (
        f"Audited {len(final_claims)} claim(s) for {product_name}: "
        f"{v_cnt} Verified, {f_cnt} False, {m_cnt} Misleading. "
        f"Official price: {_format_money(official_price, currency)}."
    )

    return FactCheckResult(
        audit_id=str(uuid.uuid4()),
        product_name=product_name,
        official_price=official_price,
        currency=currency,
        ad_text=ad_clean,
        claims=final_claims,
        trust_score=trust_score,
        verdict_label=verdict_label,
        summary=summary,
        engine=engine_used,
    )


def auto_fix_ad(
    ad_text: str,
    product_info: dict,
    fact_check_result: Optional[FactCheckResult] = None,
    guidelines: Optional[dict] = None,
) -> tuple[str, str]:
    """
    Rewrite a misleading/inaccurate ad into 100% factually compliant copy
    grounded strictly in the official product specifications and price.
    Returns (fixed_ad_text, engine_used).
    """
    guidelines = guidelines or load_brand_guidelines()
    product_name = product_info.get("product_name", "Product")
    official_price = float(product_info.get("official_price", 0.0))
    currency = product_info.get("currency", "USD")
    price_str = _format_money(official_price, currency)
    specs = _parse_specs_list(product_info)

    if is_gemini_available():
        issues = [
            f"[{c.status}] {c.claim}: {c.evidence}"
            for c in (fact_check_result.claims if fact_check_result else [])
            if c.status in ("False", "Misleading")
        ]
        system_prompt = (
            "You are a senior brand compliance copywriter. Rewrite the advertisement so that EVERY single claim "
            "is 100% factually accurate based ONLY on the official product data provided. "
            f"State the exact official price {price_str} without fake 'Was $X' discounts. "
            "Do NOT include any prohibited words, unverified specs, or absent features. "
            "Keep the tone crisp, professional, and marketplace-ready."
        )
        user_prompt = json.dumps({
            "product_name": product_name,
            "official_price": price_str,
            "approved_specs": specs,
            "absent_features_forbidden": product_info.get("absent_features", []),
            "prohibited_words_forbidden": guidelines.get("prohibited_words", []),
            "flagged_issues": issues,
            "original_ad": ad_text,
        }, ensure_ascii=False)

        rewritten, model_used = GeminiClient().generate_text(
            prompt=user_prompt,
            system_instruction=system_prompt,
            temperature=0.2,
        )
        if rewritten:
            # Post-sanitize against any leaked prohibited words or absent features
            sanitized = rewritten.strip()
            for banned in guidelines.get("prohibited_words", []):
                if banned.lower() in sanitized.lower():
                    sanitized = re.sub(re.escape(banned), "", sanitized, flags=re.IGNORECASE)
            for absent in product_info.get("absent_features", []):
                if absent.lower() in sanitized.lower():
                    sanitized = re.sub(re.escape(absent), "", sanitized, flags=re.IGNORECASE)
            sanitized = re.sub(r"[ \t]{2,}", " ", sanitized).strip()
            if sanitized:
                return sanitized, model_used

    # Deterministic compliant rewrite fallback
    top_specs = specs[:5] if specs else ["Verified manufacturer specifications"]
    bullet_block = "\n".join(f"- {s}" for s in top_specs)
    fixed_text = (
        f"{product_name}\n"
        f"Official Price: {price_str}\n\n"
        f"Verified Specifications:\n"
        f"{bullet_block}\n\n"
        f"Shop Now — Authorized listing with verified specifications. "
        f"Prices and availability subject to change without notice."
    )
    return fixed_text, "deterministic"
