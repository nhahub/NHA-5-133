"""
src/ai_client.py
================
Google Gemini API integration via the official `google-genai` SDK.
Uses `gemini-3.5-flash` as default model with automatic fallback to `gemini-3.5-flash-lite`.
Always falls back safely to deterministic offline engines when GEMINI_API_KEY
is absent, during pytest execution, or on transient API errors.
"""

import json
import os
import re
import sys
from pathlib import Path
from typing import Optional

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent.parent / ".env")
except Exception:
    pass


DEFAULT_GEMINI_MODEL = "gemini-3.5-flash"
FALLBACK_GEMINI_MODEL = "gemini-3.5-flash-lite"
GEMINI_MODELS = [DEFAULT_GEMINI_MODEL, FALLBACK_GEMINI_MODEL]


def is_pytest_running() -> bool:
    """Return True when executing under pytest so offline tests stay fast and isolated."""
    return bool(os.environ.get("PYTEST_CURRENT_TEST")) or ("pytest" in sys.modules)


def get_gemini_api_key() -> str:
    """Dynamically read GEMINI_API_KEY from environment."""
    return os.environ.get("GEMINI_API_KEY", "").strip()


def _import_genai():
    try:
        from google import genai
        from google.genai import types
        return genai, types
    except Exception:
        return None, None


def is_gemini_available() -> bool:
    """Return True when Gemini API key is configured, not in pytest, and SDK is installed."""
    if is_pytest_running() or not get_gemini_api_key():
        return False
    genai, _ = _import_genai()
    return genai is not None


class GeminiClient:
    """Thin wrapper around the official Google GenAI SDK with model fallback."""

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = (api_key if api_key is not None else get_gemini_api_key()).strip()

    def generate_text(
        self,
        prompt: str,
        system_instruction: str = "",
        temperature: float = 0.3,
        response_mime_type: Optional[str] = None,
    ) -> tuple[Optional[str], str]:
        """
        Generate text using Gemini 2.5 Flash with fallback to Gemini 2.0 Flash.
        Returns (text, model_used) or (None, "") on failure.
        """
        if not self.api_key or is_pytest_running():
            return None, ""

        genai, types = _import_genai()
        if genai is None:
            return None, ""

        try:
            client = genai.Client(api_key=self.api_key)
        except Exception:
            return None, ""

        for model_name in GEMINI_MODELS:
            try:
                config_kwargs: dict = {"temperature": temperature}
                if system_instruction:
                    config_kwargs["system_instruction"] = system_instruction
                if response_mime_type:
                    config_kwargs["response_mime_type"] = response_mime_type

                config = types.GenerateContentConfig(**config_kwargs)
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=config,
                )
                text = (getattr(response, "text", None) or "").strip()
                if text:
                    return text, model_name
            except Exception:
                continue

        return None, ""

    def generate_json(
        self,
        prompt: str,
        system_instruction: str = "",
        temperature: float = 0.2,
    ) -> tuple[Optional[dict], str]:
        """
        Generate structured JSON output using Gemini.
        Returns (parsed_dict, model_used) or (None, "") on failure.
        """
        raw, model_used = self.generate_text(
            prompt=prompt,
            system_instruction=system_instruction,
            temperature=temperature,
            response_mime_type="application/json",
        )
        if not raw:
            return None, ""

        cleaned = raw.strip()
        # Strip optional markdown code fences
        fence_match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", cleaned, flags=re.DOTALL | re.IGNORECASE)
        if fence_match:
            cleaned = fence_match.group(1).strip()

        try:
            parsed = json.loads(cleaned)
            if isinstance(parsed, dict):
                return parsed, model_used
        except Exception:
            # Attempt extracting outermost JSON object if extra prose surrounded it
            brace_match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
            if brace_match:
                try:
                    parsed = json.loads(brace_match.group(0))
                    if isinstance(parsed, dict):
                        return parsed, model_used
                except Exception:
                    pass

        return None, ""
