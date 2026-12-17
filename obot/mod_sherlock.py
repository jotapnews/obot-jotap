"""Sherlock Universal: pente fino em qualquer URL/PDF, 1 ficha compacta com contexto, Termômetro PNCP e Dossiê."""

from __future__ import annotations

import hashlib
import io
import logging
import re
from datetime import date
from pathlib import Path
from typing import Any

import requests

from obot.ai_engine import ask_ai
from obot.config import now_brt
from obot.mod_vigia import clean_html, esc, fetch_text, norm

logger = logging.getLogger(__name__)


def ha_dias(data_str: str) -> str:
    m = re.search(r"(\d{2})/(\d{2})/(20\d{2})", data_str or "")
    if not m:
        return data_str or ""
    try:
        d = date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        diff = (now_brt().date() - d).days
        suf = "hoje" if diff <= 0 else ("ontem — há 1 dia" if diff == 1 else f"há {diff} dias")
        return f"{m.group(0)} ({suf})"
    except Exception:
        return m.group(0)


def extrair_texto_pdf(pdf_path: Path) -> str:
    from pypdf import PdfReader

    reader = PdfReader(str(pdf_path))
    txt = " ".join((pg.extract_text() or "") for pg in reader.pages[:15])
    txt = re.sub(r"[=\-_~*#•·]{3,}", " ", txt)
    return re.sub(r"\s+", " ", txt).strip()


def termometro_preco_pncp(termo_item: str, preco_unit: float) -> str:
    """Consulta a API pública gratuita do PNCP para comparar um preço unitário com compras públicas."""
    q = " ".join(norm(termo_item).split()[:4])
    if not q or preco_unit <= 0:
        return ""
    try:
        r = requests.get(
            "https://pncp.gov.br/api/search/",
            params={"q": q, "tipos_documento": "edital", "pagina": 1, "tam_pagina": 5},
            timeout=12,
        )
        if r.status_code == 200:
            total = (r.json() or {}).get("total", 0)
            if total:
                return f"💸 Termômetro PNCP: {total} licitação(ões) pública(s) encontradas para '{q}' para referência."
    except Exception:
        pass
    return ""


def registrar_no_dossie(state: dict[str, Any], entidade: str, resumo_curto: str, link: str = "") -> None:
    chave = norm(entidade)[:50]
    if len(chave) < 4:
        return
    dossie = state.setdefault("dossie", {})
    lista = dossie.setdefault(chave, [])
    reg = {"data": now_brt().strftime("%d/%m/%Y"), "resumo": resumo_curto[:200], "link": link}
    if not any(x.get("resumo") == reg["resumo"] for x in lista[-10:]):
        lista.append(reg)
        dossie[chave] = lista[-30:]


def consultar_dossie(state: dict[str, Any], termo: str) -> str:
    chave = norm(termo)
    dossie = state.get("dossie") or {}
    achados = []
    for k, regs in dossie.items():
        if chave in k or k in chave:
            achados.extend(regs)
    if not achados:
        return f"🗂️ <b>Dossiê · {esc(termo)}</b>\nNenhum registro salvo ainda na memória. Conforme o Sherlock investiga, tudo fica salvo aqui."
    linhas = [f"🗂️ <b>Dossiê · {esc(termo)} ({len(achados)} registro(s)):</b>"]
    for r in achados[-10:]:
        linhas.append(f"• <b>{esc(r['data'])}</b>: {esc(r['resumo'])}" + (f" ({esc(r['link'])})" if r.get("link") else ""))
    return "\n".join(linhas)


def pente_fino_texto(texto: str, origem: str, state: dict[str, Any], link: str = "") -> str:
    """Faz o pente fino do Sherlock em qualquer texto (site, PDF ou documento) e retorna 1 ficha compacta."""
    limpo = re.sub(r"[=\-_~*#•·]{3,}", " ", texto or "")
    limpo = re.sub(r"\s+", " ", limpo).strip()
    if len(limpo) < 40:
        return "🕵️ <b>Sherlock:</b> Não encontrei texto legível suficiente nesse documento/página."

    valores = list(dict.fromkeys(re.findall(r"R\$\s*[\d\.]+,\d{2}", limpo)))[:8]
    datas = list(dict.fromkeys(re.findall(r"\b\d{2}/\d{2}/20\d{2}\b", limpo)))[:3]
    pregao = re.search(r"(Preg[ãa]o\s+(?:Eletr[ôo]nico|Presencial)?\s*n[º°o]?\s*[\d/\.]+)", limpo, re.I)
    contrato = re.search(r"(Contrato\s*n[º°o]?\s*[\d/\.]+)", limpo, re.I)

    # Tenta resumo explicativo via IA (se disponível); senão monta resumo determinístico limpo
    resumo_fallback = limpo[:360] + ("…" if len(limpo) > 360 else "")
    contexto = ask_ai(
        "Você é o Sherlock: explique em 2 frases simples e diretas em português O QUE aconteceu neste documento/página, "
        "quais são os valores principais e se há algum ponto que merece atenção. Sem inventar nada fora do texto.",
        limpo[:5500],
        fallback=resumo_fallback,
    )

    linhas = [f"🕵️ <b>SHERLOCK · Pente Fino ({esc(origem)})</b>"]
    if datas:
        linhas.append(f"📅 <b>Data encontrada:</b> {esc(ha_dias(datas[0]))}")
    cab_doc = " · ".join(x for x in (pregao.group(1) if pregao else "", contrato.group(1) if contrato else "") if x)
    if cab_doc:
        linhas.append(f"📋 <b>{esc(cab_doc)}</b>")
    linhas.append(f"📌 <b>O que aconteceu:</b> {esc(contexto[:700])}")
    if valores:
        linhas.append("💰 <b>Valores citados:</b> " + ", ".join(f"<b>{esc(v)}</b>" for v in valores[:6]))
    if link:
        linhas.append(f'🔗 <a href="{esc(link)}">Abrir fonte original</a>')
    linhas.append("<i>Dados extraídos diretamente da fonte — não é acusação.</i>")

    registrar_no_dossie(state, origem, contexto[:160], link=link)
    return "\n".join(linhas)


def _limpar_ruido_web(raw_html: str) -> str:
    """Remove header, nav, footer, scripts e banners de cookies antes de analisar o conteúdo real."""
    s = re.sub(r"<(script|style|noscript|nav|header|footer|aside)\b.*?</\1>", " ", raw_html or "", flags=re.S | re.I)
    txt = clean_html(s)
    txt = re.sub(r"(?:Ir para o conte[úu]do|Pol[íi]tica de Cookies[^.]{0,300}\.|ACEITAR PERSONALIZAR[^.]{0,200}\.|Sobre Imprensa Direitos autorais[^©]{0,250}©\s*\d{4}[^.]*)", " ", txt, flags=re.I)
    return re.sub(r"\s+", " ", txt).strip()


def pente_fino_url(url: str, state: dict[str, Any]) -> str:
    try:
        # YouTube (vídeo ou canal) vai direto para o analisador do YouTube
        if re.search(r"(?:youtube\.com|youtu\.be)/", url, re.I):
            from obot.mod_youtube import resumir_youtube
            return resumir_youtube(url)

        if re.search(r"\.pdf($|\?)", url, re.I):
            r = requests.get(url, timeout=25)
            r.raise_for_status()
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(r.content))
            txt = " ".join((pg.extract_text() or "") for pg in reader.pages[:15])
            return pente_fino_texto(txt, url.split("/")[2], state, link=url)

        raw_html = fetch_text(url, timeout=20)
        import urllib.parse
        sp = urllib.parse.urlsplit(url)
        # Se for página inicial / portal (lista várias matérias), faz pente fino nos itens publicados!
        if len(sp.path.strip("/")) <= 16:
            from obot.mod_vigia import coletar_pagina
            itens = coletar_pagina(url)
            if itens:
                lista_txt = "\n".join(f"- {it['titulo']} ({it.get('data') or 'sem data'})" for it in itens[:15])
                analise = ask_ai(
                    "Você é o detetive Sherlock investigando um portal/site. Analise as publicações listadas e destaque:\n"
                    "1. 📌 Visão geral do que está em destaque agora (2 frases)\n"
                    "2. 🔎 Os 3 a 4 itens mais interessantes, importantes ou fora do comum (com valores ou alertas se houver).\n"
                    "Seja direto, informativo e nunca fale de cookies ou menus.",
                    f"Site: {sp.netloc}\n\nPublicações encontradas:\n{lista_txt}",
                    fallback="\n".join(f"• {it['titulo']}" for it in itens[:6]),
                )
                registrar_no_dossie(state, sp.netloc, analise[:160], link=url)
                return (
                    f"🕵️ <b>SHERLOCK · Pente Fino ({esc(sp.netloc.replace('www.', ''))})</b>\n"
                    f"📊 <b>{len(itens)} publicação(ões) analisada(s)</b>\n\n"
                    f"{esc(analise)}\n\n"
                    f'🔗 <a href="{esc(url)}">Abrir site</a>'
                )

        txt = _limpar_ruido_web(raw_html)
        return pente_fino_texto(txt, sp.netloc.replace("www.", ""), state, link=url)
    except Exception as exc:
        return f"🕵️ Não consegui abrir esse endereço agora ({esc(str(exc)[:100])})."
