# 🎯 Nexora | Generative Campaign Studio

**Brand-Governed Generative AI Ad Creation, Deterministic Guardrails, Auto-Revision & AWS Cloud Deployment**  
*Digital Egypt Pioneers Initiative (DEPI) — AWS Machine Learning Engineer Capstone (Project 03)*

![AWS](https://img.shields.io/badge/AWS-EC2%20%7C%20S3%20%7C%20DynamoDB%20%7C%20Bedrock%20%7C%20Lambda%20%7C%20Step%20Functions-FF9900?style=for-the-badge&logo=amazonaws)
![Python](https://img.shields.io/badge/Python-3.11+-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-Live%20Web%20UI-FF4B4B?style=for-the-badge&logo=streamlit&logoColor=white)
![Tests](https://img.shields.io/badge/Unit%20Tests-51%20Passing-10B981?style=for-the-badge)
![Compliance](https://img.shields.io/badge/Compliance%20Accuracy-100%25-00C2FF?style=for-the-badge)

---

## 📌 Problem Statement

Deploying raw Large Language Models (LLMs) directly in commercial marketing campaigns introduces critical business risks:
- **Price Hallucinations:** Inventing unauthorized discounts or outdated pricing (e.g., `$999` instead of `$1,299.99`).
- **Absent Feature Fabrication:** Claiming unsupported technical specs (e.g., *thermal imaging* or *facial recognition*).
- **Prohibited Marketing Claims:** Generating banned or non-compliant terms (`guaranteed 100%`, `miracle`, `cheapest`).
- **Lack of Governance:** Zero version tracking, audit trails, or mandatory human sign-off.

**Nexora** solves this by separating **probabilistic AI generation** from **deterministic brand-rule verification**, combining automated self-revision with a mandatory **Human-in-the-Loop (HITL)** approval gate.

---

## 🏗️ 6-Service AWS Cloud Architecture

```text
Users / Browser (HTTPS)
        │
        ▼
[Amazon EC2 + IAM Role / AWS Amplify CI/CD (amplify.yml)]
        │  Streamlit Multi-Tab Application (app.py)
        ▼
[AWS Step Functions (step_functions_asl.json)] ──► 5-Step Orchestration & Error Catching
        │
        ├──► [AWS Lambda (lambda_validator.py)] ──► Deterministic Price, Feature & Brand Guardrails (0.2ms)
        ├──► [Amazon Bedrock] ────────────────────► Nova Lite (Ad Copy & Revision) + Nova Canvas / Titan (Visuals)
        ├──► [Amazon S3] ─────────────────────────► s3://nexora-campaign-studio (Campaign Assets & Exports)
        └──► [Amazon DynamoDB] ───────────────────► nexora-audit-ledger (Immutable Audit & Approval Ledger)
```

| # | AWS Service | Role in Nexora | Cost Guardrail |
| :-: | :--- | :--- | :--- |
| 1 | **Amazon Bedrock** | Foundation models (`amazon.nova-lite-v1` & `amazon.nova-canvas-v1` / Titan) for ad copy, auto-revision & imagery | `~$0.001` text / `~$0.004` image |
| 2 | **AWS Lambda** | Serverless deterministic validator (`aws_cloud/lambda_validator.py`) enforcing catalog & brand rules | `$0.00` (< 1M Free Tier) |
| 3 | **AWS Step Functions** | ASL state machine (`aws_cloud/step_functions_asl.json`) orchestrating Ingest → Generate → Validate → Revise | Free Tier Included |
| 4 | **Amazon DynamoDB** | Active NoSQL table (`nexora-audit-ledger`) logging session IDs, compliance status & human approvals | `$0.00` (< 25GB Free Tier) |
| 5 | **Amazon S3** | Active storage bucket (`nexora-campaign-studio`) storing generated assets & CSV reports | `$0.00` (< 5GB Free Tier) |
| 6 | **Amazon EC2 & Amplify** | Live Ubuntu EC2 server with zero-key IAM Role (`nexora-ec2-role`) + `amplify.yml` CI/CD (51 pytest checks) | `< $0.01/run` Cloud / `$0.00` Local |

---

## ✨ Key Application Modules (5 Interactive Tabs)

1. **🎨 Campaign Studio & Live Demo:** Build briefs for catalog products to generate dual A/B ad variants (`Option A` & `Option B`), or trigger one-click attack scenarios (*Wrong Price*, *Absent Feature*, *Prohibited Word*, *Combined*) to watch Version 1 fail and auto-revise into Compliant Version 2.
2. **🔍 Comparison & Approval Gate:** Review Option A vs. Option B side-by-side with expandable **Version History**, compliance badges, and mandatory human **APPROVE / REJECT** sign-off.
3. **📦 Catalog & Brand Guidelines Editor:** Dynamically edit official prices, approved specs, absent-feature traps, prohibited words, or add new products live with zero code changes.
4. **📊 Evaluation Benchmark & Audit Ledger:** Run the automated **20-Scenario Benchmark** (`100%` Compliance Accuracy, `100%` Violation Block Rate, `0.2 ms` avg latency) and export the Audit Ledger to CSV.
5. **☁️ AWS Cloud Control Center:** View architecture, inspect live source code, review `amplify.yml` and Step Functions ASL JSON, and trigger 1-click **Provision / Teardown** FinOps automation.

---

## 📊 Quantitative Results

| Metric | Result | Notes |
| :--- | :---: | :--- |
| **Compliance Accuracy** | **100.0%** | Verified across all 20 benchmark scenarios |
| **Violation Block Rate** | **100.0%** | Zero non-compliant ads bypass deterministic guardrails |
| **Automated Unit Tests** | **51 / 51 Passed** | Executed via `pytest tests/` in CI/CD |
| **Avg. Validation Latency** | **0.2 ms** | Deterministic rule engine (`src/validator.py`) |
| **Estimated Cloud Cost** | **< $0.01 / run** | `$0.00` in Local Safe Mode + 1-click Teardown |

---

## 🚀 Quick Start & Cloud Deployment

### 1. Clone & Install
```bash
git clone [https://github.com/nhahub/NHA-5-133.git](https://github.com/nhahub/NHA-5-133.git)
cd NHA-5-133
python3 -m venv venv
source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Provision AWS Resources (Automated IaC)
*On Amazon EC2 attached to an IAM Instance Role (no hardcoded keys required):*
```bash
export AWS_DEFAULT_REGION=us-east-1
python3 aws_cloud/setup_aws_resources.py
```

### 3. Run Unit Tests & Launch App
```bash
pytest tests/ -v
streamlit run app.py --server.port 8501 --server.address 0.0.0.0
```

### 4. FinOps Teardown (Post-Evaluation Cleanup)
```bash
python3 aws_cloud/cleanup_aws_resources.py
```

---

## 📂 Repository Structure

```text
NHA-5-133/
├── app.py                        # Multi-tab Streamlit web application
├── requirements.txt              # Python dependencies
├── amplify.yml                   # AWS Amplify CI/CD & automated pytest spec
├── src/                          # Core engine (validator, generator, bedrock_client, catalog)
├── aws_cloud/                    # Cloud IaC scripts (setup, cleanup, lambda_validator, ASL JSON)
├── data/                         # Dynamic product catalog & brand guidelines
├── tests/                        # 51 automated pytest unit & compliance tests
└── *.docx / *.pptx               # Milestone & final capstone documentation and slides
```

---

## 👥 Capstone Team — Project 03

| Name | Role |
| :--- | :--- |
| **Hegazy Adel** | Team Lead & ML Cloud Architect |
| **Ahmed Hamdy** | Lead ML & Prompt Engineer |
| **Ahmed Abdelkader** | Serverless Backend Engineer |
| **Ahmed Gehad** | Frontend UI/UX Engineer |
