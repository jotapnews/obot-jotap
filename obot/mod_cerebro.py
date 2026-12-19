"""Segundo Cérebro (memória semântica), Favoritos (⭐), AI Diff de páginas e Regras Autônomas do obot.jotap."""

from __future__ import annotations

import logging
import re
from typing import Any

from obot.ai_engine import ask_ai
from obot.config import now_brt
from obot.mod_studio import extrair_pagina_completa
from obot.mod_vigia import esc, norm

logger = logging.getLogger(__name__)


# ==================== 1. SEGUNDO CÉREBRO (MEMÓRIA INDEXADA) ====================
def memorizar_item(ch: dict[str, Any], tipo: str, titulo: str, conteudo: str, link: str = "") -> None:
    """Indexa qualquer conteúdo relevante (PDF, áudio, vídeo, link, print) no Segundo Cérebro do chat."""
    mem = ch.setdefault("cerebro", [])
    reg = {
        "data": now_brt().strftime("%d/%m/%Y %H:%M"),
        "tipo": tipo,
        "titulo": (titulo or "")[:140],
        "texto": (conteudo or "")[:600],
        "link": (link or "")[:300],
    }
    # Evita duplicar exatamente o mesmo link/título seguido
    if mem and mem[-1].get("titulo") == reg["titulo"] and mem[-1].get("link") == reg["link"]:
        return
    mem.append(reg)
    ch["cerebro"] = mem[-300:]


def consultar_cerebro(ch: dict[str, Any], pergunta: str) -> str:
    """Busca no Segundo Cérebro do chat usando relevância por tokens + síntese IA."""
    mem = ch.get("cerebro") or []
    if not mem:
        return "🧠 Seu <b>Segundo Cérebro</b> ainda está vazio neste chat. Tudo que você enviar (links, PDFs, áudios, prints e vídeos) passa a ficar guardado aqui!"
    toks = [w for w in norm(pergunta).split() if len(w) >= 3]
    ranqueados: list[tuple[int, dict[str, Any]]] = []
    for it in mem:
        blob = norm(f"{it.get('titulo', '')} {it.get('texto', '')} {it.get('tipo', '')}")
        score = sum(2 if t in norm(it.get("titulo", "")) else 1 for t in toks if t in blob)
        if score > 0:
            ranqueados.append((score, it))
    ranqueados.sort(key=lambda x: x[0], reverse=True)
    top = [x[1] for x in ranqueados[:6]] or mem[-5:]
    ctx = "\n".join(
        f"- [{x['data']}] ({x['tipo']}) {x['titulo']} | {x['texto'][:260]} | {x.get('link', '')}"
        for x in top
    )
    resp = ask_ai(
        "Você é o Segundo Cérebro do usuário. Responda à pergunta usando APENAS os registros guardados abaixo, "
        "citando a data exata e o link quando existir. Seja direto em português.",
        f"Pergunta: {pergunta}\n\nRegistros encontrados:\n{ctx}",
        fallback=ctx,
    )
    return f"🧠 <b>Segundo Cérebro</b>\n\n{esc(resp)}"


# ==================== 2. COFRE DE FAVORITOS (⭐ Salvar / /salvos) ====================
def salvar_favorito(ch: dict[str, Any], titulo: str, link: str = "") -> bool:
    favs = ch.setdefault("favoritos", [])
    if any(f.get("link") == link and f.get("titulo") == titulo[:140] for f in favs):
        return False
    favs.append({
        "data": now_brt().strftime("%d/%m/%Y"),
        "titulo": (titulo or "")[:140],
        "link": (link or "")[:300],
    })
    ch["favoritos"] = favs[-150:]
    memorizar_item(ch, "favorito", titulo, titulo, link)
    return True


def listar_favoritos(ch: dict[str, Any], filtro: str = "") -> str:
    favs = list(reversed(ch.get("favoritos") or []))
    if filtro:
        nf = norm(filtro)
        favs = [f for f in favs if nf in norm(f"{f.get('titulo', '')} {f.get('link', '')}")]
    if not favs:
        return "⭐ Nenhum favorito encontrado" + (f" para <b>{esc(filtro)}</b>." if filtro else ". Toque em <b>⭐ Salvar</b> em qualquer card!")
    linhas = [f"⭐ <b>Cofre de Favoritos ({len(favs)})</b>" + (f" · filtro: <i>{esc(filtro)}</i>" if filtro else "") + "\n"]
    for i, f in enumerate(favs[:12], 1):
        lk = f.get("link") or ""
        tit = esc(f.get("titulo") or lk)
        if lk:
            linhas.append(f'{i}. <a href="{esc(lk)}"><b>{tit}</b></a> <i>({esc(f.get("data", ""))})</i>')
        else:
            linhas.append(f'{i}. <b>{tit}</b> <i>({esc(f.get("data", ""))})</i>')
    return "\n".join(linhas)


# ==================== 3. AI DIFF DE PÁGINAS (MUDANÇA EM QUALQUER SITE) ====================
def adicionar_diff(ch: dict[str, Any], url: str) -> str:
    tit, txt, _ = extrair_pagina_completa(url)
    if not txt:
        return f"⚠️ Não consegui capturar snapshot inicial de <b>{esc(url)}</b>."
    diffs = ch.setdefault("diffs", [])
    if any(d.get("url") == url for d in diffs):
        return f"🧬 Já estou monitorando mudanças (AI Diff) em <b>{esc(url)}</b>."
    diffs.append({
        "url": url,
        "titulo": tit or url[:60],
        "snapshot": txt[:5000],
        "atualizado": now_brt().strftime("%d/%m/%Y %H:%M"),
    })
    ch["diffs"] = diffs[-15:]
    return (
        f"🧬 <b>AI Diff ativado!</b>\n"
        f"Snapshot salvo de <b>{esc(tit or url)}</b>.\n"
        "Sempre que qualquer número, status, tabela ou frase importante mudar nessa página, eu comparo o antes × depois e te aviso!"
    )


def checar_diffs_chat(tg, chat_id: str, ch: dict[str, Any]) -> int:
    enviados = 0
    for d in ch.get("diffs") or []:
        url = d.get("url", "")
        if not url:
            continue
        try:
            tit, novo_txt, _ = extrair_pagina_completa(url)
        except Exception:
            continue
        novo_s = (novo_txt or "")[:5000]
        velho_s = d.get("snapshot") or ""
        if not novo_s or norm(novo_s) == norm(velho_s):
            continue
        # Verifica se houve mudança real (não só relógio/contador)
        resumo_diff = ask_ai(
            "Compare o ANTES e o DEPOIS desta página web. "
            "Se a mudança for apenas horário/visitantes/anúncio irrelevante, responda exatamente: SEM_MUDANCA_REAL. "
            "Se houve mudança real (preço, edital, status, data, vaga, texto novo), explique em até 4 linhas diretas em português o que mudou.",
            f"URL: {url}\n\nANTES ({d.get('atualizado')}):\n{velho_s[:2800]}\n\nDEPOIS (agora):\n{novo_s[:2800]}",
            fallback="SEM_MUDANCA_REAL",
        )
        d["snapshot"] = novo_s
        d["atualizado"] = now_brt().strftime("%d/%m/%Y %H:%M")
        if "SEM_MUDANCA_REAL" in resumo_diff.upper():
            continue
        tg.send_message(
            chat_id,
            f"🧬 <b>MUDANÇA DETECTADA (AI Diff)</b>\n"
            f'🔗 <a href="{esc(url)}"><b>{esc(tit or d.get("titulo") or url)}</b></a>\n\n'
            f"{esc(resumo_diff)}",
        )
        enviados += 1
    return enviados


# ==================== 4. REGRAS AUTÔNOMAS ("SE ACONTECER X → FAÇA Y") ====================
def adicionar_regra(ch: dict[str, Any], texto_regra: str) -> str:
    regras = ch.setdefault("regras", [])
    t = norm(texto_regra)
    acoes = []
    if any(k in t for k in ("resum", "explic")):
        acoes.append("resumir")
    if any(k in t for k in ("post", "instagram", "whatsapp", "roteiro")):
        acoes.append("post")
    if any(k in t for k in ("podcast", "2 vozes")):
        acoes.append("podcast")
    elif any(k in t for k in ("audio", "fala", "voz")):
        acoes.append("audio")
    if any(k in t for k in ("reel", "short", "video")):
        acoes.append("reel")
    if not acoes:
        acoes = ["resumir"]
    # Palavras-gatilho: remove palavras de comando comuns
    stop = {"se", "sair", "quando", "tiver", "sobre", "com", "palavra", "faca", "fazer", "gera", "gerar",
            "manda", "mandar", "resumo", "resumir", "post", "audio", "podcast", "reel", "video", "no", "na", "de", "da", "do", "em", "e", "ja"}
    gatilhos = [w for w in t.split() if len(w) >= 3 and w not in stop][:6]
    if not gatilhos:
        return "⚡ Escreva assim: <code>/regra se sair Premiere grátis gera resumo e post</code>"
    regras.append({"texto": texto_regra[:180], "gatilhos": gatilhos, "acoes": acoes})
    ch["regras"] = regras[-20:]
    return (
        f"⚡ <b>Regra autônoma criada!</b>\n"
        f"🎯 Gatilhos: <code>{', '.join(gatilhos)}</code>\n"
        f"🤖 Ações automáticas: <b>{', '.join(acoes)}</b>"
    )


def avaliar_regras_item(tg, chat_id: str, ch: dict[str, Any], titulo: str, link: str) -> None:
    """Dispara ações automáticas das regras que baterem com a novidade recebida."""
    regras = ch.get("regras") or []
    if not regras:
        return
    blob = norm(f"{titulo} {link}")
    for r in regras:
        gats = r.get("gatilhos") or []
        if gats and any(g in blob for g in gats):
            acoes = r.get("acoes") or []
            if "resumir" in acoes:
                from obot.mod_studio import resumir_link_3_pontos
                msg_r, _ = resumir_link_3_pontos(link, ch)
                tg.send_message(chat_id, f"⚡ <i>(Regra automática)</i>\n{msg_r}")
            if "post" in acoes:
                from obot.mod_studio import extrair_pagina_completa, gerar_post_pronto
                _, txt_p, _ = extrair_pagina_completa(link)
                tg.send_message(chat_id, f"⚡ <i>(Regra automática)</i>\n{gerar_post_pronto(titulo, txt_p or titulo, link, ch)}")
            if "audio" in acoes:
                from obot.audio_engine import gerar_audio_tts
                mp3 = gerar_audio_tts(f"Alerta automático: {titulo}")
                if mp3:
                    try:
                        tg.send_voice(chat_id, mp3, caption="⚡ Áudio automático de regra")
                    finally:
                        mp3.unlink(missing_ok=True)
            if "podcast" in acoes:
                from obot.mod_studio import gerar_podcast_2_vozes
                pod, _ = gerar_podcast_2_vozes(titulo, titulo)
                if pod:
                    try:
                        tg.send_audio(chat_id, pod, title=f"Podcast · {titulo[:60]}", caption="⚡ Podcast automático")
                    finally:
                        pod.unlink(missing_ok=True)
            if "reel" in acoes:
                from obot.mod_studio import gerar_reel_vertical
                mp4, _ = gerar_reel_vertical(titulo, titulo, link)
                if mp4:
                    try:
                        tg.send_video(chat_id, mp4, caption="⚡ Reel 9:16 automático")
                    finally:
                        mp4.unlink(missing_ok=True)
            break
