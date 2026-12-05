<div align="center">

# Nexora AI — Live Ad Fact-Checker & Compliant Campaign Studio

### Stop fake discounts, AI hallucinations, and misleading product ads before they reach customers.

*DEPI Capstone Project · Track: AWS Machine Learning*

![DEPI](https://img.shields.io/badge/DEPI-AWS_Machine_Learning-1E3A8A?style=for-the-badge)
![Python](https://img.shields.io/badge/Python-3.11+-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-SaaS_UI-FF4B4B?style=for-the-badge&logo=streamlit&logoColor=white)
![Gemini](https://img.shields.io/badge/Gemini_3.5_Flash-Live_AI-4285F4?style=for-the-badge&logo=google&logoColor=white)
![HuggingFace](https://img.shields.io/badge/HF_FLUX.1--schnell-Studio_Visuals-FFD21E?style=for-the-badge&logo=huggingface&logoColor=black)
![AWS](https://img.shields.io/badge/AWS-EC2_%7C_S3_%7C_DynamoDB-FF9900?style=for-the-badge&logo=amazonwebservices&logoColor=white)
![Tests](https://img.shields.io/badge/Pytest-51%2F51_Passing-10B981?style=for-the-badge)
![Accuracy](https://img.shields.io/badge/Benchmark-100%25_Accuracy-4F46E5?style=for-the-badge)

</div>
<img width="2752" height="1536" alt="Gemini_Generated_Image_z9rtljz9rtljz9rt" src="https://github.com/user-attachments/assets/6d513448-efbd-4224-9acf-1b4efce464d7" />

---

> [!IMPORTANT]
> **Executive Summary (In Plain English):**
> Online marketplaces (**Noon**, **Amazon**, social media) are flooded with fake "before-discount" prices, exaggerated battery/warranty promises, and AI-generated ads that invent fake product specs. **Nexora AI** acts as an automated truth gatekeeper: paste *any* live ad and official specs to verify every claim with evidence, get an **Ad Trust Score (0–100%)**, and rewrite a 100% truthful ad in one click — or generate compliant A/B campaigns with studio product visuals stored securely on **AWS**.

---

## Business Impact & Core Capabilities

| Capability | Business Problem Solved | How Nexora Delivers |
| :--- | :--- | :--- |
| **Live Ad Fact-Checker** | Catches fake discounts, inflated reference prices, and misleading claims on Noon, Amazon, or Meta ads. | Audits every claim against official specs, outputs a **Claim-by-Claim Verification Table** (`Verified` / `False` / `Misleading`), calculates an **Ad Trust Score**, and fixes the ad in 1 click (**Auto-Fix Ad**). |
| **Compliant Campaign Studio** | Eliminates manual copywriting bottlenecks and prevents generative AI from hallucinating specs. | Generates A/B ad variations with **Gemini 3.5 Flash** and 768px studio product photos with **Hugging Face FLUX.1-schnell**, with a human-in-the-loop approval flow. |
| **Hybrid Anti-Hallucination Engine** | Prevents the classic *"AI checking AI"* blind spot where two LLMs hallucinate together. | Combines **Deterministic Python Rules** (exact math, price, warranty, and absent-claim checks) with **Gemini 3.5 Flash Semantic Auditing** and an automatic self-correcting loop (`v1` rejected -> `v2` compliant). |
| **AWS Cloud Audit Trail** | Gives legal and marketing teams tamper-evident proof of compliance for consumer protection audits. | Uploads approved campaign visuals to **AWS S3** and logs every fact-check and approval in **AWS DynamoDB** via **EC2 IAM Roles** (zero hardcoded AWS credentials). |

---

## Verified Performance Metrics

| Metric | Result | Verification Method |
| :--- | :--- | :--- |
| **Compliance Detection Accuracy** | **100%** | 20 adversarial misleading-ad benchmark scenarios |
| **Automated Test Suite** | **51 / 51 Passing** | Offline `pytest` unit & workflow validation suite |
| **Product Coverage** | **14 Catalog + Unlimited Custom** | Works on built-in catalog items or *any* external Noon/Amazon product |
| **Price & Spec Leakage** | **0 Errors** | Stress-tested across all 14 products with short & long inputs |

---

## System Architecture

```mermaid
flowchart LR
    A[Noon / External Ad or Brief] --> B[Streamlit SaaS UI]
    B --> C[Hybrid Validator<br/>Python Rules + Gemini 3.5 Flash]
    C -->|Fails Rules| D[Auto-Revision Loop<br/>v1 -> v2 Compliant]
    D --> C
    C -->|Verified| E[HF FLUX.1-schnell<br/>768px Studio Visuals]
    C -->|Audit Record| F[(AWS DynamoDB<br/>nexora-audit-ledger)]
    E -->|Approved Assets| G[(AWS S3<br/>nexora-campaign-studio)]
```

> [!TIP]
> **Two Execution Modes Built In:**
> - **Local Safe Mode (`$0.00`):** Runs completely locally with JSON audit storage for zero-cost development and offline testing.
> - **Live AWS Cloud Mode:** Syncs generated visuals to **AWS S3** and audit records to **AWS DynamoDB** using the **EC2 IAM Role** automatically.

---

## Application Walkthrough (6 Clean Tabs)

1. **Live Ad Fact-Checker:** Paste any external listing (or click **Load Real Noon Ad Demo**), pick a catalog item or **Custom Product / Paste Official Specs**, run verification, and trigger **Auto-Fix Ad**.
2. **Campaign Studio:** Generate A/B marketing copy + live studio product photos, inspect compliance status, and approve the winning variant.
3. **Comparison & Approval:** Side-by-side review of generated variants with human-in-the-loop sign-off.
4. **Catalog & Brand Rules:** Source-of-truth database with 14 verified products, official prices, and tracked absent claims.
5. **Evaluation & Audit:** 20-scenario accuracy benchmark and full historical audit ledger.
6. **AWS Control Center:** Live cloud sync diagnostics for S3 bucket `nexora-campaign-studio` and DynamoDB table `nexora-audit-ledger`.

---

## Quick Start (Local Setup)

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Add your API keys in a local .env file (never commit .env to GitHub)
GEMINI_API_KEY=your_google_ai_studio_key
HF_TOKEN=your_hugging_face_token

# 3. Launch the web app
streamlit run app.py

# 4. Run the full test suite (51 tests)
pytest tests/ -q
```

---

## Project Team

| Member | Role & Track |
| :--- | :--- |
| **Hegazy Adel** | DEPI — AWS Machine Learning Track |
| **Ahmed Hamdy** | DEPI — AWS Machine Learning Track |
| **Ahmed Abdelkader** | DEPI — AWS Machine Learning Track |
| **Ahmed Gehad** | DEPI — AWS Machine Learning Track |
