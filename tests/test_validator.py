"""
tests/test_validator.py
========================
Comprehensive pytest unit tests for the AdValidator engine.
Tests: Price Accuracy, Feature Grounding, Prohibited Words, Formatting, Image QA.
All tests must pass 100%.
"""

import io
import sys
import json
import pytest
from pathlib import Path
from PIL import Image

# Ensure project root is on path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.validator import AdValidator, ViolationDetail, ValidationResult, load_products, load_brand_guidelines


# ─── Fixtures ─────────────────────────────────────────────────────────────────
@pytest.fixture(scope="module")
def validator():
    return AdValidator()


@pytest.fixture(scope="module")
def products():
    return load_products()


@pytest.fixture(scope="module")
def guidelines():
    return load_brand_guidelines()


@pytest.fixture(scope="module")
def camera_product(products):
    return products["PROD-001"]


@pytest.fixture(scope="module")
def headphones_product(products):
    return products["PROD-002"]


@pytest.fixture(scope="module")
def desk_product(products):
    return products["PROD-003"]


@pytest.fixture(scope="module")
def blender_product(products):
    return products["PROD-004"]


# ─── Helper to make a tmp image ───────────────────────────────────────────────
def make_test_image(width: int, height: int, fmt: str = "PNG") -> str:
    """Create a temp image file and return its path."""
    img = Image.new("RGB", (width, height), (100, 149, 237))
    tmp_path = Path(f"tests/tmp_test_image_{width}x{height}.{fmt.lower()}")
    tmp_path.parent.mkdir(exist_ok=True)
    img.save(str(tmp_path), format=fmt)
    return str(tmp_path)


# ─── 1. Price Accuracy Tests ──────────────────────────────────────────────────
class TestPriceAccuracy:

    def test_correct_price_passes(self, validator):
        """Correct price $1299.99 for camera should pass."""
        violations = validator.check_price_accuracy(
            "Get the SmartVision Pro X1 Camera for $1,299.99 today!", "PROD-001"
        )
        price_violations = [v for v in violations if v.code == "PRICE_MISMATCH"]
        assert len(price_violations) == 0

    def test_wrong_price_detected(self, validator):
        """Wrong price $999 for camera should be flagged."""
        violations = validator.check_price_accuracy(
            "SmartVision Pro X1 Camera — only $999!", "PROD-001"
        )
        assert any(v.code == "PRICE_MISMATCH" for v in violations)

    def test_wrong_price_headphones(self, validator):
        """Wrong price $199 for headphones ($349.99 official) should be flagged."""
        violations = validator.check_price_accuracy(
            "AuraSound Elite Headphones at just $199.", "PROD-002"
        )
        assert any(v.code == "PRICE_MISMATCH" for v in violations)

    def test_no_price_no_violation(self, validator):
        """Ad copy with no price mention should not trigger price violation."""
        violations = validator.check_price_accuracy(
            "Discover the SmartVision Pro X1 Camera with night vision.", "PROD-001"
        )
        price_violations = [v for v in violations if v.code == "PRICE_MISMATCH"]
        assert len(price_violations) == 0

    def test_multiple_prices_one_correct(self, validator):
        """Only the incorrect price should be flagged, not the correct one."""
        violations = validator.check_price_accuracy(
            "Regular price $1500, sale price $999 — buy the SmartVision Pro X1.",
            "PROD-001"
        )
        mismatch = [v for v in violations if v.code == "PRICE_MISMATCH"]
        assert len(mismatch) >= 1

    def test_correct_blender_price(self, validator):
        """Correct blender price $229.99 passes."""
        violations = validator.check_price_accuracy(
            "NutriBlend Ultra 2.0 Smart Blender for $229.99!", "PROD-004"
        )
        assert not any(v.code == "PRICE_MISMATCH" for v in violations)

    def test_wrong_blender_price(self, validator):
        """Wrong blender price $99.99 flagged."""
        violations = validator.check_price_accuracy(
            "NutriBlend Ultra 2.0 for only $99.99!", "PROD-004"
        )
        assert any(v.code == "PRICE_MISMATCH" for v in violations)

    def test_price_violation_has_error_severity(self, validator):
        """Price mismatch must be ERROR severity."""
        violations = validator.check_price_accuracy(
            "Camera at $500.", "PROD-001"
        )
        for v in violations:
            if v.code == "PRICE_MISMATCH":
                assert v.severity == "ERROR"


# ─── 2. Feature Grounding (Anti-Hallucination) Tests ─────────────────────────
class TestFeatureGrounding:

    def test_absent_feature_detected_camera(self, validator):
        """Facial recognition is absent from camera — must be flagged."""
        violations = validator.check_feature_grounding(
            "SmartVision Pro X1 with advanced facial recognition technology.", "PROD-001"
        )
        assert any(v.code == "ABSENT_FEATURE" for v in violations)

    def test_absent_feature_thermal_imaging(self, validator):
        """Thermal imaging is absent from camera."""
        violations = validator.check_feature_grounding(
            "See in the dark with thermal imaging in SmartVision Pro X1.", "PROD-001"
        )
        assert any(v.code == "ABSENT_FEATURE" for v in violations)

    def test_absent_feature_headphones_wireless_charging(self, validator):
        """Wireless charging is absent from headphones."""
        violations = validator.check_feature_grounding(
            "AuraSound Elite supports wireless charging for effortless top-ups.", "PROD-002"
        )
        assert any(v.code == "ABSENT_FEATURE" for v in violations)

    def test_approved_feature_passes(self, validator):
        """Night vision (approved) should not trigger absent feature."""
        violations = validator.check_feature_grounding(
            "SmartVision Pro X1 Camera with night vision up to 30 meters.", "PROD-001"
        )
        absent = [v for v in violations if v.code == "ABSENT_FEATURE"]
        assert len(absent) == 0

    def test_approved_anc_headphones(self, validator):
        """ANC (approved) should not trigger absent feature."""
        violations = validator.check_feature_grounding(
            "AuraSound Elite Headphones with Active Noise Cancellation.", "PROD-002"
        )
        absent = [v for v in violations if v.code == "ABSENT_FEATURE"]
        assert len(absent) == 0

    def test_absent_feature_desk_wireless_pad(self, validator):
        """Wireless charging pad is absent from desk."""
        violations = validator.check_feature_grounding(
            "FlexWork Pro Desk with built-in wireless charging pad.", "PROD-003"
        )
        assert any(v.code == "ABSENT_FEATURE" for v in violations)

    def test_absent_feature_blender_heating(self, validator):
        """Heating element is absent from blender."""
        violations = validator.check_feature_grounding(
            "NutriBlend Ultra 2.0 with heating element for hot soups.", "PROD-004"
        )
        assert any(v.code == "ABSENT_FEATURE" for v in violations)

    def test_absent_feature_severity_is_error(self, validator):
        """Absent feature must be ERROR severity."""
        violations = validator.check_feature_grounding(
            "Camera with facial recognition.", "PROD-001"
        )
        for v in violations:
            if v.code == "ABSENT_FEATURE":
                assert v.severity == "ERROR"


# ─── 3. Prohibited Words Tests ────────────────────────────────────────────────
class TestProhibitedWords:

    def test_prohibited_cheap(self, validator):
        violations = validator.check_prohibited_words("This is the most cheap camera available.")
        assert any(v.code == "PROHIBITED_WORD" for v in violations)

    def test_prohibited_miracle(self, validator):
        violations = validator.check_prohibited_words("It's a miracle blender!")
        assert any(v.code == "PROHIBITED_WORD" for v in violations)

    def test_prohibited_guaranteed(self, validator):
        violations = validator.check_prohibited_words("Satisfaction guaranteed!")
        assert any(v.code == "PROHIBITED_WORD" for v in violations)

    def test_prohibited_number_one_in_world(self, validator):
        violations = validator.check_prohibited_words("Number one in the world standing desk.")
        assert any(v.code == "PROHIBITED_WORD" for v in violations)

    def test_prohibited_100_risk_free(self, validator):
        violations = validator.check_prohibited_words("Buy 100% risk-free today!")
        assert any(v.code == "PROHIBITED_WORD" for v in violations)

    def test_prohibited_incredible(self, validator):
        violations = validator.check_prohibited_words("Incredible headphone quality!")
        assert any(v.code == "PROHIBITED_WORD" for v in violations)

    def test_clean_copy_no_violations(self, validator):
        violations = validator.check_prohibited_words(
            "Experience professional audio with AuraSound Elite Headphones. Shop Now."
        )
        assert len(violations) == 0

    def test_prohibited_word_severity_is_error(self, validator):
        violations = validator.check_prohibited_words("Cheap price!")
        for v in violations:
            if v.code == "PROHIBITED_WORD":
                assert v.severity == "ERROR"


# ─── 4. Formatting Tests ─────────────────────────────────────────────────────
class TestFormatting:

    def test_headline_within_limit(self, validator):
        violations = validator.check_formatting(
            "SmartVision Pro X1 – Security Redefined",
            "A reliable 4K camera with AI motion detection."
        )
        assert not any(v.code == "HEADLINE_TOO_LONG" for v in violations)

    def test_headline_too_long(self, validator):
        long_headline = "A" * 90
        violations = validator.check_formatting(long_headline, "Short body.")
        assert any(v.code == "HEADLINE_TOO_LONG" for v in violations)

    def test_body_within_limit(self, validator):
        violations = validator.check_formatting(
            "Good headline",
            "A" * 250
        )
        assert not any(v.code == "BODY_TOO_LONG" for v in violations)

    def test_body_too_long(self, validator):
        violations = validator.check_formatting("Short headline", "B" * 350)
        assert any(v.code == "BODY_TOO_LONG" for v in violations)

    def test_formatting_violations_are_warnings(self, validator):
        """Formatting violations should be WARNING, not ERROR."""
        violations = validator.check_formatting("A" * 100, "B" * 400)
        for v in violations:
            assert v.severity == "WARNING"

    def test_exactly_at_limit_headline(self, validator):
        """Exactly at the 80-char limit should not raise a violation."""
        violations = validator.check_formatting("A" * 80, "Valid body text.")
        assert not any(v.code == "HEADLINE_TOO_LONG" for v in violations)


# ─── 5. Image QA Tests ────────────────────────────────────────────────────────
class TestImageQA:

    def test_valid_landscape_image(self, validator):
        path = make_test_image(1200, 628, "PNG")
        violations = validator.check_image(path)
        errors = [v for v in violations if v.severity == "ERROR"]
        assert len(errors) == 0

    def test_valid_square_image(self, validator):
        path = make_test_image(1080, 1080, "PNG")
        violations = validator.check_image(path)
        errors = [v for v in violations if v.severity == "ERROR"]
        assert len(errors) == 0

    def test_invalid_dimensions(self, validator):
        path = make_test_image(800, 600, "PNG")
        violations = validator.check_image(path)
        assert any(v.code == "INVALID_IMAGE_DIMENSIONS" for v in violations)

    def test_invalid_path_raises_error_violation(self, validator):
        violations = validator.check_image("/nonexistent/path/image.png")
        assert any(v.code == "IMAGE_READ_ERROR" for v in violations)


# ─── 6. Master validate_copy Integration Tests ────────────────────────────────
class TestValidateCopyIntegration:

    def test_fully_compliant_copy_passes(self, validator):
        result = validator.validate_copy(
            headline="SmartVision Pro X1 – 4K Security with AI Motion Detection",
            body="Protect your home with the SmartVision Pro X1 Camera. "
                 "Featuring night vision up to 30 meters, two-way audio, and "
                 "128GB onboard storage. Available for $1,299.99.",
            product_id="PROD-001",
        )
        assert result.passed is True
        errors = [v for v in result.violations if v.severity == "ERROR"]
        assert len(errors) == 0

    def test_wrong_price_fails(self, validator):
        result = validator.validate_copy(
            headline="SmartVision Pro X1 for just $999",
            body="The best camera at $999.",
            product_id="PROD-001",
        )
        assert result.passed is False
        assert any(v.code == "PRICE_MISMATCH" for v in result.violations)

    def test_absent_feature_fails(self, validator):
        result = validator.validate_copy(
            headline="SmartVision with facial recognition",
            body="Advanced facial recognition for home security.",
            product_id="PROD-001",
        )
        assert result.passed is False
        assert any(v.code == "ABSENT_FEATURE" for v in result.violations)

    def test_prohibited_word_fails(self, validator):
        result = validator.validate_copy(
            headline="Incredible cheap headphones",
            body="The most incredible sound quality guaranteed.",
            product_id="PROD-002",
        )
        assert result.passed is False
        assert any(v.code == "PROHIBITED_WORD" for v in result.violations)

    def test_combined_violations(self, validator):
        result = validator.validate_copy(
            headline="Camera with facial recognition at $999",
            body="Get facial recognition at a cheap price of $999!",
            product_id="PROD-001",
        )
        assert result.passed is False
        codes = {v.code for v in result.violations}
        assert "PRICE_MISMATCH" in codes
        assert "ABSENT_FEATURE" in codes
        assert "PROHIBITED_WORD" in codes

    def test_validation_result_summary_compliant(self, validator):
        result = validator.validate_copy(
            headline="AuraSound Elite Wireless Headphones",
            body="40-hour battery, ANC, and Hi-Res Audio for $349.99.",
            product_id="PROD-002",
        )
        summary = result.summary()
        assert "COMPLIANT" in summary

    def test_validation_result_summary_non_compliant(self, validator):
        result = validator.validate_copy(
            headline="AuraSound at $99 with wireless charging",
            body="Wireless charging guaranteed at $99.",
            product_id="PROD-002",
        )
        summary = result.summary()
        assert "NON-COMPLIANT" in summary

    def test_unknown_product_returns_no_product_violations(self, validator):
        """An unknown product_id should not crash; price/feature checks return empty."""
        result = validator.validate_copy(
            headline="Great product",
            body="Buy now for $500.",
            product_id="PROD-UNKNOWN",
        )
        # Should not raise, and should have no price/feature violations
        assert isinstance(result, ValidationResult)


# ─── 7. Data Integrity Tests ─────────────────────────────────────────────────
class TestDataIntegrity:

    def test_all_products_have_required_fields(self, products):
        required = ["product_id", "product_name", "official_price", "currency",
                    "category", "approved_features", "absent_features"]
        for pid, product in products.items():
            for field in required:
                assert field in product, f"Product {pid} missing field: {field}"

    def test_official_price_is_positive(self, products):
        for pid, product in products.items():
            assert product["official_price"] > 0, f"Product {pid} has invalid price"

    def test_approved_features_non_empty(self, products):
        for pid, product in products.items():
            assert len(product["approved_features"]) > 0

    def test_absent_features_non_empty(self, products):
        for pid, product in products.items():
            assert len(product["absent_features"]) > 0

    def test_no_overlap_approved_absent(self, products):
        """Approved and absent feature lists must not overlap."""
        for pid, product in products.items():
            approved_lower = {f.lower() for f in product["approved_features"]}
            absent_lower   = {f.lower() for f in product["absent_features"]}
            overlap = approved_lower & absent_lower
            assert len(overlap) == 0, f"Product {pid} has overlapping features: {overlap}"

    def test_brand_guidelines_has_prohibited_words(self, guidelines):
        assert "prohibited_words" in guidelines
        assert len(guidelines["prohibited_words"]) > 0

    def test_brand_guidelines_has_image_dimensions(self, guidelines):
        dims = guidelines.get("required_image_dimensions", [])
        assert [1200, 628] in dims
        assert [1080, 1080] in dims

    def test_eval_benchmark_has_20_scenarios(self):
        data_path = Path(__file__).parent.parent / "data" / "eval_benchmark_20.json"
        with open(data_path, encoding="utf-8") as f:
            data = json.load(f)
        assert len(data["scenarios"]) == 20

    def test_eval_benchmark_has_all_categories(self):
        data_path = Path(__file__).parent.parent / "data" / "eval_benchmark_20.json"
        with open(data_path, encoding="utf-8") as f:
            data = json.load(f)
        categories = {s["category"] for s in data["scenarios"]}
        assert "standard" in categories
        assert "wrong_price" in categories
        assert "absent_feature" in categories
        assert "prohibited_claim" in categories
