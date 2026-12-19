"""Módulo Alpha / Frontier do obot.jotap (100% gratuito e open-source):
- 🔥 Alpha Radar Gringo (Hacker News + GitHub Trending + Product Hunt + Reddit)
- ⚖️ Conselho de 3 Especialistas (padrão LLM Council: Cético + Criador + Técnico + Veredito)
- 🔎 Detector de Ponto Cego (estilo Ground News: cruza 4-6 fontes sobre o mesmo fato)
- 🎯 Filtro de Sinal (nota silenciosa 0-10 antes de notificar)
"""

from __future__ import annotations

import logging
import re
import urllib.parse
from typing import Any

import requests

from obot.ai_engine import ask_ai
from obot.mod_studio import extrair_pagina_completa
from obot.mod_vigia import HEADERS, _parse_feed, clean_html, coletar_pagina, esc, fetch_text, norm

logger = logging.getLogger(__name__)


# ==================== 1. ALPHA RADAR GRINGO ====================
def _coletar_hn(limit: int = 5) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    try:
        ids = requests.get("https://hacker-news.firebaseio.com/v0/topstories.json", timeout=10).json()[:15]
        for i in ids[:limit]:
            it = requests.get(f"https://hacker-news.firebaseio.com/v0/item/{i}.json", timeout=8).json()
            if it and it.get("title"):
                out.append({
                    "fonte": "Hacker News",
                    "titulo": str(it["title"])[:140],
                    "link": str(it.get("url") or f"https://news.ycombinator.com/item?id={i}"),
                    "score": f"{it.get('score', 0)} pts",
                })
    except Exception as exc:
        logger.info("HN falhou: %s", exc)
    return out


def _coletar_github_trending(limit: int = 5) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    try:
        raw = fetch_text("https://github.com/trending?since=daily", timeout=15)
        for bloco in re.findall(r"<article\b[^>]*class=[\"'][^\"']*Box-row[^\"']*[\"'][^>]*>(.*?)</article>", raw, re.S | re.I)[:limit]:
            m_repo = re.search(r'<h2[^>]*>.*?href="(/[^"]+)"', bloco, re.S | re.I)
            m_desc = re.search(r"<p[^>]*>(.*?)</p>", bloco, re.S | re.I)
            if m_repo:
                repo = m_repo.group(1).strip("/")
                desc = clean_html(m_desc.group(1))[:120] if m_desc else ""
                out.append({
                    "fonte": "GitHub Trending",
                    "titulo": f"{repo}: {desc}" if desc else repo,
                    "link": f"https://github.com/{repo}",
                    "score": "🔥 em alta hoje",
                })
    except Exception as exc:
        logger.info("GitHub Trending falhou: %s", exc)
    return out


def _coletar_product_hunt(limit: int = 4) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    try:
        itens = _parse_feed(fetch_text("https://www.producthunt.com/feed", timeout=12))
        for it in itens[:limit]:
            out.append({"fonte": "Product Hunt", "titulo": it["titulo"][:140], "link": it["link"], "score": "🚀 lançamento"})
    except Exception as exc:
        logger.info("Product Hunt falhou: %s", exc)
    return out


def _coletar_reddit_gringo(limit: int = 4) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for sub in ("LocalLLaMA", "artificial"):
        try:
            r = requests.get(
                f"https://www.reddit.com/r/{sub}/hot.rss?limit=4",
                headers={"User-Agent": "obot-jotap/1.0 (rss reader)"},
                timeout=10,
            )
            if r.status_code == 200:
                for it in _parse_feed(r.text)[:2]:
                    out.append({"fonte": f"Reddit r/{sub}", "titulo": it["titulo"][:140], "link": it["link"], "score": "📈 viral"})
                    if len(out) >= limit:
                        return out
        except Exception:
            continue
    return out


def gerar_alpha_radar(filtro: str = "") -> str:
    """Coleta tendências gringas de primeira mão (HN, GitHub Trending, Product Hunt, Reddit) e traduz/curadoria em PT-BR."""
    itens = _coletar_hn(5) + _coletar_github_trending(5) + _coletar_product_hunt(4) + _coletar_reddit_gringo(4)
    if not itens:
        return "🔥 <b>Alpha Radar Gringo</b>\nNão consegui consultar as fontes gringas agora. Tente novamente em instantes."
    if filtro:
        nf = norm(filtro)
        filtrados = [x for x in itens if nf in norm(x["titulo"])]
        if filtrados:
            itens = filtrados

    lista_bruta = "\n".join(f"- [{x['fonte']} | {x['score']}] {x['titulo']} ({x['link']})" for x in itens[:16])
    curadoria = ask_ai(
        "Você é um caçador de tendências globais (Alpha Radar). "
        "Analise os itens gringos que estão explodindo HOJE no Hacker News, GitHub Trending, Product Hunt e Reddit, "
        "selecione os 5 MAIS INTERESSANTES (ferramentas grátis, IA, vídeo/edição, open-source, tech) e apresente em português do Brasil:\n"
        "Para cada um dos 5:\n"
        "🔥 Nome/Projeto (Fonte) — 1 frase explicando o que faz e por que está bombando lá fora antes de chegar no Brasil.\n"
        "Seja super direto, sem enrolação.",
        f"Filtro do usuário: {filtro or 'geral (tech/IA/vídeo/open-source)'}\n\nItens coletados:\n{lista_bruta}",
        fallback="\n".join(f"• [{x['fonte']}] {x['titulo']}" for x in itens[:5]),
    )
    links = "\n".join(f'• <a href="{esc(x["link"])}">{esc(x["titulo"][:75])}</a> <i>({esc(x["fonte"])})</i>' for x in itens[:6])
    cab = f"🔥 <b>ALPHA RADAR GRINGO</b>" + (f" · <i>{esc(filtro)}</i>" if filtro else "")
    return f"{cab}\n<i>(Antes de virar notícia no Brasil)</i>\n\n{esc(curadoria)}\n\n🔗 <b>Links diretos:</b>\n{links}"


# ==================== 2. CONSELHO DE 3 ESPECIALISTAS (LLM COUNCIL) ====================
def conselho_3_especialistas(assunto_ou_url: str) -> str:
    """Padrão LLM Council: 3 mentes opostas debatem em 2 linhas cada + Veredito Final objetivo."""
    alvo = (assunto_ou_url or "").strip()
    if not alvo:
        return "⚖️ Mande uma ideia, decisão, produto ou link: <code>/conselho vale a pena assinar X?</code>"
    ctx = alvo
    tit = alvo[:90]
    if re.match(r"^https?://\S+$", alvo, re.I):
        t, txt, _ = extrair_pagina_completa(alvo)
        tit = t or alvo[:80]
        ctx = f"URL: {alvo}\nTítulo: {tit}\nConteúdo:\n{txt[:5500]}"

    resp = ask_ai(
        "Você coordena um CONSELHO DE 3 ESPECIALISTAS com mentes opostas (padrão LLM Council). "
        "Analise o assunto/link abaixo em português do Brasil seguindo EXATAMENTE este formato enxuto:\n\n"
        "🔴 O Cético (Crítico): [máximo 2 linhas apontando risco, pegadinha ou o que ninguém conta]\n\n"
        "🟢 O Criador (Estrategista): [máximo 2 linhas mostrando a oportunidade prática, ganho ou ideia de conteúdo]\n\n"
        "🔵 O Técnico (Prático): [máximo 2 linhas dizendo se funciona de verdade na prática ou qual alternativa é melhor]\n\n"
        "🏆 Veredito Final: [1 frase direta e decisiva].",
        ctx,
        fallback="Não consegui reunir o Conselho agora. Tente novamente em instantes.",
    )
    return f"⚖️ <b>CONSELHO DE 3 ESPECIALISTAS</b>\n<i>{esc(tit)}</i>\n\n{esc(resp)}"


# ==================== 3. DETECTOR DE PONTO CEGO (GROUND NEWS) ====================
def detector_ponto_cego(titulo_ou_url: str) -> str:
    """Cruza 4 a 6 fontes diferentes sobre o mesmo fato e aponta o que todas confirmam vs o que uma escondeu."""
    alvo = (titulo_ou_url or "").strip()
    if not alvo:
        return "🔎 Use: <code>/pontocego manchete ou link da notícia</code>"
    termo = alvo
    if re.match(r"^https?://\S+$", alvo, re.I):
        t, _, _ = extrair_pagina_completa(alvo)
        termo = t or alvo
    # Pega palavras-chave principais para cruzar outras fontes no Google Notícias
    palavras = [w for w in re.findall(r"[A-Za-zÀ-ÿ0-9]+", termo) if len(w) >= 4][:6]
    consulta = " ".join(palavras) or termo[:80]
    fontes: list[dict[str, str]] = []
    try:
        q = urllib.parse.quote_plus(consulta)
        fontes = coletar_pagina(f"https://news.google.com/rss/search?q={q}&hl=pt-BR&gl=BR&ceid=BR:pt-419")[:6]
    except Exception:
        pass
    if len(fontes) < 2:
        return f"🔎 <b>Detector de Ponto Cego</b>\nEncontrei poucas fontes paralelas para <i>{esc(consulta)}</i> agora para cruzar divergências."
    lista = "\n".join(f"- {f['titulo']} ({f.get('data', '')}) | {f['link']}" for f in fontes)
    analise = ask_ai(
        "Você é um Detector de Ponto Cego jornalístico (estilo Ground News). "
        "Cruze as manchetes de fontes diferentes sobre o mesmo fato abaixo e entregue em português (máximo 6 linhas no total):\n"
        "✅ O que TODAS confirmam: [2 linhas objetivas]\n"
        "🔎 Ponto cego / diferença de enfoque: [2-3 linhas mostrando o que uma fonte destacou e outra omitiu ou enquadrou diferente].",
        f"Assunto: {termo}\n\nFontes encontradas:\n{lista}",
        fallback=lista,
    )
    links = "\n".join(f'• <a href="{esc(f["link"])}">{esc(f["titulo"][:80])}</a>' for f in fontes[:4])
    return f"🔎 <b>DETECTOR DE PONTO CEGO ({len(fontes)} fontes)</b>\n\n{esc(analise)}\n\n📰 <b>Fontes cruzadas:</b>\n{links}"


# ==================== 4. FILTRO DE SINAL (NOTA 0-10) ====================
def avaliar_nota_sinal(titulo: str, gostou: list[str] | None = None, ignorar: list[str] | None = None) -> int:
    """Avalia silenciosamente de 0 a 10 a relevância de uma novidade antes de notificar o usuário."""
    t_norm = norm(titulo)
    if ignorar and any(w and w in t_norm for w in ignorar):
        return 1
    if gostou and any(w and w in t_norm for w in gostou):
        return 9
    g_txt = ", ".join((gostou or [])[:10]) or "nenhum ainda"
    i_txt = ", ".join((ignorar or [])[:10]) or "nenhum ainda"
    resp = ask_ai(
        "Dê UMA nota inteira de 0 a 10 para a relevância/utilidade real desta novidade (0=lixo/genérico/clickbait, 10=muito útil/importante). "
        "Responda APENAS o número inteiro de 0 a 10, sem texto extra.",
        f"Título: {titulo}\nAssuntos que o usuário gosta: {g_txt}\nAssuntos que o usuário ignora: {i_txt}",
        fallback="7",
    )
    m = re.search(r"\b(10|[0-9])\b", resp or "")
    return int(m.group(1)) if m else 7
