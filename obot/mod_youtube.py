"""Pente fino de vídeos e canais do YouTube: transcrição limpa (sem [música]) + resumo inteligente com minutagem."""

from __future__ import annotations

import logging
import re

import requests

from obot.ai_engine import ask_ai
from obot.mod_vigia import _parse_feed, esc, fetch_text

logger = logging.getLogger(__name__)


def extrair_video_id(url: str) -> str | None:
    m = re.search(r"(?:v=|youtu\.be/|shorts/|live/)([A-Za-z0-9_-]{11})", url or "")
    return m.group(1) if m else None


def canal_youtube_rss(url: str) -> str | None:
    """Converte link de canal do YouTube (@handle ou /channel/UC...) para o feed RSS oficial de vídeos."""
    if not re.search(r"youtube\.com/(?:@|channel/|c/)", url or "", re.I):
        return None
    m_ch = re.search(r"channel/(UC[A-Za-z0-9_-]{20,})", url)
    if m_ch:
        return f"https://www.youtube.com/feeds/videos.xml?channel_id={m_ch.group(1)}"
    try:
        h = fetch_text(url, timeout=15)
        m_id = re.search(r'"(?:externalId|channelId)"\s*:\s*"(UC[A-Za-z0-9_-]{20,})"', h)
        if m_id:
            return f"https://www.youtube.com/feeds/videos.xml?channel_id={m_id.group(1)}"
    except Exception:
        pass
    return None


def _titulo_youtube(vid: str) -> str:
    try:
        r = requests.get(f"https://www.youtube.com/oembed?url=https://youtu.be/{vid}&format=json", timeout=10)
        if r.status_code == 200:
            d = r.json()
            return f"{d.get('title', '')} ({d.get('author_name', '')})".strip()
    except Exception:
        pass
    return ""


def _fmt_min(seg: float) -> str:
    s = int(seg)
    return f"{s // 60:02d}:{s % 60:02d}"


def _limpar_fala(txt: str) -> str:
    t = re.sub(r"\[(?:m[úu]sica|aplausos|risos|music|applause|__+)\]", "", txt or "", flags=re.I)
    return re.sub(r"\s+", " ", t).strip()


def resumir_youtube(url: str) -> str:
    # Se for canal do YouTube (@handle), lista os últimos vídeos reais do canal
    rss = canal_youtube_rss(url)
    if rss:
        try:
            vids = _parse_feed(fetch_text(rss, timeout=15))
            if vids:
                linhas = [f"🎥 <b>Últimos vídeos do canal ({len(vids)}):</b>\n"]
                for v in vids[:6]:
                    linhas.append(f'▶️ <a href="{esc(v["link"])}"><b>{esc(v["titulo"])}</b></a>' + (f"\n🕒 {esc(v['data'])}" if v.get("data") else ""))
                return "\n\n".join(linhas)
        except Exception:
            pass

    vid = extrair_video_id(url)
    if not vid:
        return "🎥 Não reconheci o link do YouTube. Mande o link de um vídeo (youtu.be/...) ou de um canal (youtube.com/@...)."

    titulo = _titulo_youtube(vid)
    try:
        from youtube_transcript_api import YouTubeTranscriptApi

        api = YouTubeTranscriptApi()
        if hasattr(api, "fetch"):
            trechos = list(api.fetch(vid, languages=["pt", "pt-BR", "en", "es"]))
            brutos = [(getattr(t, "start", 0.0), getattr(t, "text", "")) for t in trechos]
        else:
            trechos = YouTubeTranscriptApi.get_transcript(vid, languages=["pt", "pt-BR", "en", "es"])
            brutos = [(t.get("start", 0.0), t.get("text", "")) for t in trechos]
    except Exception as exc:
        logger.warning("YouTube transcrição falhou (%s): %s", vid, exc)
        return (
            f"🎥 <b>{esc(titulo or 'YouTube')}</b>\n"
            "Esse vídeo não liberou legenda/transcrição pública automática.\n"
            f'🔗 <a href="https://youtu.be/{vid}">Abrir vídeo</a>'
        )

    # Filtra [música] e agrupa falas em blocos reais de ~45s
    blocos: list[tuple[float, str]] = []
    cur_t, cur_txt = 0.0, []
    for st, raw in brutos:
        fala = _limpar_fala(raw)
        if not fala:
            continue
        if not cur_txt:
            cur_t = st
        cur_txt.append(fala)
        if st - cur_t >= 45 or len(" ".join(cur_txt)) >= 280:
            blocos.append((cur_t, " ".join(cur_txt)))
            cur_txt = []
    if cur_txt:
        blocos.append((cur_t, " ".join(cur_txt)))

    if not blocos:
        return f"🎥 <b>{esc(titulo or 'YouTube')}</b>\nO vídeo tem apenas música/efeitos na legenda automática, sem fala transcrita."

    texto_marcado = "\n".join(f"[{_fmt_min(st)}] {txt}" for st, txt in blocos)
    fallback = "\n".join(f"• [{_fmt_min(st)}] {txt[:180]}…" for st, txt in blocos[:5])
    resumo = ask_ai(
        "Você é um jornalista investigativo. Analise a transcrição deste vídeo do YouTube em português e entregue:\n"
        "📌 O que realmente aconteceu (2 a 3 frases claras)\n"
        "⏱️ Principais momentos (4 a 5 pontos com a minutagem [MM:SS] exata e o que foi dito)\n"
        "🔎 Ponto mais chamativo ou fora do comum do vídeo.\n"
        "Escreva em português natural, direto e sem repetir texto.",
        f"Título: {titulo}\n\nTranscrição:\n{texto_marcado[:9000]}",
        fallback=fallback,
    )
    cab = f"🎥 <b>Pente Fino do YouTube</b>" + (f"\n🎬 <b>{esc(titulo)}</b>" if titulo else "")
    return f"{cab}\n\n{esc(resumo)}\n\n🔗 <a href=\"https://youtu.be/{vid}\">Abrir vídeo no YouTube</a>"
