import json
from dataclasses import dataclass
from typing import Dict, Any, List, Iterator
import requests


@dataclass
class LocalAIConfig:
    provider: str
    base_url: str
    model: str
    temperature: float = 0.10
    request_timeout: float | None = None


class LocalAIClient:
    def __init__(self, config: LocalAIConfig):
        self.config = config

    def chat(self, messages: List[Dict[str, Any]], model_override: str | None = None) -> str:
        if self.config.provider.lower() == "ollama":
            return self._chat_ollama(messages, model_override=model_override)
        raise ValueError(f"Unsupported provider: {self.config.provider}")

    def chat_stream(self, messages: List[Dict[str, Any]], model_override: str | None = None) -> Iterator[str]:
        if self.config.provider.lower() == "ollama":
            yield from self._chat_ollama_stream(messages, model_override=model_override)
            return
        raise ValueError(f"Unsupported provider: {self.config.provider}")

    def _chat_ollama(self, messages: List[Dict[str, Any]], model_override: str | None = None) -> str:
        url = self.config.base_url.rstrip("/") + "/api/chat"
        payload: Dict[str, Any] = {
            "model": model_override or self.config.model,
            "messages": messages,
            "stream": False,
            "options": {"temperature": self.config.temperature}
        }
        res = requests.post(url, json=payload, timeout=self.config.request_timeout)
        try:
            res.raise_for_status()
        except requests.HTTPError as exc:
            if exc.response is not None and exc.response.status_code == 404:
                return self._generate_ollama(messages, model_override=model_override)
            raise
        data = res.json()
        return data.get("message", {}).get("content", "")

    def _chat_ollama_stream(self, messages: List[Dict[str, Any]], model_override: str | None = None) -> Iterator[str]:
        url = self.config.base_url.rstrip("/") + "/api/chat"
        payload: Dict[str, Any] = {
            "model": model_override or self.config.model,
            "messages": messages,
            "stream": True,
            "options": {"temperature": self.config.temperature}
        }
        res = requests.post(url, json=payload, timeout=self.config.request_timeout, stream=True)
        try:
            res.raise_for_status()
        except requests.HTTPError as exc:
            if exc.response is not None and exc.response.status_code == 404:
                text = self._generate_ollama(messages, model_override=model_override)
                if text:
                    yield text
                return
            raise

        for line in res.iter_lines(decode_unicode=True):
            if not line:
                continue
            data = json.loads(line)
            chunk = data.get("message", {}).get("content", "")
            if chunk:
                yield chunk

    def _generate_ollama(self, messages: List[Dict[str, Any]], model_override: str | None = None) -> str:
        # /api/generate does not handle chat-style images as consistently as /api/chat.
        # Use it only as a text fallback.
        url = self.config.base_url.rstrip("/") + "/api/generate"
        payload: Dict[str, Any] = {
            "model": model_override or self.config.model,
            "prompt": self._messages_to_prompt(messages),
            "stream": False,
            "options": {"temperature": self.config.temperature}
        }
        res = requests.post(url, json=payload, timeout=self.config.request_timeout)
        res.raise_for_status()
        data = res.json()
        return data.get("response", "")

    def _messages_to_prompt(self, messages: List[Dict[str, Any]]) -> str:
        parts: List[str] = []
        for message in messages:
            role = message.get("role", "user").strip().upper()
            content = message.get("content", "").strip()
            if not content:
                continue
            parts.append(f"{role}:\n{content}")
        parts.append("ASSISTANT:")
        return "\n\n".join(parts)
