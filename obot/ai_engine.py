"""Motor de IA 4 camadas do obot.jotap (Gemini 2.5 thinkingBudget=0 -> Gemma -> Groq/OpenRouter -> Offline)."""

from __future__ import annotations

import logging
import time

import requests

from obot.config import (
    GEMINI_API_KEY,
    GEMINI_MODEL,
    GROQ_API_KEY,
    GROQ_MODEL,
    OPENROUTER_API_KEY,
    OPENROUTER_MODEL,
)

logger = logging.getLogger(__name__)


def _call_gemini(system_prompt: str, user_prompt: str) -> str:
    models = list(
        dict.fromkeys(
            m
            for m in (
                GEMINI_MODEL,
                "gemini-2.5-flash",
                "gemini-2.5-flash-lite",
                "gemini-2.0-flash",
                "gemini-2.0-flash-lite",
                "gemma-3-27b-it",
                "gemma-3-12b-it",
            )
            if m
        )
    )
    last_err = ""
    for round_n in range(2):
        for model in models:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_API_KEY}"
            gen_cfg: dict = {"temperature": 0.7, "maxOutputTokens": 8192}
            if "2.5" in model.lower():
                gen_cfg["thinkingConfig"] = {"thinkingBudget": 0}
            if model.lower().startswith("gemma"):
                payload = {
                    "contents": [{"role": "user", "parts": [{"text": f"{system_prompt}\n\n---\n\n{user_prompt}"}]}],
                    "generationConfig": gen_cfg,
                }
            else:
                payload = {
                    "system_instruction": {"parts": [{"text": system_prompt}]},
                    "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                    "generationConfig": gen_cfg,
                }
            try:
                r = requests.post(url, json=payload, timeout=40)
            except requests.RequestException as exc:
                last_err = str(exc)
                continue
            if r.status_code != 200:
                last_err = f"{model} HTTP {r.status_code}"
                continue
            parts = ((r.json().get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
            txt = "".join(p.get("text", "") for p in parts).strip()
            if txt:
                return txt
        if round_n == 0:
            time.sleep(2)
    raise RuntimeError(f"Gemini/Gemma indisponível: {last_err}")


def _call_openai_compat(base_url: str, key: str, models: list[str], system_prompt: str, user_prompt: str) -> str:
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    last_err = ""
    for model in dict.fromkeys(m for m in models if m):
        payload = {
            "model": model,
            "temperature": 0.7,
            "max_tokens": 4096,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        try:
            r = requests.post(base_url, headers=headers, json=payload, timeout=45)
        except requests.RequestException as exc:
            last_err = str(exc)
            continue
        if r.status_code != 200:
            last_err = f"{model} HTTP {r.status_code}"
            continue
        txt = ((r.json().get("choices") or [{}])[0].get("message") or {}).get("content", "").strip()
        if txt:
            return txt
    raise RuntimeError(last_err or "Provedor indisponível")


def ask_ai(system_prompt: str, user_prompt: str, fallback: str = "") -> str:
    """Chama IA 100% na nuvem com fallback em cascata (Gemini -> Groq -> OpenRouter -> fallback determinístico sem IA)."""
    if GEMINI_API_KEY:
        try:
            return _call_gemini(system_prompt, user_prompt)
        except Exception as exc:
            logger.warning("IA Camada 1 (Gemini/Gemma) falhou: %s", exc)
    if GROQ_API_KEY:
        try:
            return _call_openai_compat(
                "https://api.groq.com/openai/v1/chat/completions",
                GROQ_API_KEY,
                [GROQ_MODEL, "openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b"],
                system_prompt,
                user_prompt,
            )
        except Exception as exc:
            logger.warning("IA Camada 2A (Groq) falhou: %s", exc)
    if OPENROUTER_API_KEY:
        try:
            return _call_openai_compat(
                "https://openrouter.ai/api/v1/chat/completions",
                OPENROUTER_API_KEY,
                [OPENROUTER_MODEL, "meta-llama/llama-3.3-70b-instruct:free", "google/gemma-3-27b-it:free"],
                system_prompt,
                user_prompt,
            )
        except Exception as exc:
            logger.warning("IA Camada 2B (OpenRouter) falhou: %s", exc)
    return fallback


def ask_vision(image_bytes: bytes, prompt: str, mime: str = "image/jpeg") -> str:
    """Analisa foto/print encaminhado (Gemini Vision ou Groq/OpenRouter Vision, 100% na nuvem)."""
    import base64

    b64 = base64.b64encode(image_bytes).decode("ascii")
    if GEMINI_API_KEY:
        for model in ("gemini-2.5-flash", "gemini-2.0-flash"):
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_API_KEY}"
            payload = {
                "contents": [
                    {
                        "role": "user",
                        "parts": [
                            {"text": prompt},
                            {"inline_data": {"mime_type": mime, "data": b64}},
                        ],
                    }
                ],
                "generationConfig": {"temperature": 0.4, "maxOutputTokens": 4096},
            }
            try:
                r = requests.post(url, json=payload, timeout=45)
                if r.status_code == 200:
                    parts = ((r.json().get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
                    txt = "".join(p.get("text", "") for p in parts).strip()
                    if txt:
                        return txt
            except Exception as exc:
                logger.warning("Gemini Vision (%s) falhou: %s", model, exc)

    if OPENROUTER_API_KEY:
        try:
            r = requests.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers={"Authorization": f"Bearer {OPENROUTER_API_KEY}", "Content-Type": "application/json"},
                json={
                    "model": "google/gemma-3-27b-it:free",
                    "messages": [
                        {
                            "role": "user",
                            "content": [
                                {"type": "text", "text": prompt},
                                {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
                            ],
                        }
                    ],
                },
                timeout=45,
            )
            if r.status_code == 200:
                txt = ((r.json().get("choices") or [{}])[0].get("message") or {}).get("content", "").strip()
                if txt:
                    return txt
        except Exception as exc:
            logger.warning("OpenRouter Vision falhou: %s", exc)

    return (
        "📸 Recebi a imagem! Para ler prints e fotos automaticamente na nuvem, adicione também o secret "
        "<code>GEMINI_API_KEY</code> (grátis no Google AI Studio) ou <code>OPENROUTER_API_KEY</code> no GitHub."
    )
