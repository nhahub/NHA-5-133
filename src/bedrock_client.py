"""
bedrock_client.py (src/)
========================
Thin wrapper around AWS Bedrock for text and image generation.
Used in Live AWS Cloud Mode. Falls back gracefully in Local Safe Mode.
"""

import json
import base64
import boto3
from botocore.exceptions import ClientError, NoCredentialsError


# Cost guardrail constants
MAX_INPUT_TOKENS  = 1500
MAX_OUTPUT_TOKENS = 600
COST_PER_RUN_LIMIT_USD = 0.05

TEXT_MODEL_IDS = [
    "amazon.nova-lite-v1:0",
    "anthropic.claude-3-haiku-20240307-v1:0",
]
IMAGE_MODEL_IDS = [
    "amazon.nova-canvas-v1:0",
    "amazon.titan-image-generator-v2:0",
]


class BedrockClient:

    def __init__(self, region: str = "us-east-1", profile: str = None):
        self.region = region
        session = boto3.Session(profile_name=profile) if profile else boto3.Session()
        self.client = session.client("bedrock-runtime", region_name=region)
        self.token_usage = {"input": 0, "output": 0}
        self.estimated_cost_usd = 0.0

    def _estimate_cost(self, input_tokens: int, output_tokens: int, model_id: str) -> float:
        # Approximate pricing (USD per 1K tokens) – conservative for Free Tier
        rates = {
            "amazon.nova-lite-v1:0":                    (0.00006, 0.00024),
            "anthropic.claude-3-haiku-20240307-v1:0":   (0.00025, 0.00125),
        }
        rate = rates.get(model_id, (0.0003, 0.0015))
        return (input_tokens * rate[0] + output_tokens * rate[1]) / 1000

    def generate_text(
        self, prompt: str, model_id: str = "amazon.nova-lite-v1:0", system_prompt: str = ""
    ) -> str:
        """
        Call Bedrock text model. Returns generated text.
        Enforces token budget and cost guardrail.
        """
        if self.estimated_cost_usd >= COST_PER_RUN_LIMIT_USD:
            raise RuntimeError(
                f"Cost guardrail triggered: estimated cost ${self.estimated_cost_usd:.4f} "
                f"exceeds limit ${COST_PER_RUN_LIMIT_USD:.2f}. "
                "Switch to Local Safe Mode or increase limit."
            )

        if "anthropic" in model_id:
            body = {
                "anthropic_version": "bedrock-2023-05-31",
                "max_tokens": MAX_OUTPUT_TOKENS,
                "messages": [{"role": "user", "content": prompt}],
            }
            if system_prompt:
                body["system"] = system_prompt
        else:
            # Amazon Nova format
            body = {
                "messages": [{"role": "user", "content": [{"text": prompt}]}],
                "inferenceConfig": {"maxNewTokens": MAX_OUTPUT_TOKENS},
            }
            if system_prompt:
                body["system"] = [{"text": system_prompt}]

        response = self.client.invoke_model(
            modelId=model_id,
            body=json.dumps(body),
            contentType="application/json",
            accept="application/json",
        )
        resp_body = json.loads(response["body"].read())

        # Extract text
        if "anthropic" in model_id:
            text = resp_body["content"][0]["text"]
            in_tok  = resp_body.get("usage", {}).get("input_tokens", 0)
            out_tok = resp_body.get("usage", {}).get("output_tokens", 0)
        else:
            text = resp_body["output"]["message"]["content"][0]["text"]
            in_tok  = resp_body.get("usage", {}).get("inputTokens", 0)
            out_tok = resp_body.get("usage", {}).get("outputTokens", 0)

        self.token_usage["input"]  += in_tok
        self.token_usage["output"] += out_tok
        self.estimated_cost_usd    += self._estimate_cost(in_tok, out_tok, model_id)
        return text

    def generate_image(
        self,
        prompt: str,
        model_id: str = "amazon.nova-canvas-v1:0",
        width: int = 1024,
        height: int = 1024,
    ) -> bytes:
        """
        Call Bedrock image model. Returns raw PNG bytes.
        """
        if "nova-canvas" in model_id:
            body = {
                "taskType": "TEXT_IMAGE",
                "textToImageParams": {"text": prompt},
                "imageGenerationConfig": {
                    "numberOfImages": 1,
                    "width": width,
                    "height": height,
                    "quality": "standard",
                },
            }
        else:
            # Titan Image Generator
            body = {
                "taskType": "TEXT_IMAGE",
                "textToImageParams": {"text": prompt},
                "imageGenerationConfig": {
                    "numberOfImages": 1,
                    "width": width,
                    "height": height,
                    "cfgScale": 8.0,
                },
            }

        response = self.client.invoke_model(
            modelId=model_id,
            body=json.dumps(body),
            contentType="application/json",
            accept="application/json",
        )
        resp_body = json.loads(response["body"].read())
        b64_image = resp_body["images"][0]
        return base64.b64decode(b64_image)

    def test_connection(self) -> dict:
        """Quick connectivity test."""
        try:
            result = self.generate_text(
                "Reply with exactly: OK",
                model_id=TEXT_MODEL_IDS[0],
            )
            return {"success": True, "response": result}
        except NoCredentialsError:
            return {"success": False, "error": "AWS credentials not configured."}
        except ClientError as e:
            return {"success": False, "error": str(e)}
        except Exception as e:
            return {"success": False, "error": str(e)}
