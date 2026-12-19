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


def _coletar_github_trending(limit: int = 8, since: str = "daily") -> list[dict[str, str]]:
    """Coleta repositórios em alta no GitHub Trending (daily = hoje, weekly = semana)."""
    out: list[dict[str, str]] = []
    rot_fonte = "Bombou hoje" if since == "daily" else "Bombou na semana"
    rot_tempo = "hoje" if since == "daily" else "na semana"
    try:
        raw = fetch_text(f"https://github.com/trending?since={since}", timeout=15)
        for bloco in re.findall(r"<article\b[^>]*class=[\"'][^\"']*Box-row[^\"']*[\"'][^>]*>(.*?)</article>", raw, re.S | re.I)[:limit]:
            m_repo = re.search(r'<h2[^>]*>.*?href="(/[^"]+)"', bloco, re.S | re.I)
            m_desc = re.search(r"<p[^>]*>(.*?)</p>", bloco, re.S | re.I)
            m_per = re.search(r"([\d,\.]+)\s+stars?\s+(?:today|this week)", bloco, re.I)
            m_tot = re.search(r'href="/[^"]+/stargazers"[^>]*>.*?([\d,\.]+)\s*</a>', bloco, re.S | re.I)
            if m_repo:
                repo = m_repo.group(1).strip("/")
                desc = clean_html(m_desc.group(1))[:160] if m_desc else ""
                ganho = int(re.sub(r"[^\d]", "", m_per.group(1))) if m_per else 0
                tot = int(re.sub(r"[^\d]", "", m_tot.group(1))) if m_tot else 0
                score = f"⭐ {tot:,} (+{ganho:,} {rot_tempo})" if ganho else (f"⭐ {tot:,}" if tot else f"🔥 {rot_fonte}")
                out.append({
                    "fonte": rot_fonte,
                    "repo": repo,
                    "titulo": f"{repo}: {desc}" if desc else repo,
                    "link": f"https://github.com/{repo}",
                    "score": score,
                    "stars": str(tot),
                    "stars_today": str(ganho),
                })
    except Exception as exc:
        logger.info("GitHub Trending (%s) falhou: %s", since, exc)
    return out


def _coletar_github_criado_hoje(limit: int = 12) -> list[dict[str, str]]:
    """Pega o NOVO DE VERDADE: repositórios criados HOJE (ou nas últimas 24h) já com >10 estrelas."""
    from datetime import timedelta
    from obot.config import now_brt
    out: list[dict[str, str]] = []
    for dias_atras in (0, 1):
        try:
            data_ref = (now_brt() - timedelta(days=dias_atras)).strftime("%Y-%m-%d")
            url = f"https://api.github.com/search/repositories?q=created:>={data_ref}+stars:>10&sort=stars&order=desc&per_page={limit}"
            r = requests.get(url, headers={"User-Agent": "obot-jotap/1.0", "Accept": "application/vnd.github+json"}, timeout=12)
            if r.status_code == 200:
                items = r.json().get("items") or []
                for it in items[:limit]:
                    repo = it.get("full_name", "")
                    desc = (it.get("description") or "")[:160]
                    stars = int(it.get("stargazers_count") or 0)
                    lang = it.get("language") or ""
                    out.append({
                        "fonte": "Criado hoje 🆕" if dias_atras == 0 else "Criado ontem 🆕",
                        "repo": repo,
                        "titulo": f"{repo}: {desc}" if desc else repo,
                        "link": it.get("html_url") or f"https://github.com/{repo}",
                        "score": f"🆕 {stars:,} estrelas (criado {data_ref}" + (f" · {lang}" if lang else "") + ")",
                        "stars": str(stars),
                        "stars_today": str(stars),
                    })
                if len(out) >= 4:
                    break
        except Exception as exc:
            logger.info("GitHub criado hoje falhou: %s", exc)
    return out


def _coletar_github_novos_explodindo(limit: int = 8) -> list[dict[str, str]]:
    """Usa a API pública gratuita do GitHub para achar projetos RECÉM-CRIADOS (últimos 14 dias) explodindo em estrelas."""
    from datetime import timedelta
    from obot.config import now_brt
    out: list[dict[str, str]] = []
    try:
        desde = (now_brt() - timedelta(days=14)).strftime("%Y-%m-%d")
        url = f"https://api.github.com/search/repositories?q=created:>{desde}+stars:>80&sort=stars&order=desc&per_page={limit}"
        r = requests.get(url, headers={"User-Agent": "obot-jotap/1.0", "Accept": "application/vnd.github+json"}, timeout=12)
        if r.status_code == 200:
            for it in (r.json().get("items") or [])[:limit]:
                repo = it.get("full_name", "")
                desc = (it.get("description") or "")[:160]
                stars = int(it.get("stargazers_count") or 0)
                criado = (it.get("created_at") or "")[:10]
                lang = it.get("language") or ""
                out.append({
                    "fonte": "GitHub Novos 🔥",
                    "repo": repo,
                    "titulo": f"{repo}: {desc}" if desc else repo,
                    "link": it.get("html_url") or f"https://github.com/{repo}",
                    "score": f"🚀 {stars:,} estrelas (criado {criado}" + (f" · {lang}" if lang else "") + ")",
                    "stars": str(stars),
                    "stars_today": "0",
                })
    except Exception as exc:
        logger.info("GitHub novos falhou: %s", exc)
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


def _compativel_windows(titulo: str) -> bool:
    """Descarta listas awesome-*, firmware embarcado e projetos exclusivos de Mac/iOS/Linux desktop."""
    t = norm(titulo)
    bloquear = (
        "macos only", "for macos", "mac app", "swiftui", "xcode", "ios app", "iphone only",
        "android only", "hyprland", "waybar", "wayland only", "gnome extension", "kde plasma",
        "nixos", "arch linux only", "linux kernel", "esp32", "firmware", "arduino", "raspberry pi only",
        "apple development", "curated list", "awesome ", "best practice", "openpilot",
        "/.github", "-download/", "crack", "keygen", "roblox-executor", "activator",
    )
    return not any(b in t or b in (titulo or "").lower() for b in bloquear)


def _coletar_github_apps_windows(limit: int = 12) -> list[dict[str, str]]:
    """Busca projetos recentes de apps reais para Windows/Desktop/Local AI no GitHub (garante sempre itens novos)."""
    from datetime import timedelta
    from obot.config import now_brt
    out: list[dict[str, str]] = []
    try:
        desde = (now_brt() - timedelta(days=45)).strftime("%Y-%m-%d")
        url = (
            f"https://api.github.com/search/repositories?"
            f"q=(windows+OR+desktop+OR+electron+OR+local+OR+ffmpeg+OR+ollama)+created:>{desde}+stars:>50&sort=stars&order=desc&per_page={limit}"
        )
        r = requests.get(url, headers={"User-Agent": "obot-jotap/1.0", "Accept": "application/vnd.github+json"}, timeout=12)
        if r.status_code == 200:
            for it in (r.json().get("items") or [])[:limit]:
                repo = it.get("full_name", "")
                desc = (it.get("description") or "")[:160]
                stars = int(it.get("stargazers_count") or 0)
                criado = (it.get("created_at") or "")[:10]
                lang = it.get("language") or ""
                out.append({
                    "fonte": "GitHub Windows/PC 🔥",
                    "repo": repo,
                    "titulo": f"{repo}: {desc}" if desc else repo,
                    "link": it.get("html_url") or f"https://github.com/{repo}",
                    "score": f"⭐ {stars:,} (criado {criado}" + (f" · {lang}" if lang else "") + ")",
                    "stars": str(stars),
                    "stars_today": "0",
                })
    except Exception as exc:
        logger.info("GitHub apps windows falhou: %s", exc)
    return out


def _md_para_html_simples(txt: str) -> str:
    """Converte Markdown/tabelas/<br> da IA em HTML limpo 100% aceito pelo Telegram (sem **, <br>, | ou ###)."""
    raw = re.sub(r"<br\s*/?>", "\n", txt or "", flags=re.I)
    # Remove linhas separadoras de tabela Markdown (|---|---|)
    linhas_limpas: list[str] = []
    for ln in raw.splitlines():
        st = ln.strip()
        if re.fullmatch(r"[\|\-\s:]+", st) and "-" in st:
            continue
        if st.startswith("|") and st.endswith("|"):
            cols = [c.strip() for c in st.strip("|").split("|") if c.strip()]
            ln = " · ".join(cols)
        linhas_limpas.append(ln)
    s = esc("\n".join(linhas_limpas))
    # Remove blocos ```lang ... ```
    s = re.sub(r"```[a-zA-Z0-9_-]*\n?(.*?)```", lambda m: f"<code>{m.group(1).strip()}</code>", s, flags=re.S)
    # Títulos ### -> negrito
    s = re.sub(r"(?m)^#{1,6}\s+(.+)$", r"<b>\1</b>", s)
    # **negrito** e *itálico*
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"(?<!\*)\*([^*\n]{2,100})\*(?!\*)", r"<i>\1</i>", s)
    s = re.sub(r"`([^`\n]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def gerar_alpha_radar(filtro: str = "", state: dict[str, Any] | None = None) -> str:
    """Coleta projetos INÉDITOS compatíveis com Windows em explosão no GitHub, HN, Product Hunt e Reddit."""
    gh_trend = _coletar_github_trending(12, since="daily")
    gh_sem = _coletar_github_trending(10, since="weekly")
    gh_nasc = _coletar_github_criado_hoje(10)
    gh_novos = _coletar_github_novos_explodindo(15)
    gh_win = _coletar_github_apps_windows(12)
    outros = _coletar_hn(6) + _coletar_product_hunt(5) + _coletar_reddit_gringo(5)

    hist = state.setdefault("alpha_hist", {}) if state is not None else {}
    ja_enviados = set(state.get("alpha_enviados") or []) if state is not None else set()
    itens: list[dict[str, str]] = []
    vistos: set[str] = set()
    for x in gh_trend + gh_nasc + gh_sem + gh_win + gh_novos + outros:
        lk = x.get("link", "")
        repo = x.get("repo", "")
        if not lk or lk in vistos:
            continue
        vistos.add(lk)
        if not _compativel_windows(x.get("titulo", "")):
            continue
        stars_now = int(x.get("stars") or 0)
        if repo and stars_now > 0:
            ant = int(hist.get(repo) or 0)
            if ant > 0 and stars_now > ant:
                salto = stars_now - ant
                x["score"] = f"{x['score']} · 📈 salto +{salto} ({ant}→{stars_now})"
            hist[repo] = stars_now
        # Nunca repete projeto/link que já foi mostrado antes!
        if lk in ja_enviados or (repo and repo in ja_enviados):
            continue
        itens.append(x)
    if state is not None and len(hist) > 300:
        for k in list(hist)[:-300]:
            hist.pop(k, None)

    if not itens:
        return "🔥 <b>Alpha Radar Gringo (Windows)</b>\nVocê já viu todas as novidades inéditas de hoje! Assim que surgirem projetos novos explodindo, eu trago aqui."
    if filtro:
        nf = norm(filtro)
        filtrados = [x for x in itens if nf in norm(x["titulo"])]
        if filtrados:
            itens = filtrados

    selecionados = itens[:14]
    lista_bruta = "\n".join(f"- [{x['fonte']} | {x['score']}] {x['titulo']} ({x['link']})" for x in selecionados)
    curadoria = ask_ai(
        "Você é o curador do ALPHA RADAR GRINGO. SEMPRE selecione 5 projetos da lista abaixo — NUNCA recuse nem diga 'nenhum atende aos critérios'.\n"
        "NUNCA use tabelas (|), NUNCA use <br>, NUNCA use ###.\n"
        "Para CADA um dos 5 projetos escolhidos, siga EXATAMENTE este padrão fixo e limpo em português do Brasil:\n\n"
        "🔥 dono/repo · 🏷️ [ETIQUETA] (Fonte · ⭐ estrelas e crescimento exato da lista)\n"
        "(Escolha 1 etiqueta em MAIÚSCULAS que melhor descreva o tema: EDIÇÃO, VÍDEO, MOTION, FOTOGRAFIA, ÁUDIO, IA LOCAL, PRODUTIVIDADE, SEGURANÇA, AUTOMAÇÃO, NOTÍCIAS, DESIGN, DEV ou JOGOS)\n"
        "🪟 Windows: [✅ Sim | ⚠️ Via WSL/Docker | ❌ Não] · 🖥️ Interface: [App com janela | Web no navegador | ⬛ Tela preta (terminal/CMD)] · 💰 Sem tokens: [✅ Sim | 🔑 Chave grátis | 💳 Pago]\n"
        "📦 [Vá direto na explicação em 2 frases simples e práticas — SEM escrever 'O que faz de verdade:'; se for tela preta/terminal, avise claramente].\n\n"
        "Dê preferência aos projetos mais úteis para Windows e sem gastar tokens, mas SEMPRE entregue 5 fichas no padrão acima.",
        f"Filtro do usuário: {filtro or 'programas úteis para Windows sem gastar tokens + projetos inéditos explodindo no GitHub'}\n\nItens inéditos coletados:\n{lista_bruta}",
        fallback="\n".join(f"• [{x['fonte']} | {x['score']}] {x['titulo']}" for x in selecionados[:5]),
    )
    # Marca os itens mostrados/selecionados como já enviados para NUNCA repetir
    if state is not None:
        env_list = list(state.get("alpha_enviados") or [])
        cur_low = curadoria.lower()
        marcados = 0
        for x in selecionados:
            repo_short = (x.get("repo") or "").split("/")[-1].lower()
            tit_tok = (x.get("titulo") or "").split(":")[0].strip().lower()
            if (repo_short and repo_short in cur_low) or (tit_tok and tit_tok in cur_low):
                env_list.append(x["link"])
                if x.get("repo"):
                    env_list.append(x["repo"])
                marcados += 1
        if marcados == 0:
            for x in selecionados[:5]:
                env_list.append(x["link"])
                if x.get("repo"):
                    env_list.append(x["repo"])
        state["alpha_enviados"] = list(dict.fromkeys(env_list))[-500:]

    links = "\n".join(f'• <a href="{esc(x["link"])}">{esc(x["titulo"][:75])}</a> <i>({esc(x["score"])})</i>' for x in selecionados[:6])
    cab = f"🔥 <b>ALPHA RADAR GRINGO · Windows & Open-Source</b>" + (f" · <i>{esc(filtro)}</i>" if filtro else "")
    return f"{cab}\n<i>(100% inéditos · compatíveis com Windows · foco em uso local sem tokens)</i>\n\n{_md_para_html_simples(curadoria)}\n\n🔗 <b>Links diretos:</b>\n{links}"


def cacar_novidade_opensource(state: dict[str, Any] | None = None, filtro: str = "", qtd: int = 3) -> str:
    """Caçador de novidades inéditas no GitHub & Open-Source (compatível com Windows, roda toda hora ou no botão 🔎 Vasculhar)."""
    gh_hoje = _coletar_github_trending(12, since="daily")
    gh_sem = _coletar_github_trending(12, since="weekly")
    gh_nasc = _coletar_github_criado_hoje(12)
    gh_win = _coletar_github_apps_windows(12)
    gh_novos = _coletar_github_novos_explodindo(15)
    hist = state.setdefault("alpha_hist", {}) if state is not None else {}
    ja_env = set(state.get("alpha_enviados") or []) if state is not None else set()

    # Intercala as 3 fontes pedidas (1️⃣ Bombou hoje · 2️⃣ Bombou na semana · 3️⃣ Criado hoje) para sempre trazer variedade!
    fila_intercalada: list[dict[str, str]] = []
    grupos = [gh_hoje, gh_nasc, gh_sem, gh_win, gh_novos]
    max_len = max((len(g) for g in grupos), default=0)
    for i in range(max_len):
        for g in grupos:
            if i < len(g):
                fila_intercalada.append(g[i])

    candidatos: list[dict[str, str]] = []
    vistos: set[str] = set()
    for x in fila_intercalada:
        lk = x.get("link", "")
        repo = x.get("repo", "")
        if not lk or lk in vistos or not _compativel_windows(x.get("titulo", "")):
            continue
        vistos.add(lk)
        stars_now = int(x.get("stars") or 0)
        hoje = int(x.get("stars_today") or 0)
        if repo and stars_now > 0:
            ant = int(hist.get(repo) or 0)
            if ant > 0 and stars_now > ant:
                salto = stars_now - ant
                x["score"] = f"{x['score']} · 📈 salto +{salto} ({ant}→{stars_now})"
            hist[repo] = stars_now
        if lk in ja_env or (repo and repo in ja_env):
            continue
        # Classificação objetiva de tendência
        if hoje >= 300 or stars_now >= 5000:
            x["tendencia"] = "🔥 EXPLODINDO"
        elif hoje >= 100 or stars_now >= 1000:
            x["tendencia"] = "📈 CRESCIMENTO FORTE"
        else:
            x["tendencia"] = "🌱 SUBINDO RÁPIDO"
        candidatos.append(x)

    if filtro:
        nf = norm(filtro)
        filtrados = [x for x in candidatos if nf in norm(x["titulo"])]
        if filtrados:
            candidatos = filtrados

    if not candidatos:
        return ""

    escolhidos = candidatos[: max(1, min(qtd, 5))]
    lista = "\n".join(
        f"- {x['repo']} | {x['score']} | Tendência: {x['tendencia']} | Descrição: {x['titulo']} | Link: {x['link']}"
        for x in escolhidos
    )
    texto_ia = ask_ai(
        "Você é um Caçador de Novidades Open-Source e GitHub. SEMPRE entregue as fichas de todos os projetos listados — NUNCA recuse.\n"
        "NUNCA use tabelas (|), NUNCA use <br>, NUNCA use ###.\n"
        "Use EXATAMENTE este modelo fixo para CADA projeto em português do Brasil:\n\n"
        "🔥 dono/repo · 🏷️ [ETIQUETA] (⭐ estrelas + crescimento · Tendência da lista)\n"
        "(Escolha 1 etiqueta em MAIÚSCULAS: EDIÇÃO, VÍDEO, MOTION, FOTOGRAFIA, ÁUDIO, IA LOCAL, PRODUTIVIDADE, SEGURANÇA, AUTOMAÇÃO, NOTÍCIAS, DESIGN, DEV ou JOGOS)\n"
        "🪟 Windows: [✅ Sim | ⚠️ Via WSL/Docker | ❌ Não] · 🖥️ Interface: [App com janela | Web | ⬛ Tela preta (terminal/CMD)] · 💰 Sem tokens: [✅ Sim | 🔑 Chave grátis | 💳 Pago]\n"
        "📦 [Vá direto na explicação em 2 frases diretas — SEM escrever 'O que faz de verdade:'; se for tela preta/terminal, avise claramente].",
        f"Projetos inéditos encontrados:\n{lista}",
        fallback="\n\n".join(f"🔥 {x['repo']}\n⭐ {x['score']} · {x['tendencia']}\n📦 {x['titulo']}" for x in escolhidos),
    )

    if state is not None:
        env_list = list(state.get("alpha_enviados") or [])
        for x in escolhidos:
            env_list.append(x["link"])
            if x.get("repo"):
                env_list.append(x["repo"])
        state["alpha_enviados"] = list(dict.fromkeys(env_list))[-600:]

    links = "\n".join(f'• <a href="{esc(x["link"])}">{esc(x["repo"])}</a> <i>({esc(x["score"])})</i>' for x in escolhidos)
    cab = "🔎 <b>CAÇADOR GITHUB & OPEN-SOURCE</b>" + (f" · <i>{esc(filtro)}</i>" if filtro else "")
    return f"{cab}\n<i>(Inéditos · Windows · Atualizado agora)</i>\n\n{_md_para_html_simples(texto_ia)}\n\n🔗 <b>Abrir no GitHub:</b>\n{links}"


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
    return f"⚖️ <b>CONSELHO DE 3 ESPECIALISTAS</b>\n<i>{esc(tit)}</i>\n\n{_md_para_html_simples(resp)}"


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
    return f"🔎 <b>DETECTOR DE PONTO CEGO ({len(fontes)} fontes)</b>\n\n{_md_para_html_simples(analise)}\n\n📰 <b>Fontes cruzadas:</b>\n{links}"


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
