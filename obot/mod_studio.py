"""Estúdio IA Open-Source do obot.jotap:
- Podcast de 2 apresentadores (estilo NotebookLM com edge-tts + ffmpeg)
- Fábrica de Reels / Shorts 9:16 com narração + zoom + legendas sincronizadas
- Agente Deep Research (/investigar) com geração de PDF
- Caçador de Cortes do YouTube, Resumo 3 pontos, Post Pronto, Comparador, Radar e Tradutor.
"""

from __future__ import annotations

import asyncio
import logging
import re
import shutil
import subprocess
import urllib.parse
from pathlib import Path
from typing import Any

import requests

from obot.ai_engine import ask_ai
from obot.config import TMP_DIR, now_brt
from obot.mod_vigia import HEADERS, clean_html, coletar_pagina, esc, fetch_text, traduzir_pt

logger = logging.getLogger(__name__)

TOM_INSTRUCOES = {
    "direto": "Seja extremamente direto e objetivo (máximo 3 a 5 linhas curtas, sem enrolação).",
    "sherlock": "Use tom investigativo de detetive (fatos concretos, números, datas e pontos de atenção).",
    "criador": "Escreva com ritmo dinâmico de criador de conteúdo (gancho forte, claro e pronto para vídeo/post).",
    "familia": "Use linguagem bem simples, acolhedora e fácil para qualquer pessoa entender.",
}


def instrucao_tom(ch: dict[str, Any] | None) -> str:
    tom = (ch or {}).get("tom") or "direto"
    return TOM_INSTRUCOES.get(tom, TOM_INSTRUCOES["direto"])


def extrair_texto_docx(caminho: Path) -> str:
    """Extrai texto de arquivo Word (.docx) em Python puro (zipfile + XML), sem bibliotecas externas."""
    import xml.etree.ElementTree as ET
    import zipfile
    try:
        with zipfile.ZipFile(caminho, "r") as zf:
            xml_bytes = zf.read("word/document.xml")
        root = ET.fromstring(xml_bytes)
        partes = [el.text for el in root.iter() if el.tag.endswith("}t") and el.text]
        return re.sub(r"\s+", " ", " ".join(partes)).strip()
    except Exception as exc:
        logger.warning("Erro lendo DOCX: %s", exc)
        return ""


def _ffmpeg() -> str | None:
    return shutil.which("ffmpeg")


def extrair_pagina_completa(url: str) -> tuple[str, str, str]:
    """Extrai (titulo, texto_limpo, url_imagem_capa) de qualquer URL — incluindo transcrição real de vídeos do YouTube."""
    from obot.mod_youtube import _limpar_fala, _titulo_youtube, extrair_video_id

    vid = extrair_video_id(url)
    if vid:
        tit_yt = _titulo_youtube(vid) or f"YouTube {vid}"
        img_yt = f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
        try:
            from youtube_transcript_api import YouTubeTranscriptApi
            api = YouTubeTranscriptApi()
            if hasattr(api, "fetch"):
                trechos = list(api.fetch(vid, languages=["pt", "pt-BR", "en", "es"]))
                falas = [_limpar_fala(getattr(t, "text", "")) for t in trechos]
            else:
                trechos = YouTubeTranscriptApi.get_transcript(vid, languages=["pt", "pt-BR", "en", "es"])
                falas = [_limpar_fala(t.get("text", "")) for t in trechos]
            txt_yt = " ".join(f for f in falas if f)[:9000]
            if txt_yt:
                return tit_yt, txt_yt, img_yt
        except Exception:
            pass

    raw = ""
    try:
        raw = fetch_text(url, timeout=18)
    except Exception:
        pass
    img = ""
    tit = ""
    txt = ""
    if raw:
        m_img = (
            re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)', raw, re.I)
            or re.search(r'<meta[^>]+name=["\']twitter:image["\'][^>]+content=["\']([^"\']+)', raw, re.I)
            or re.search(r'<img[^>]+src=["\'](https?://[^"\']+\.(?:jpg|jpeg|png|webp)[^"\']*)', raw, re.I)
        )
        if m_img:
            img = urllib.parse.urljoin(url, m_img.group(1).strip())
        m_tit = (
            re.search(r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)', raw, re.I)
            or re.search(r"<title[^>]*>(.*?)</title>", raw, re.S | re.I)
        )
        if m_tit:
            tit = clean_html(m_tit.group(1))[:160]
        txt = clean_html(raw)[:9000]
    if len(txt) < 200:
        try:
            md = fetch_text("https://r.jina.ai/" + url, timeout=20)
            txt = md[:9000]
            if not img:
                m_im = re.search(r"!\[[^\]]*\]\((https?://[^)\s]+)\)", md)
                if m_im:
                    img = m_im.group(1)
        except Exception:
            pass
    return tit, txt, img


def resumir_link_3_pontos(url: str, ch: dict[str, Any] | None = None) -> tuple[str, str]:
    """Entra na página, traduz se necessário e entrega resumo limpo de 5 a 6 linhas direto dentro do bot."""
    tit, txt, img = extrair_pagina_completa(url)
    if not txt:
        return f"⚠️ Não consegui abrir <b>{esc(url)}</b> para ler agora.", ""
    tom = instrucao_tom(ch)
    resumo = ask_ai(
        f"Você é o assistente do obot.jotap. {tom}\n"
        "Leia o conteúdo abaixo (traduza para português do Brasil se estiver em outro idioma) e escreva um resumo completo para o usuário ler SEM precisar sair do Telegram:\n"
        "- Mínimo 4 e MÁXIMO 6 linhas curtas e diretas (sem enrolação).\n"
        "- Se for template/software/ferramenta: o que vem incluído, requisitos/plugins e se é gratuito.\n"
        "- Se for notícia/vídeo: o que aconteceu, números/datas importantes e o impacto prático.",
        f"URL: {url}\nTítulo: {tit}\n\nConteúdo:\n{txt[:7500]}",
        fallback=txt[:500],
    )
    msg = (
        f"📖 <b>{esc(tit or url[:60])}</b>\n\n"
        f"{esc(resumo)}\n\n"
        f'🔗 <a href="{esc(url)}">Abrir no site original (opcional)</a>'
    )
    return msg, img


def gerar_post_pronto(titulo: str, texto: str, url: str = "", ch: dict[str, Any] | None = None) -> str:
    tom = instrucao_tom(ch)
    resp = ask_ai(
        f"Transforme o conteúdo abaixo em um POST PRONTO em português do Brasil para WhatsApp/Instagram e um ROTEIRO CURTO de 30s.\n"
        f"{tom}\n"
        "Formato exato:\n"
        "📱 POST PRONTO (WhatsApp/Instagram):\n[Gancho forte + 3 linhas diretas + chamada + 3 hashtags]\n\n"
        "🎬 ROTEIRO 30s (Reels/Shorts):\n[Fala pronta para gravar em 30 segundos]",
        f"Título: {titulo}\nFonte: {url}\n\nConteúdo:\n{texto[:5500]}",
        fallback=f"📱 {titulo}\n{texto[:350]}\n{url}",
    )
    return f"📱 <b>Post Pronto & Roteiro</b>\n\n{esc(resp)}"


def traduzir_explicar(texto: str) -> str:
    pt, lang = traduzir_pt(texto)
    resp = ask_ai(
        "Traduza para português natural (se não estiver em português) e explique em 2 frases bem simples "
        "o que isso significa na prática (destacando qualquer termo técnico).",
        texto[:4000],
        fallback=pt,
    )
    tag = f" ({lang}→pt)" if lang and lang != "pt" else ""
    return f"🌐 <b>Tradução & Explicação{esc(tag)}</b>\n\n{esc(resp)}"


def comparar_links(url1: str, url2: str, ch: dict[str, Any] | None = None) -> str:
    t1, c1, _ = extrair_pagina_completa(url1)
    t2, c2, _ = extrair_pagina_completa(url2)
    tom = instrucao_tom(ch)
    resp = ask_ai(
        f"Compare as duas fontes abaixo em português do Brasil. {tom}\n"
        "Entregue:\n"
        "1) O que é igual nas duas\n"
        "2) Principais diferenças (preço, dados, versões ou contradições)\n"
        "3) Veredito rápido (qual é mais completo ou vantajoso).",
        f"FONTE 1 ({url1}): {t1}\n{c1[:3500]}\n\nFONTE 2 ({url2}): {t2}\n{c2[:3500]}",
        fallback=f"Fonte 1: {t1}\nFonte 2: {t2}",
    )
    return f"⚖️ <b>Comparativo</b>\n\n{esc(resp)}"


def radar_tema(tema: str, ch: dict[str, Any] | None = None) -> str:
    q = urllib.parse.quote_plus(f"{tema} when:1d")
    noticias = []
    try:
        noticias = coletar_pagina(f"https://news.google.com/rss/search?q={q}&hl=pt-BR&gl=BR&ceid=BR:pt-419")[:8]
    except Exception:
        pass
    blocos = [f"- {n['titulo']} ({n.get('data', '')})" for n in noticias]
    if not blocos:
        return f"📈 <b>Radar · {esc(tema)}</b>\nNão encontrei movimentação relevante nas últimas 24h."
    sintese = ask_ai(
        f"Você é um analista de tendências. {instrucao_tom(ch)} "
        "Com base nas manchetes das últimas 24h abaixo, faça um RADAR DO MOMENTO em português:\n"
        "🔥 O que está bombando agora (2 frases)\n"
        "📌 3 principais destaques\n"
        "🧭 Tendência / o que acompanhar nas próximas horas.",
        f"Tema: {tema}\n\nManchetes:\n" + "\n".join(blocos),
        fallback="\n".join(blocos[:5]),
    )
    links = "\n".join(f'• <a href="{esc(n["link"])}">{esc(n["titulo"][:90])}</a>' for n in noticias[:4])
    return f"📈 <b>RADAR 24h · {esc(tema)}</b>\n\n{esc(sintese)}\n\n🔗 <b>Fontes quentes:</b>\n{links}"


def cortes_youtube(url: str) -> str:
    from obot.mod_youtube import _fmt_min, _limpar_fala, _titulo_youtube, extrair_video_id

    vid = extrair_video_id(url)
    if not vid:
        return "✂️ Mande o link de um vídeo do YouTube para eu caçar os melhores cortes."
    titulo = _titulo_youtube(vid) or vid
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
        api = YouTubeTranscriptApi()
        if hasattr(api, "fetch"):
            trechos = list(api.fetch(vid, languages=["pt", "pt-BR", "en", "es"]))
            brutos = [(getattr(t, "start", 0.0), getattr(t, "text", "")) for t in trechos]
        else:
            trechos = YouTubeTranscriptApi.get_transcript(vid, languages=["pt", "pt-BR", "en", "es"])
            brutos = [(t.get("start", 0.0), t.get("text", "")) for t in trechos]
    except Exception:
        return f"✂️ <b>{esc(titulo)}</b>\nEsse vídeo não tem transcrição pública liberada para caçar cortes."

    linhas = []
    cur_t, cur_txt = 0.0, []
    for st, raw in brutos:
        f = _limpar_fala(raw)
        if not f:
            continue
        if not cur_txt:
            cur_t = st
        cur_txt.append(f)
        if st - cur_t >= 35 or len(" ".join(cur_txt)) >= 240:
            linhas.append(f"[{_fmt_min(cur_t)}] {' '.join(cur_txt)}")
            cur_txt = []
    if cur_txt:
        linhas.append(f"[{_fmt_min(cur_t)}] {' '.join(cur_txt)}")

    cortes = ask_ai(
        "Você é um editor especialista em cortes virais de Reels/Shorts/TikTok. "
        "Analise a transcrição com minutagem e indique EXATAMENTE os 3 melhores trechos para corte (30s a 60s cada):\n"
        "Para cada corte entregue:\n"
        "✂️ Corte N · [MM:SS – MM:SS]\n"
        "🎯 Título chamativo para capa\n"
        "💡 Por que prende atenção (1 frase).",
        f"Vídeo: {titulo}\n\nTranscrição:\n" + "\n".join(linhas)[:9500],
        fallback="\n".join(linhas[:5]),
    )
    return f"✂️ <b>Caçador de Cortes · {esc(titulo)}</b>\n\n{esc(cortes)}\n\n🔗 https://youtu.be/{vid}"


# ==================== 1. PODCAST DE 2 APRESENTADORES (NOTEBOOKLM OPEN-SOURCE) ====================
async def _tts_fala(texto: str, voz: str, dest: Path, rate: str = "+6%") -> None:
    import edge_tts
    comm = edge_tts.Communicate(texto, voice=voz, rate=rate)
    await comm.save(str(dest))


def gerar_podcast_2_vozes(conteudo: str, titulo: str = "Resumo do Dia") -> tuple[Path | None, str]:
    """Gera um podcast real em MP3 com 2 apresentadores brasileiros (Antônio + Francisca) mixados no ffmpeg."""
    ff = _ffmpeg()
    if not ff:
        return None, "ffmpeg não disponível."
    roteiro = ask_ai(
        "Escreva um roteiro curto e super natural de PODCAST com DOIS apresentadores brasileiros (ANTONIO e FRANCISCA) "
        "conversando sobre o conteúdo abaixo. Eles devem debater, fazer perguntas rápidas um pro outro e explicar de forma envolvente.\n"
        "REGRAS OBRIGATÓRIAS:\n"
        "- Exatamente 8 a 10 falas curtas (máximo 2 frases por fala).\n"
        "- Cada linha DEVE começar exatamente com 'ANTONIO: ' ou 'FRANCISCA: '.\n"
        "- Sem emojis, sem asteriscos, sem markdown, só fala natural em português do Brasil.",
        f"Tema: {titulo}\n\nConteúdo:\n{conteudo[:6000]}",
        fallback=(
            f"ANTONIO: Olá! Bem-vindos ao podcast do obot jotap. Hoje vamos falar sobre {titulo[:80]}.\n"
            f"FRANCISCA: Isso mesmo, Antônio! O ponto principal que chamou atenção foi o seguinte: {conteudo[:260]}.\n"
            "ANTONIO: Excelente resumo, Francisca. Fica no radar para acompanharmos as próximas atualizações!"
        ),
    )
    falas: list[tuple[str, str]] = []
    for ln in roteiro.splitlines():
        m = re.match(r"^\s*(ANT[OÔ]NIO|FRANCISCA)\s*:\s*(.+)$", ln.strip(), re.I)
        if m:
            voz = "pt-BR-AntonioNeural" if m.group(1).upper().startswith("ANT") else "pt-BR-FranciscaNeural"
            fala = re.sub(r"[*_`#]+", "", m.group(2)).strip()
            if fala:
                falas.append((voz, fala[:420]))
    if len(falas) < 2:
        falas = [
            ("pt-BR-AntonioNeural", f"Bem-vindos ao podcast do obot jotap! Hoje o assunto é {titulo[:90]}."),
            ("pt-BR-FranciscaNeural", re.sub(r"<[^>]+>", " ", conteudo)[:400]),
        ]

    TMP_DIR.mkdir(parents=True, exist_ok=True)
    ts = int(now_brt().timestamp())
    partes: list[Path] = []
    out_mp3 = TMP_DIR / f"podcast_{ts}.mp3"
    lista_txt = TMP_DIR / f"pod_list_{ts}.txt"
    try:
        for i, (voz, fala) in enumerate(falas[:12]):
            p_seg = TMP_DIR / f"pod_{ts}_{i:02d}.mp3"
            asyncio.run(_tts_fala(fala, voz, p_seg))
            if p_seg.exists() and p_seg.stat().st_size > 500:
                partes.append(p_seg)
        if not partes:
            return None, "Falha ao sintetizar vozes."
        lista_txt.write_text("\n".join(f"file '{p.as_posix()}'" for p in partes), encoding="utf-8")
        r = subprocess.run(
            [ff, "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0",
             "-i", str(lista_txt), "-c:a", "libmp3lame", "-b:a", "128k", str(out_mp3)],
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=120,
        )
        if r.returncode == 0 and out_mp3.exists():
            return out_mp3, ""
        return None, "Erro ao mixar o podcast no ffmpeg."
    except Exception as exc:
        logger.warning("Podcast falhou: %s", exc)
        return None, str(exc)[:100]
    finally:
        lista_txt.unlink(missing_ok=True)
        for p in partes:
            p.unlink(missing_ok=True)


# ==================== 2. FÁBRICA DE REELS / SHORTS 9:16 ====================
async def _tts_com_legenda(texto: str, voz: str, mp3_path: Path, srt_path: Path) -> None:
    import edge_tts
    comm = edge_tts.Communicate(texto, voice=voz, rate="+8%")
    submaker = edge_tts.SubMaker()
    with open(mp3_path, "wb") as fh:
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                fh.write(chunk["data"])
            elif chunk["type"] in ("WordBoundary", "SentenceBoundary"):
                submaker.feed(chunk)
    srt_txt = submaker.get_srt() if hasattr(submaker, "get_srt") else (
        submaker.generate_subs() if hasattr(submaker, "generate_subs") else ""
    )
    if srt_txt:
        srt_path.write_text(srt_txt, encoding="utf-8")


def gerar_reel_vertical(titulo: str, conteudo: str, url_fonte: str = "") -> tuple[Path | None, str]:
    """Renderiza um MP4 vertical 9:16 (720x1280) com voz natural, capa com zoom suave e legendas queimadas."""
    ff = _ffmpeg()
    if not ff:
        return None, "ffmpeg não disponível."
    img_url = ""
    if url_fonte and re.match(r"^https?://", url_fonte, re.I):
        _, _, img_url = extrair_pagina_completa(url_fonte)

    roteiro = ask_ai(
        "Escreva uma narração curta e impactante para Reels/Shorts (máximo 65 palavras, ~25 segundos) "
        "em português do Brasil: comece com um gancho forte, explique o essencial e feche com chamada curta. "
        "Sem emojis, sem asteriscos, sem markdown.",
        f"Título: {titulo}\n\nConteúdo:\n{conteudo[:4500]}",
        fallback=f"{titulo[:120]}. {re.sub(r'<[^>]+>', ' ', conteudo)[:240]}",
    )
    roteiro = re.sub(r"[*_`#]+", "", roteiro).strip()

    TMP_DIR.mkdir(parents=True, exist_ok=True)
    ts = int(now_brt().timestamp())
    mp3 = TMP_DIR / f"reel_{ts}.mp3"
    srt = TMP_DIR / f"reel_{ts}.srt"
    img_arq = TMP_DIR / f"reel_{ts}.jpg"
    out_mp4 = TMP_DIR / f"reel_{ts}.mp4"
    try:
        asyncio.run(_tts_com_legenda(roteiro, "pt-BR-AntonioNeural", mp3, srt))
        if not mp3.exists():
            return None, "Falha ao gerar narração."

        tem_img = False
        if img_url:
            try:
                r_im = requests.get(img_url, headers=HEADERS, timeout=12)
                if r_im.status_code == 200 and len(r_im.content) > 4000:
                    img_arq.write_bytes(r_im.content)
                    tem_img = True
            except Exception:
                pass

        # Monta filtro de vídeo 9:16 (720x1280) com zoom suave + legendas se disponíveis
        srt_filter = ""
        if srt.exists() and srt.stat().st_size > 20:
            srt_esc = srt.as_posix().replace(":", "\\:")
            srt_filter = (
                f",subtitles='{srt_esc}':force_style="
                "'FontName=DejaVu Sans,FontSize=15,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,"
                "BorderStyle=3,Outline=2,Alignment=2,MarginV=90'"
            )

        if tem_img:
            vf = (
                "scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,"
                "zoompan=z='min(zoom+0.0008,1.12)':d=1:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=720x1280:fps=24"
                + srt_filter
            )
            cmd = [
                ff, "-hide_banner", "-loglevel", "error", "-y",
                "-loop", "1", "-i", str(img_arq), "-i", str(mp3),
                "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "26",
                "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
                "-shortest", "-movflags", "+faststart", str(out_mp4),
            ]
        else:
            vf = "format=yuv420p" + srt_filter
            cmd = [
                ff, "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "color=c=#111827:s=720x1280:r=24", "-i", str(mp3),
                "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "26",
                "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", str(out_mp4),
            ]

        r = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=180)
        if r.returncode != 0 and srt_filter:
            # Fallback sem filtro subtitles caso libass falhe
            cmd_no_sub = [x.replace(srt_filter, "") for x in cmd]
            r = subprocess.run(cmd_no_sub, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=180)
        if r.returncode == 0 and out_mp4.exists() and out_mp4.stat().st_size > 5000:
            return out_mp4, ""
        return None, r.stderr.decode("utf-8", "ignore")[-140:]
    except Exception as exc:
        logger.warning("Reel falhou: %s", exc)
        return None, str(exc)[:100]
    finally:
        mp3.unlink(missing_ok=True)
        srt.unlink(missing_ok=True)
        img_arq.unlink(missing_ok=True)


# ==================== 3. AGENTE DEEP RESEARCH (/investigar) + PDF ====================
def _gerar_pdf_simples(titulo: str, corpo: str, dest: Path) -> Path | None:
    """Gera um PDF limpo e legível em Python puro (ou fpdf2 se disponível) sem depender de binários externos."""
    try:
        from fpdf import FPDF
        pdf = FPDF()
        pdf.set_auto_page_break(auto=True, margin=15)
        pdf.add_page()
        pdf.set_font("Helvetica", "B", 15)
        safe = lambda s: s.encode("latin-1", "replace").decode("latin-1")  # noqa: E731
        pdf.multi_cell(0, 8, safe(titulo))
        pdf.ln(3)
        pdf.set_font("Helvetica", "", 11)
        for para in corpo.split("\n"):
            pdf.multi_cell(0, 6, safe(para))
        pdf.output(str(dest))
        return dest if dest.exists() else None
    except Exception:
        # Fallback: relatório em Markdown/TXT se fpdf2 não estiver instalado
        txt_dest = dest.with_suffix(".txt")
        txt_dest.write_text(f"{titulo}\n{'=' * 50}\n\n{corpo}", encoding="utf-8")
        return txt_dest


def investigar_profundo(tema: str, ch: dict[str, Any] | None = None) -> tuple[str, Path | None]:
    """Agente multi-etapas: quebra o tema em sub-buscas, lê múltiplas fontes reais, cruza fatos e gera Dossiê PDF."""
    sub_raw = ask_ai(
        "Gere exatamente 3 consultas curtas de pesquisa (uma por linha, sem numeração) para investigar a fundo o tema abaixo no Brasil.",
        tema,
        fallback=f"{tema}\n{tema} novidades\n{tema} analise",
    )
    queries = [tema] + [q.strip("-•123. ") for q in sub_raw.splitlines() if q.strip()][:2]
    fontes: list[dict[str, str]] = []
    vistos: set[str] = set()
    for q in queries:
        try:
            qu = urllib.parse.quote_plus(q)
            for it in coletar_pagina(f"https://news.google.com/rss/search?q={qu}&hl=pt-BR&gl=BR&ceid=BR:pt-419")[:4]:
                if it["link"] not in vistos:
                    vistos.add(it["link"])
                    fontes.append(it)
        except Exception:
            continue

    contexto_fontes = "\n".join(f"- {f['titulo']} ({f.get('data', '')}) | {f['link']}" for f in fontes[:10])
    dossie = ask_ai(
        f"Você é um Agente de Investigação Profunda (Deep Research). {instrucao_tom(ch)}\n"
        "Com base nas múltiplas fontes reais abaixo, escreva um DOSSIÊ INVESTIGATIVO completo em português:\n"
        "1) Panorama Geral (o que está acontecendo)\n"
        "2) Fatos Confirmados (datas, nomes, números)\n"
        "3) Contradições ou Pontos de Atenção\n"
        "4) Conclusão e o que monitorar daqui pra frente.\n"
        "Não invente dados que não estejam nas fontes.",
        f"Tema investigado: {tema}\n\nFontes coletadas ({len(fontes)}):\n{contexto_fontes or 'Nenhuma fonte recente no Google Notícias.'}",
        fallback=contexto_fontes or "Sem fontes recentes encontradas.",
    )
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    pdf_path = _gerar_pdf_simples(
        f"Dossie Investigativo - {tema} ({now_brt().strftime('%d/%m/%Y')})",
        f"{dossie}\n\nFONTES CONSULTADAS:\n{contexto_fontes}",
        TMP_DIR / f"dossie_{int(now_brt().timestamp())}.pdf",
    )
    msg = (
        f"🕵️ <b>DEEP RESEARCH · {esc(tema)}</b>\n"
        f"<i>({len(fontes)} fontes reais cruzadas)</i>\n\n"
        f"{esc(dossie[:3200])}"
    )
    return msg, pdf_path
