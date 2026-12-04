import json
import logging
import re
from dataclasses import dataclass
from typing import Any

import httpx

logger = logging.getLogger("codefact.deepseek")

# DeepSeek-V3 standard pricing (USD per 1M tokens)
PRICE_INPUT_PER_M = 0.27
PRICE_OUTPUT_PER_M = 1.10


class DeepSeekUnavailableError(RuntimeError):
    """Raised when API key is missing, mock_mode is active, or budget cap is reached."""


@dataclass
class LLMResult:
    data: dict[str, Any]
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float


def estimate_cost_usd(prompt_tokens: int, completion_tokens: int) -> float:
    return (prompt_tokens * PRICE_INPUT_PER_M + completion_tokens * PRICE_OUTPUT_PER_M) / 1_000_000.0


def _extract_json_object(content: str) -> dict[str, Any]:
    text = content.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    match = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if match:
        parsed = json.loads(match.group(0))
        if isinstance(parsed, dict):
            return parsed
    raise ValueError(f"Model did not return valid JSON object: {text[:250]}")


class DeepSeekClient:
    def __init__(self, config: dict[str, Any], spend: dict[str, Any]) -> None:
        self.api_key = (config.get("api_key") or "").strip()
        self.base_url = (config.get("base_url") or "https://api.deepseek.com/v1").rstrip("/")
        self.model = config.get("model") or "deepseek-chat"
        self.daily_budget = float(config.get("daily_budget_usd", 1.0))
        self.total_budget = float(config.get("total_budget_usd", 5.0))
        self.mock_mode = bool(config.get("mock_mode", False))
        self.daily_spent = float(spend.get("daily_cost_usd", 0.0))
        self.total_spent = float(spend.get("total_cost_usd", 0.0))

    def ensure_available(self) -> None:
        if self.mock_mode:
            raise DeepSeekUnavailableError("mock_mode_enabled")
        if not self.api_key:
            raise DeepSeekUnavailableError("api_key_not_configured")
        if self.daily_spent >= self.daily_budget:
            raise DeepSeekUnavailableError(f"daily_budget_exceeded:${self.daily_spent:.4f}/${self.daily_budget:.2f}")
        if self.total_spent >= self.total_budget:
            raise DeepSeekUnavailableError(f"total_budget_exceeded:${self.total_spent:.4f}/${self.total_budget:.2f}")

    def chat_json(self, system_prompt: str, user_prompt: str, temperature: float = 0.2, max_tokens: int = 1600) -> LLMResult:
        self.ensure_available()
        url = f"{self.base_url}/chat/completions"
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        with httpx.Client(timeout=45.0) as client:
            resp = client.post(url, json=payload, headers=headers)
            resp.raise_for_status()
            body = resp.json()

        choices = body.get("choices") or []
        if not choices:
            raise ValueError("Empty choices from DeepSeek API")
        content = choices[0].get("message", {}).get("content", "")
        usage = body.get("usage") or {}
        p_tok = int(usage.get("prompt_tokens", 0))
        c_tok = int(usage.get("completion_tokens", 0))
        cost = estimate_cost_usd(p_tok, c_tok)
        self.daily_spent += cost
        self.total_spent += cost
        data = _extract_json_object(content)
        return LLMResult(data=data, prompt_tokens=p_tok, completion_tokens=c_tok, cost_usd=cost)
