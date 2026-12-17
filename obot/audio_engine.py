"""Áudio 100% gratuito do obot.jotap: TTS (edge-tts) e transcrição/resumo de áudios encaminhados."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from pathlib import Path

import requests

from obot.ai_engine import ask_ai
from obot.config import GROQ_API_KEY, TMP_DIR

logger = logging.getLogger(__name__)

VOZES_PT = {
    "padrao": "pt-BR-AntonioNeural",
    "maira": "pt-BR-FranciscaNeural",
    "marialuisa": "pt-BR-ThalitaMultilingualNeural",
    "jeff": "pt-BR-AntonioNeural",
}


def limpar_para_fala(texto: str) -> str:
    t = re.sub(r"<[^>]+>", " ", texto or "")
    t = re.sub(r"https?://\S+", "", t)
    t = re.sub(r"[*_`#•▪►▸📌📖💡✅🙏🕵️🔍🗣️📄🔗🔥🆕📦📅💰📈🏛️🔎⚠️🚨🎥🎙️🌍🏷️🛡️🎧📻]+", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t[:2600]


def gerar_audio_tts(texto: str, perfil: str = "padrao") -> Path | None:
    """Gera MP3 com voz natural em português usando edge-tts (100% grátis, sem chave)."""
    limpo = limpar_para_fala(texto)
    if not limpo:
        return None
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha1(f"{perfil}:{limpo[:200]}".encode("utf-8")).hexdigest()[:10]
    out_path = TMP_DIR / f"audio_{h}.mp3"
    voice = VOZES_PT.get(perfil, VOZES_PT["padrao"])

    async def _run() -> None:
        import edge_tts

        comm = edge_tts.Communicate(limpo, voice)
        await comm.save(str(out_path))

    try:
        asyncio.run(_run())
        return out_path if out_path.exists() and out_path.stat().st_size > 500 else None
    except Exception as exc:
        logger.warning("edge-tts falhou: %s", exc)
        return None


def transcrever_e_resumir_audio(audio_path: Path) -> str:
    """Transcreve áudio longo encaminhado (via Groq Whisper gratuito) e devolve 3 pontos curtos."""
    if not GROQ_API_KEY:
        return (
            "🎙️ <b>Transcrição de áudio</b>\n"
            "Para transcrever áudios longos encaminhados gratuitamente, adicione o secret <code>GROQ_API_KEY</code> "
            "(chave grátis em console.groq.com)."
        )
    try:
        with open(audio_path, "rb") as fh:
            r = requests.post(
                "https://api.groq.com/openai/v1/audio/transcriptions",
                headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
                data={"model": "whisper-large-v3-turbo", "language": "pt"},
                files={"file": (audio_path.name, fh)},
                timeout=90,
            )
        if r.status_code != 200:
            return f"⚠️ Não consegui transcrever o áudio agora (HTTP {r.status_code})."
        transcricao = (r.json().get("text") or "").strip()
        if not transcricao:
            return "🎙️ Áudio vazio ou sem fala compreensível."
        resumo = ask_ai(
            "Resuma a transcrição deste áudio em exatamente 3 tópicos curtos e diretos em português, destacando o que a pessoa pediu ou decidiu.",
            transcricao[:6000],
            fallback=f"• {transcricao[:450]}",
        )
        return f"🎙️ <b>Resumo do áudio encaminhado:</b>\n\n{resumo}"
    except Exception as exc:
        logger.warning("Erro ao transcrever áudio: %s", exc)
        return "⚠️ Erro temporário ao transcrever o áudio."
