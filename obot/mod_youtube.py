"""Pente fino de vídeos e canais do YouTube: transcrição limpa (sem [música]) + resumo inteligente com minutagem."""

from __future__ import annotations

import json
import logging
import re
import urllib.parse
from datetime import timedelta

import requests

from obot.ai_engine import ask_ai
from obot.config import now_brt
from obot.mod_vigia import _parse_feed, esc, fetch_text

logger = logging.getLogger(__name__)

INVIDIOUS_MIRRORS = (
    "https://inv.nadeko.net",
    "https://yewtu.be",
    "https://invidious.nerdvpn.de",
)


def extrair_video_id(url: str) -> str | None:
    m = re.search(r"(?:v=|youtu\.be/|shorts/|live/)([A-Za-z0-9_-]{11})", url or "")
    return m.group(1) if m else None


def _extrair_channel_id(url: str) -> str | None:
    if not re.search(r"youtube\.com/(?:@|channel/|c/)", url or "", re.I):
        return None
    m_ch = re.search(r"channel/(UC[A-Za-z0-9_-]{20,})", url)
    if m_ch:
        return m_ch.group(1)
    try:
        h = fetch_text(url, timeout=15)
        m_id = (
            re.search(r'feeds/videos\.xml\?channel_id=(UC[A-Za-z0-9_-]{20,})', h)
            or re.search(r'<link[^>]+rel="canonical"[^>]+href="https://www\.youtube\.com/channel/(UC[A-Za-z0-9_-]{20,})"', h)
            or re.search(r'"externalId"\s*:\s*"(UC[A-Za-z0-9_-]{20,})"', h)
        )
        if m_id:
            return m_id.group(1)
    except Exception:
        pass
    return None


def canal_youtube_rss(url: str) -> str | None:
    """Converte link de canal do YouTube (@handle ou /channel/UC...) para o feed RSS oficial de vídeos."""
    cid = _extrair_channel_id(url)
    return f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}" if cid else None


def _relativo_para_data_br(txt: str) -> str:
    """Converte 'há 16 h', 'há 2 dias', '3 hours ago' em DD/MM/YYYY HHhMM (BRT)."""
    s = (txt or "").lower()
    m = re.search(r"(\d+)\s*(min|hora|horas|h\b|hour|hours|dia|dias|day|days|semana|semanas|week|weeks|m[êe]s|meses|month|months)", s)
    if not m:
        return ""
    n = int(m.group(1))
    u = m.group(2)
    if u.startswith("min"):
        delta = timedelta(minutes=n)
    elif u.startswith("h"):
        delta = timedelta(hours=n)
    elif u.startswith("d"):
        delta = timedelta(days=n)
    elif u.startswith(("sem", "w")):
        delta = timedelta(weeks=n)
    else:
        delta = timedelta(days=n * 30)
    return (now_brt() - delta).strftime("%d/%m/%Y %Hh%M")


def _checar_live_agora(url: str) -> dict[str, str] | None:
    """Detecta se o canal está AO VIVO agora acessando /live (100% gratuito, sem chave)."""
    sp = urllib.parse.urlsplit(url)
    path = re.sub(r"/(?:videos|streams|shorts|live|featured)/?$", "", sp.path.rstrip("/"), flags=re.I) + "/live"
    live_url = urllib.parse.urlunsplit((sp.scheme or "https", sp.netloc or "www.youtube.com", path, "", ""))
    try:
        r = requests.get(
            live_url,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36", "Accept-Language": "pt-BR,pt;q=0.9"},
            timeout=15,
        )
        if r.status_code != 200 or not re.search(r'"isLiveNow"\s*:\s*true', r.text):
            return None
        m_vid = re.search(r'<link rel="canonical" href="https://www\.youtube\.com/watch\?v=([A-Za-z0-9_-]{11})"', r.text)
        m_tit = re.search(r"<title>(.*?)</title>", r.text, re.S | re.I)
        if not (m_vid and m_tit):
            return None
        import html as html_lib
        tit = re.sub(r"\s*-\s*YouTube\s*$", "", html_lib.unescape(m_tit.group(1))).strip()
        if not tit:
            return None
        return {
            "titulo": f"🔴 AO VIVO AGORA: {tit[:160]}",
            "link": f"https://www.youtube.com/watch?v={m_vid.group(1)}",
            "data": now_brt().strftime("%d/%m/%Y %Hh%M"),
        }
    except Exception:
        return None


def _coletar_canal_html(url: str, aba: str = "videos") -> list[dict[str, str]]:
    """Alternativa direta sem RSS: lê ytInitialData (lockupViewModel / videoRenderer) das abas /videos ou /streams."""
    sp = urllib.parse.urlsplit(url)
    base_path = re.sub(r"/(?:videos|streams|shorts|live|featured)/?$", "", sp.path.rstrip("/"), flags=re.I)
    videos_url = urllib.parse.urlunsplit((sp.scheme or "https", sp.netloc or "www.youtube.com", f"{base_path}/{aba}", "", ""))
    r = requests.get(
        videos_url,
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36", "Accept-Language": "pt-BR,pt;q=0.9"},
        timeout=18,
    )
    r.raise_for_status()
    m = re.search(r"var ytInitialData = (\{.*?\});</script>", r.text)
    if not m:
        return []
    data = json.loads(m.group(1))
    out: list[dict[str, str]] = []
    vistos: set[str] = set()

    def _walk(obj):
        if len(out) >= 20:
            return
        if isinstance(obj, dict):
            lv = obj.get("lockupViewModel")
            if isinstance(lv, dict):
                vid = lv.get("contentId", "")
                lm = lv.get("metadata", {}).get("lockupMetadataViewModel", {})
                tit = lm.get("title", {}).get("content", "")
                rows = lm.get("metadata", {}).get("contentMetadataViewModel", {}).get("metadataRows", [])
                parts = [p.get("text", {}).get("content", "") for row in rows for p in row.get("metadataParts", [])]
                dt_str = ""
                for pt in parts:
                    dt_str = _relativo_para_data_br(pt)
                    if dt_str:
                        break
                if vid and tit and vid not in vistos:
                    vistos.add(vid)
                    out.append({"titulo": tit[:180], "link": f"https://www.youtube.com/watch?v={vid}", "data": dt_str})
            vr = obj.get("videoRenderer")
            if isinstance(vr, dict):
                vid = vr.get("videoId", "")
                tit = "".join(x.get("text", "") for x in vr.get("title", {}).get("runs", []))
                pub = vr.get("publishedTimeText", {}).get("simpleText", "")
                if vid and tit and vid not in vistos:
                    vistos.add(vid)
                    out.append({"titulo": tit[:180], "link": f"https://www.youtube.com/watch?v={vid}", "data": _relativo_para_data_br(pub)})
            for v in obj.values():
                _walk(v)
        elif isinstance(obj, list):
            for v in obj:
                _walk(v)

    _walk(data)
    return out


def coletar_canal_youtube(url: str) -> list[dict[str, str]]:
    """Coleta lives ao vivo (/live), vídeos (/videos) e lives recentes (/streams) do canal exato, com fallbacks RSS/Invidious/Jina."""
    combinados: list[dict[str, str]] = []
    vistos: set[str] = set()

    def _add(itens: list[dict[str, str]]):
        for it in itens:
            lk = it.get("link", "")
            if lk and lk not in vistos:
                vistos.add(lk)
                combinados.append(it)

    # 1. Live rolando agora (/live)
    live = _checar_live_agora(url)
    if live:
        _add([live])

    # 2. Aba /videos direta (canal exato, sem risco de RSS 503 ou channelId errado)
    try:
        _add(_coletar_canal_html(url, aba="videos")[:12])
    except Exception as exc:
        logger.info("YouTube /videos direto falhou (%s)…", exc)

    # 3. Aba /streams direta (lives recentes das últimas 24h)
    try:
        _add(_coletar_canal_html(url, aba="streams")[:8])
    except Exception as exc:
        logger.info("YouTube /streams direto falhou (%s)…", exc)

    if len(combinados) >= 3:
        # Mantém live ao vivo no topo e ordena o restante do mais recente para o mais antigo
        from obot.mod_vigia import _parse_data_br
        def _chave_ord(it: dict[str, str]):
            eh_live = 1 if it.get("titulo", "").startswith("🔴 AO VIVO") else 0
            dt = _parse_data_br(it.get("data", ""))
            return (eh_live, dt.timestamp() if dt else 0.0)
        combinados.sort(key=_chave_ord, reverse=True)
        return combinados[:25]

    # Fallback Camada 4: RSS oficial do YouTube (com channelId canônico)
    cid = _extrair_channel_id(url)
    if cid:
        try:
            _add(_parse_feed(fetch_text(f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}", timeout=12)))
            if combinados:
                return combinados[:25]
        except Exception as exc:
            logger.info("YouTube RSS oficial falhou (%s), tentando Invidious…", exc)

    # Fallback Camada 5: Mirrors open-source Invidious RSS
    if cid:
        for mirror in INVIDIOUS_MIRRORS:
            try:
                _add(_parse_feed(fetch_text(f"{mirror}/feed/channel/{cid}", timeout=12)))
                if combinados:
                    return combinados[:25]
            except Exception:
                continue

    # Fallback Camada 6: Jina Reader open-source
    try:
        raw_md = fetch_text("https://r.jina.ai/" + url, timeout=18)
        out: list[dict[str, str]] = []
        for tit, vid in re.findall(r"\[([^\]]{6,160})\]\(https?://(?:www\.)?youtube\.com/watch\?v=([A-Za-z0-9_-]{11})[^)]*\)", raw_md):
            out.append({"titulo": tit.strip(), "link": f"https://www.youtube.com/watch?v={vid}", "data": ""})
        _add(out[:20])
    except Exception:
        pass

    return combinados[:25]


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
    # Se for canal do YouTube (@handle), lista os últimos vídeos reais do canal (com 4 camadas de fallback)
    if re.search(r"youtube\.com/(?:@|channel/|c/)", url or "", re.I):
        vids = coletar_canal_youtube(url)
        if vids:
            linhas = [f"🎥 <b>Últimos vídeos do canal ({len(vids)}):</b>\n"]
            for v in vids[:6]:
                linhas.append(f'▶️ <a href="{esc(v["link"])}"><b>{esc(v["titulo"])}</b></a>' + (f"\n🕒 {esc(v['data'])}" if v.get("data") else ""))
            return "\n\n".join(linhas)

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


def _ffmpeg_bin() -> str | None:
    import shutil
    return shutil.which("ffmpeg")


def baixar_audio_youtube(url: str, max_mb: int = 46) -> tuple[Path | None, str, str]:
    """Baixa o áudio real do vídeo do YouTube (m4a/mp3 até 46 MB) via yt-dlp open-source.
    Devolve (Path | None, titulo, erro)."""
    import subprocess
    from pathlib import Path
    from obot.config import TMP_DIR

    vid = extrair_video_id(url)
    if not vid:
        return None, "", "Link de vídeo do YouTube inválido."
    titulo = _titulo_youtube(vid) or f"YouTube {vid}"
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    out_tpl = str(TMP_DIR / f"yt_aud_{vid}.%(ext)s")
    for p in TMP_DIR.glob(f"yt_aud_{vid}.*"):
        p.unlink(missing_ok=True)

    try:
        import yt_dlp
        opts = {
            "format": f"bestaudio[ext=m4a][filesize<{max_mb}M]/bestaudio[filesize<{max_mb}M]/bestaudio[ext=m4a]/bestaudio",
            "outtmpl": out_tpl,
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "extractor_args": {"youtube": {"player_client": ["android", "ios", "web"]}},
        }
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(f"https://www.youtube.com/watch?v={vid}", download=True)
            if info and info.get("title"):
                titulo = str(info["title"])
        arqs = sorted(TMP_DIR.glob(f"yt_aud_{vid}.*"), key=lambda x: x.stat().st_size, reverse=True)
        if not arqs:
            return None, titulo, "Não gerou arquivo de áudio."
        arq = arqs[0]
        # Se passou de max_mb ou não é m4a/mp3, converte com ffmpeg para MP3 64k (cabe >90 min em 46 MB)
        ff = _ffmpeg_bin()
        if ff and (arq.stat().st_size > max_mb * 1024 * 1024 or arq.suffix.lower() not in (".m4a", ".mp3")):
            mp3 = TMP_DIR / f"yt_aud_{vid}_ok.mp3"
            r = subprocess.run(
                [ff, "-hide_banner", "-loglevel", "error", "-y", "-i", str(arq),
                 "-vn", "-c:a", "libmp3lame", "-b:a", "64k", "-ac", "1", str(mp3)],
                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=180,
            )
            arq.unlink(missing_ok=True)
            if r.returncode == 0 and mp3.exists() and mp3.stat().st_size <= max_mb * 1024 * 1024:
                return mp3, titulo, ""
            mp3.unlink(missing_ok=True)
            return None, titulo, "Áudio maior que o limite de 50 MB do Telegram."
        if arq.stat().st_size > max_mb * 1024 * 1024:
            arq.unlink(missing_ok=True)
            return None, titulo, "Áudio maior que o limite de 50 MB do Telegram."
        return arq, titulo, ""
    except Exception as exc:
        logger.warning("yt-dlp áudio falhou (%s): %s", vid, exc)
        return None, titulo, str(exc)[:140]


def baixar_video_acelerado(url: str, vel: float = 1.5, max_mb: int = 46) -> tuple[Path | None, str, str]:
    """Baixa o vídeo compacto do YouTube e acelera vídeo+áudio (ex.: 1.5x) com ffmpeg para assistir no Telegram.
    Devolve (Path | None, titulo, erro)."""
    import subprocess
    from pathlib import Path
    from obot.config import TMP_DIR

    vid = extrair_video_id(url)
    if not vid:
        return None, "", "Link de vídeo do YouTube inválido."
    ff = _ffmpeg_bin()
    if not ff:
        return None, "", "ffmpeg indisponível no ambiente."
    titulo = _titulo_youtube(vid) or f"YouTube {vid}"
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    raw_tpl = str(TMP_DIR / f"yt_raw_{vid}.%(ext)s")
    out_mp4 = TMP_DIR / f"yt_spd_{vid}.mp4"
    for p in list(TMP_DIR.glob(f"yt_raw_{vid}.*")) + [out_mp4]:
        p.unlink(missing_ok=True)

    raw_arq: Path | None = None
    try:
        import yt_dlp
        opts = {
            "format": "best[height<=360][ext=mp4][filesize<45M]/best[height<=480][ext=mp4][filesize<45M]/worst[ext=mp4]/worst",
            "outtmpl": raw_tpl,
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "extractor_args": {"youtube": {"player_client": ["android", "ios", "web"]}},
        }
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(f"https://www.youtube.com/watch?v={vid}", download=True)
            if info and info.get("title"):
                titulo = str(info["title"])
            dur = float((info or {}).get("duration") or 0)
            if dur > 1800:  # >30 min em vídeo ultrapassa 50 MB do Telegram
                return None, titulo, "Vídeo muito longo (>30 min) para enviar em MP4 no Telegram; use 🎵 Áudio MP3."
        arqs = sorted(TMP_DIR.glob(f"yt_raw_{vid}.*"), key=lambda x: x.stat().st_size, reverse=True)
        if not arqs:
            return None, titulo, "Não foi possível baixar o vídeo."
        raw_arq = arqs[0]
        v_str = f"{vel:.2f}"
        cmd = [
            ff, "-hide_banner", "-loglevel", "error", "-y", "-i", str(raw_arq),
            "-filter_complex", f"[0:v]setpts=PTS/{v_str},scale='min(640,iw)':-2[v];[0:a]atempo={v_str}[a]",
            "-map", "[v]", "-map", "[a]",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "28",
            "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", str(out_mp4),
        ]
        r = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=240)
        if r.returncode != 0 or not out_mp4.exists():
            return None, titulo, "Falha ao acelerar o vídeo."
        if out_mp4.stat().st_size > max_mb * 1024 * 1024:
            out_mp4.unlink(missing_ok=True)
            return None, titulo, "Vídeo acelerado passou de 46 MB (limite do Telegram); use 🎵 Áudio MP3."
        return out_mp4, titulo, ""
    except Exception as exc:
        logger.warning("yt-dlp vídeo acelerado falhou (%s): %s", vid, exc)
        out_mp4.unlink(missing_ok=True)
        return None, titulo, str(exc)[:140]
    finally:
        if raw_arq:
            raw_arq.unlink(missing_ok=True)
