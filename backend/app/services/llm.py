from __future__ import annotations

from typing import Any
import httpx

from app.config import get_settings


class LLMService:
    """
    Optional pluggable LLM client supporting Google Gemini, OpenAI, and Anthropic.
    Returns (text, provider_name) or (None, 'quant_engine') if unconfigured or unavailable.
    """

    def generate(
        self,
        prompt: str,
        system_instruction: str = "You are a concise institutional quantitative equity & crypto research analyst.",
        max_tokens: int = 420,
    ) -> tuple[str | None, str]:
        settings = get_settings()
        provider = settings.active_llm_provider()
        if provider == "none":
            return None, "quant_engine"

        try:
            if provider == "gemini":
                text = self._call_gemini(settings.gemini_api_key, settings.gemini_model, system_instruction, prompt, max_tokens)
                if text:
                    return text, f"gemini:{settings.gemini_model}"
            elif provider == "openai":
                text = self._call_openai(settings.openai_api_key, settings.openai_model, system_instruction, prompt, max_tokens)
                if text:
                    return text, f"openai:{settings.openai_model}"
            elif provider == "anthropic":
                text = self._call_anthropic(settings.anthropic_api_key, settings.anthropic_model, system_instruction, prompt, max_tokens)
                if text:
                    return text, f"anthropic:{settings.anthropic_model}"
        except Exception:
            pass

        return None, "quant_engine"

    def _call_gemini(
        self, api_key: str, model: str, system_instruction: str, prompt: str, max_tokens: int
    ) -> str | None:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        payload: dict[str, Any] = {
            "system_instruction": {"parts": [{"text": system_instruction}]},
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.25, "maxOutputTokens": max_tokens},
        }
        with httpx.Client(timeout=12.0) as client:
            resp = client.post(url, params={"key": api_key}, json=payload)
            if resp.status_code != 200:
                return None
            data = resp.json()
            candidates = data.get("candidates") or []
            if not candidates:
                return None
            parts = (candidates[0].get("content") or {}).get("parts") or []
            text = "".join(p.get("text", "") for p in parts).strip()
            return text or None

    def _call_openai(
        self, api_key: str, model: str, system_instruction: str, prompt: str, max_tokens: int
    ) -> str | None:
        url = "https://api.openai.com/v1/chat/completions"
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        payload = {
            "model": model,
            "temperature": 0.25,
            "max_tokens": max_tokens,
            "messages": [
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": prompt},
            ],
        }
        with httpx.Client(timeout=12.0) as client:
            resp = client.post(url, headers=headers, json=payload)
            if resp.status_code != 200:
                return None
            choices = resp.json().get("choices") or []
            if not choices:
                return None
            return (choices[0].get("message") or {}).get("content", "").strip() or None

    def _call_anthropic(
        self, api_key: str, model: str, system_instruction: str, prompt: str, max_tokens: int
    ) -> str | None:
        url = "https://api.anthropic.com/v1/messages"
        headers = {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }
        payload = {
            "model": model,
            "max_tokens": max_tokens,
            "system": system_instruction,
            "messages": [{"role": "user", "content": prompt}],
        }
        with httpx.Client(timeout=12.0) as client:
            resp = client.post(url, headers=headers, json=payload)
            if resp.status_code != 200:
                return None
            content = resp.json().get("content") or []
            text = "".join(block.get("text", "") for block in content if block.get("type") == "text").strip()
            return text or None


llm_service = LLMService()
