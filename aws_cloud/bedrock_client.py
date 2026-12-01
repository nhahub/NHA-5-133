"""
aws_cloud/bedrock_client.py
============================
Production Bedrock client for Live AWS Cloud Mode.
Identical to src/bedrock_client.py – duplicated here for clarity in the
AWS Cloud Control Center tab and for direct Lambda/Step Functions use.
"""

# Re-export from src for DRY principle
from src.bedrock_client import BedrockClient, TEXT_MODEL_IDS, IMAGE_MODEL_IDS  # noqa: F401
