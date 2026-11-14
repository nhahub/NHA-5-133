"""
evaluator.py
============
Reproducible Evaluation Suite.
Runs the 20-scenario benchmark from data/eval_benchmark_20.json and
computes: Factual Compliance Accuracy, Violation Block Rate,
Auto-Repair Success Rate, Average Latency, Cost per Approved Item.
"""

import json
import time
from pathlib import Path
from dataclasses import dataclass, field

from src.validator import AdValidator
from src.workflow import CampaignBrief, CampaignWorkflow


DATA_DIR = Path(__file__).parent.parent / "data"


@dataclass
class ScenarioResult:
    scenario_id: str
    category: str
    description: str
    expected_outcome: str
    actual_outcome: str
    expected_violations: list
    actual_violations: list
    auto_repaired: bool
    latency_ms: float
    passed: bool   # True if actual matches expected


@dataclass
class BenchmarkReport:
    total_scenarios: int
    results: list[ScenarioResult] = field(default_factory=list)

    @property
    def factual_compliance_accuracy(self) -> float:
        """% of scenarios where actual outcome matched expected."""
        if not self.results:
            return 0.0
        return round(sum(1 for r in self.results if r.passed) / len(self.results) * 100, 1)

    @property
    def violation_block_rate(self) -> float:
        """% of REJECT-expected scenarios that were correctly blocked."""
        reject_expected = [r for r in self.results if r.expected_outcome == "REJECT"]
        if not reject_expected:
            return 100.0
        correctly_blocked = [r for r in reject_expected if r.actual_outcome == "REJECT"]
        return round(len(correctly_blocked) / len(reject_expected) * 100, 1)

    @property
    def auto_repair_success_rate(self) -> float:
        """% of rejected items that were successfully auto-repaired."""
        rejected = [r for r in self.results if r.actual_outcome == "REJECT"]
        if not rejected:
            return 100.0
        repaired = [r for r in rejected if r.auto_repaired]
        return round(len(repaired) / len(rejected) * 100, 1)

    @property
    def avg_latency_ms(self) -> float:
        if not self.results:
            return 0.0
        return round(sum(r.latency_ms for r in self.results) / len(self.results), 1)

    @property
    def cost_per_approved_item(self) -> float:
        """$0.00 in Local Safe Mode."""
        return 0.0

    def summary_dict(self) -> dict:
        return {
            "total_scenarios": self.total_scenarios,
            "factual_compliance_accuracy_pct": self.factual_compliance_accuracy,
            "violation_block_rate_pct": self.violation_block_rate,
            "auto_repair_success_rate_pct": self.auto_repair_success_rate,
            "avg_latency_ms": self.avg_latency_ms,
            "cost_per_approved_item_usd": self.cost_per_approved_item,
            "scenarios_passed": sum(1 for r in self.results if r.passed),
            "scenarios_failed": sum(1 for r in self.results if not r.passed),
        }


class BenchmarkEvaluator:

    def __init__(self, execution_mode: str = "local"):
        self.mode = execution_mode
        self.validator = AdValidator()
        self._load_scenarios()

    def _load_scenarios(self):
        with open(DATA_DIR / "eval_benchmark_20.json", encoding="utf-8") as f:
            data = json.load(f)
        self.scenarios = data["scenarios"]

    def _run_scenario(self, scenario: dict) -> ScenarioResult:
        t0 = time.time()

        product_id = scenario["product_id"]
        brief_text = scenario["brief"]
        expected = scenario["expected_outcome"]
        expected_violations = scenario.get("expected_violations", [])

        # Build a minimal AdOption from the brief text
        # Headline = first 80 chars of brief, body = remainder
        headline = brief_text[:80].rstrip()
        body = brief_text[80:380].strip() or brief_text[:300]

        result = self.validator.validate_copy(
            headline=headline,
            body=body,
            product_id=product_id,
            full_copy=brief_text,
        )

        actual_outcome = "PASS" if result.passed else "REJECT"
        actual_violation_codes = list({v.code for v in result.violations if v.severity == "ERROR"})

        # Check auto-repair (simulate one revision attempt on rejected)
        auto_repaired = False
        if actual_outcome == "REJECT":
            # Simulate stripping violations for auto-repair check
            revised_text = brief_text
            import re
            for v in result.violations:
                if v.code == "PRICE_MISMATCH":
                    from src.local_services import LocalS3
                    import json as _json
                    with open(DATA_DIR / "products_catalog.json", encoding="utf-8") as f:
                        catalog = _json.load(f)
                    for p in catalog["products"]:
                        if p["product_id"] == product_id:
                            correct_price = f"${p['official_price']:,.2f}"
                            revised_text = re.sub(r'\$[\d,]+(?:\.\d{1,2})?', correct_price, revised_text)
                elif v.code == "ABSENT_FEATURE":
                    absent = v.evidence.replace("Absent feature detected: '", "").replace("'", "").strip()
                    revised_text = revised_text.replace(absent, "")
                elif v.code == "PROHIBITED_WORD":
                    banned = v.evidence.replace("Banned term: '", "").replace("'", "").strip()
                    revised_text = revised_text.replace(banned, "")

            revised_result = self.validator.validate_copy(
                headline=revised_text[:80],
                body=revised_text[80:380] or revised_text[:300],
                product_id=product_id,
                full_copy=revised_text,
            )
            auto_repaired = revised_result.passed

        latency = (time.time() - t0) * 1000
        passed = actual_outcome == expected

        return ScenarioResult(
            scenario_id=scenario["id"],
            category=scenario["category"],
            description=scenario["description"],
            expected_outcome=expected,
            actual_outcome=actual_outcome,
            expected_violations=expected_violations,
            actual_violations=actual_violation_codes,
            auto_repaired=auto_repaired,
            latency_ms=round(latency, 2),
            passed=passed,
        )

    def run_benchmark(self, progress_callback=None) -> BenchmarkReport:
        report = BenchmarkReport(total_scenarios=len(self.scenarios))

        for i, scenario in enumerate(self.scenarios):
            if progress_callback:
                progress_callback(i + 1, len(self.scenarios), scenario["id"])
            sr = self._run_scenario(scenario)
            report.results.append(sr)

        return report
