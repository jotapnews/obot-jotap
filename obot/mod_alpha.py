"""Módulo Alpha / Frontier do obot.jotap (100% gratuito e open-source):
- 🔥 Alpha Radar Gringo (Hacker News + GitHub Trending + Product Hunt + Reddit)
- ⚖️ Conselho de 3 Especialistas (padrão LLM Council: Cético + Criador + Técnico + Veredito)
- 🔎 Detector de Ponto Cego (estilo Ground News: cruza 4-6 fontes sobre o mesmo fato)
- 🎯 Filtro de Sinal (nota silenciosa 0-10 antes de notificar)
"""

from __future__ import annotations

import logging
import os
import re
import urllib.parse
from datetime import timedelta
from typing import Any

import requests

from obot.ai_engine import ask_ai
from obot.config import now_brt
from obot.mod_studio import extrair_pagina_completa
from obot.mod_vigia import HEADERS, _parse_feed, clean_html, coletar_pagina, esc, fetch_text, norm

logger = logging.getLogger(__name__)

# Limite alto de histórico para NUNCA repetir projetos já mostrados (cobre milhares de repos)
MAX_ALPHA_ENVIADOS = 5000
MAX_ALPHA_HIST = 1000

# Catálogo amplo de buscas profundas no GitHub (sintaxe nativa da GitHub Search API, sem parênteses em qualifiers)
_GITHUB_DEEP_QUERIES: tuple[tuple[str, str, str], ...] = (
    ("Garimpo · Vídeo & FFmpeg", "topic:ffmpeg stars:>40 archived:false fork:false", "updated"),
    ("Garimpo · Editores de Vídeo", "topic:video-editor stars:>30 archived:false fork:false", "updated"),
    ("Garimpo · IA Local & Ollama", "topic:ollama stars:>40 archived:false fork:false", "updated"),
    ("Garimpo · Apps Windows", "topic:windows-app stars:>40 archived:false fork:false", "updated"),
    ("Garimpo · Apps Desktop (Tauri)", "topic:tauri stars:>50 archived:false fork:false", "updated"),
    ("Garimpo · Apps Desktop (Electron)", "topic:desktop-app stars:>50 archived:false fork:false", "updated"),
    ("Garimpo · Voz, Áudio & TTS", "topic:tts stars:>35 archived:false fork:false", "updated"),
    ("Garimpo · Transcrição & Whisper", "topic:whisper stars:>35 archived:false fork:false", "updated"),
    ("Garimpo · Produtividade & Notas", "topic:productivity stars:>60 archived:false fork:false", "updated"),
    ("Garimpo · Automação & Workflows", "topic:automation stars:>60 archived:false fork:false", "updated"),
    ("Garimpo · Imagem & Fotografia", "topic:image-processing stars:>50 archived:false fork:false", "updated"),
    ("Garimpo · Utilitários & Gerenciadores", "topic:file-manager stars:>40 archived:false fork:false", "updated"),
    ("Garimpo · Downloaders & Mídia", "topic:downloader stars:>40 archived:false fork:false", "updated"),
    ("Garimpo · Privacidade & Local-First", "topic:local-first stars:>50 archived:false fork:false", "updated"),
    ("Garimpo · Self-Hosted", "topic:self-hosted stars:>100 archived:false fork:false", "updated"),
    ("Garimpo · PDF & OCR", "topic:ocr stars:>40 archived:false fork:false", "updated"),
    ("Garimpo · Agentes IA", "topic:ai-agent stars:>50 archived:false fork:false", "updated"),
    ("Garimpo · MCP & Ferramentas IA", "topic:mcp stars:>40 archived:false fork:false", "updated"),
    ("Garimpo · Motion & Animação", "topic:animation stars:>50 archived:false fork:false", "updated"),
    ("Garimpo · Legendas & Subtitles", "topic:subtitles stars:>30 archived:false fork:false", "updated"),
    ("Garimpo · Backup & Sync", "topic:backup stars:>60 archived:false fork:false", "updated"),
    ("Garimpo · Extensões de Navegador", "topic:browser-extension stars:>50 archived:false fork:false", "updated"),
    ("Garimpo · Alternativas Open-Source", '"open source alternative" stars:>80 archived:false fork:false', "updated"),
    ("Garimpo · Emuladores & Games", "topic:emulator stars:>80 archived:false fork:false", "updated"),
    ("Garimpo · Acesso Remoto & Rede", "topic:remote-desktop stars:>50 archived:false fork:false", "updated"),
    ("Garimpo · Ferramentas de Terminal", "topic:cli-app stars:>80 archived:false fork:false", "updated"),
    ("Joias Ocultas · 50–300⭐", "windows app stars:50..300 archived:false fork:false", "updated"),
    ("Joias em Ascensão · 300–1.5k⭐", "desktop app stars:300..1500 archived:false fork:false", "updated"),
    ("Projetos Sólidos · 1.5k–8k⭐", "open source tool stars:1500..8000 archived:false fork:false", "updated"),
    ("Gigantes Atualizados · 8k+⭐", "desktop stars:>8000 archived:false fork:false", "updated"),
)

_TRENDING_LANGS: tuple[str, ...] = (
    "python", "rust", "typescript", "javascript", "go", "c%23", "c%2B%2B",
    "java", "kotlin", "zig", "shell", "svelte", "vue", "dart",
)

_GITHUB_TOPICS_HTML: tuple[str, ...] = (
    "windows", "desktop-app", "ollama", "video-editor", "ffmpeg", "productivity",
    "automation", "self-hosted", "tauri", "electron", "ai-agent", "audio",
    "ocr", "privacy", "downloader", "cli", "image-processing", "open-source",
)


def _gh_headers() -> dict[str, str]:
    headers = {
        "User-Agent": "obot-jotap/2.0",
        "Accept": "application/vnd.github+json",
    }
    tok = (os.getenv("GITHUB_TOKEN") or os.getenv("GH_TOKEN") or "").strip()
    if tok:
        headers["Authorization"] = f"Bearer {tok}"
    return headers


def _norm_key(val: str) -> str:
    return (val or "").strip().rstrip("/").lower()


def _ja_foi_enviado(item: dict[str, str], ja_enviados_norm: set[str]) -> bool:
    lk = _norm_key(item.get("link", ""))
    repo = _norm_key(item.get("repo", ""))
    return (bool(lk) and lk in ja_enviados_norm) or (bool(repo) and repo in ja_enviados_norm)


def _registrar_enviados(state: dict[str, Any] | None, itens: list[dict[str, str]]) -> None:
    if state is None or not itens:
        return
    env_list = list(state.get("alpha_enviados") or [])
    vistos = {_norm_key(v) for v in env_list if v}
    for x in itens:
        for val in (x.get("link", ""), x.get("repo", "")):
            nk = _norm_key(val)
            if nk and nk not in vistos:
                vistos.add(nk)
                env_list.append(nk)
    state["alpha_enviados"] = env_list[-MAX_ALPHA_ENVIADOS:]


def _item_from_gh_api(it: dict[str, Any], fonte: str, prefixo_score: str = "⭐") -> dict[str, str] | None:
    repo = (it.get("full_name") or "").strip()
    if not repo or it.get("archived") or it.get("fork"):
        return None
    desc = (it.get("description") or "").strip()[:160]
    stars = int(it.get("stargazers_count") or 0)
    criado = (it.get("created_at") or "")[:10]
    lang = (it.get("language") or "").strip()
    extra = f"criado {criado}" if criado else ""
    if lang:
        extra = f"{extra} · {lang}" if extra else lang
    score = f"{prefixo_score} {stars:,}" + (f" ({extra})" if extra else "")
    return {
        "fonte": fonte,
        "repo": repo,
        "titulo": f"{repo}: {desc}" if desc else repo,
        "link": it.get("html_url") or f"https://github.com/{repo}",
        "score": score,
        "stars": str(stars),
        "stars_today": "0",
    }


def _buscar_github_api(
    q: str,
    fonte: str,
    sort: str = "stars",
    per_page: int = 30,
    page: int = 1,
    prefixo_score: str = "⭐",
) -> tuple[list[dict[str, str]], bool]:
    """Consulta a Search API do GitHub. Retorna (itens, rate_limited)."""
    out: list[dict[str, str]] = []
    try:
        params = urllib.parse.urlencode({
            "q": q,
            "sort": sort,
            "order": "desc",
            "per_page": max(5, min(per_page, 50)),
            "page": max(1, min(page, 10)),
        })
        url = f"https://api.github.com/search/repositories?{params}"
        r = requests.get(url, headers=_gh_headers(), timeout=12)
        if r.status_code in (403, 429):
            logger.info("GitHub Search API rate limit (%s) em %s", r.status_code, fonte)
            return out, True
        if r.status_code == 200:
            for it in r.json().get("items") or []:
                parsed = _item_from_gh_api(it, fonte=fonte, prefixo_score=prefixo_score)
                if parsed:
                    out.append(parsed)
    except Exception as exc:
        logger.info("GitHub Search API falhou (%s): %s", fonte, exc)
    return out, False


# ==================== 1. ALPHA RADAR GRINGO ====================
def _coletar_hn(limit: int = 8, feed: str = "topstories", offset: int = 0) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    try:
        ids = requests.get(f"https://hacker-news.firebaseio.com/v0/{feed}.json", timeout=10).json() or []
        fatia = ids[offset : offset + max(limit * 2, 15)]
        for i in fatia:
            it = requests.get(f"https://hacker-news.firebaseio.com/v0/item/{i}.json", timeout=6).json()
            if it and it.get("title"):
                out.append({
                    "fonte": f"Hacker News ({feed.replace('stories', '')})",
                    "titulo": str(it["title"])[:140],
                    "link": str(it.get("url") or f"https://news.ycombinator.com/item?id={i}"),
                    "score": f"{it.get('score', 0)} pts",
                })
                if len(out) >= limit:
                    break
    except Exception as exc:
        logger.info("HN (%s) falhou: %s", feed, exc)
    return out


def _coletar_github_trending(limit: int = 25, since: str = "daily", lang: str = "") -> list[dict[str, str]]:
    """Coleta repositórios em alta no GitHub Trending (daily, weekly ou monthly, geral ou por linguagem)."""
    out: list[dict[str, str]] = []
    rot_map = {
        "daily": ("Bombou hoje", "hoje"),
        "weekly": ("Bombou na semana", "na semana"),
        "monthly": ("Bombou no mês", "no mês"),
    }
    rot_fonte, rot_tempo = rot_map.get(since, ("Bombou no GitHub", since))
    if lang:
        lang_label = urllib.parse.unquote(lang).upper()
        rot_fonte = f"Trending {lang_label} ({rot_tempo})"
    try:
        caminho = f"https://github.com/trending/{lang}?since={since}" if lang else f"https://github.com/trending?since={since}"
        raw = fetch_text(caminho, timeout=15)
        for bloco in re.findall(r"<article\b[^>]*class=[\"'][^\"']*Box-row[^\"']*[\"'][^>]*>(.*?)</article>", raw, re.S | re.I)[:limit]:
            m_repo = re.search(r'<h2[^>]*>.*?href="(/[^"]+)"', bloco, re.S | re.I)
            m_desc = re.search(r"<p[^>]*>(.*?)</p>", bloco, re.S | re.I)
            m_per = re.search(r"([\d,\.]+)\s+stars?\s+(?:today|this week|this month)", bloco, re.I)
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
        logger.info("GitHub Trending (%s/%s) falhou: %s", lang or "all", since, exc)
    return out


def _coletar_github_topic_html(topic: str, sort: str = "updated", limit: int = 20) -> list[dict[str, str]]:
    """Fallback HTML sem cota de Search API: lê repositórios direto de github.com/topics/<topic>."""
    out: list[dict[str, str]] = []
    try:
        raw = fetch_text(f"https://github.com/topics/{urllib.parse.quote(topic)}?o=desc&s={sort}", timeout=15)
        for bloco in re.findall(r"<article\b[^>]*>(.*?)</article>", raw, re.S | re.I):
            m_repo = re.search(r'<h3[^>]*>.*?href="(/[^"/]+/[^"/]+)"', bloco, re.S | re.I)
            if not m_repo:
                m_repo = re.search(r'href="(/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)"[^>]*class="[^"]*Link', bloco, re.S | re.I)
            if not m_repo:
                continue
            repo = m_repo.group(1).strip("/")
            if repo.startswith(("topics/", "orgs/", "sponsors/", "login")):
                continue
            m_desc = re.search(r"<p[^>]*>(.*?)</p>", bloco, re.S | re.I)
            desc = clean_html(m_desc.group(1))[:160] if m_desc else ""
            m_stars = re.search(r'id="repo-stars-counter-star"[^>]*>([^<]+)<', bloco, re.I)
            stars_txt = clean_html(m_stars.group(1)).strip() if m_stars else ""
            stars_num = 0
            if stars_txt:
                low_s = stars_txt.lower().replace(",", "")
                try:
                    stars_num = int(float(low_s[:-1]) * 1000) if low_s.endswith("k") else int(re.sub(r"[^\d]", "", low_s) or 0)
                except ValueError:
                    stars_num = 0
            score = f"⭐ {stars_num:,} (tópico #{topic})" if stars_num else f"💎 tópico #{topic}"
            out.append({
                "fonte": f"Tópico #{topic}",
                "repo": repo,
                "titulo": f"{repo}: {desc}" if desc else repo,
                "link": f"https://github.com/{repo}",
                "score": score,
                "stars": str(stars_num),
                "stars_today": "0",
            })
            if len(out) >= limit:
                break
    except Exception as exc:
        logger.info("GitHub Topic HTML (%s) falhou: %s", topic, exc)
    return out


def _coletar_github_criado_hoje(limit: int = 25) -> list[dict[str, str]]:
    """Pega o NOVO DE VERDADE: repositórios criados HOJE (ou nas últimas 24h) já com >10 estrelas."""
    out: list[dict[str, str]] = []
    for dias_atras in (0, 1):
        data_ref = (now_brt() - timedelta(days=dias_atras)).strftime("%Y-%m-%d")
        fonte = "Criado hoje 🆕" if dias_atras == 0 else "Criado ontem 🆕"
        itens, rate_limited = _buscar_github_api(
            q=f"created:>={data_ref} stars:>10 archived:false fork:false",
            fonte=fonte,
            sort="stars",
            per_page=limit,
            prefixo_score="🆕",
        )
        for x in itens:
            x["stars_today"] = x.get("stars", "0")
        out.extend(itens)
        if rate_limited or len(out) >= 10:
            break
    return out


def _coletar_github_novos_explodindo(limit: int = 25) -> list[dict[str, str]]:
    """Usa a API do GitHub para achar projetos RECÉM-CRIADOS (últimos 14 dias) explodindo em estrelas."""
    desde = (now_brt() - timedelta(days=14)).strftime("%Y-%m-%d")
    itens, _ = _buscar_github_api(
        q=f"created:>{desde} stars:>50 archived:false fork:false",
        fonte="GitHub Novos 🔥",
        sort="stars",
        per_page=limit,
        prefixo_score="🚀",
    )
    return itens


def _coletar_product_hunt(limit: int = 6) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    try:
        itens = _parse_feed(fetch_text("https://www.producthunt.com/feed", timeout=12))
        for it in itens[:limit]:
            out.append({"fonte": "Product Hunt", "titulo": it["titulo"][:140], "link": it["link"], "score": "🚀 lançamento"})
    except Exception as exc:
        logger.info("Product Hunt falhou: %s", exc)
    return out


def _coletar_reddit_gringo(limit: int = 6, subs: tuple[str, ...] = ("LocalLLaMA", "artificial", "opensource", "selfhosted")) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for sub in subs:
        try:
            r = requests.get(
                f"https://www.reddit.com/r/{sub}/hot.rss?limit=6",
                headers={"User-Agent": "obot-jotap/2.0 (rss reader)"},
                timeout=10,
            )
            if r.status_code == 200:
                for it in _parse_feed(r.text)[:3]:
                    out.append({"fonte": f"Reddit r/{sub}", "titulo": it["titulo"][:140], "link": it["link"], "score": "📈 viral"})
                    if len(out) >= limit:
                        return out
        except Exception:
            continue
    return out


def _compativel_windows(titulo: str) -> bool:
    """Descarta listas awesome-*, spam/malware, firmware embarcado e projetos exclusivos de Mac/iOS/Linux desktop."""
    t = norm(titulo)
    low = (titulo or "").lower()
    bloquear = (
        "macos only", "for macos", "mac app", "swiftui", "xcode", "ios app", "iphone only",
        "android only", "hyprland", "waybar", "wayland only", "gnome extension", "kde plasma",
        "nixos", "arch linux only", "linux kernel", "esp32", "firmware", "arduino", "raspberry pi only",
        "apple development", "curated list", "awesome ", "best practice", "openpilot",
        "/.github", "-download/", "crack", "keygen", "roblox-executor", "activator",
        "free-download", "nitro-gen", "stealer", "aimbot", "wallhack", "hwid-spoofer",
    )
    return not any(b in t or b in low for b in bloquear)


def _coletar_github_apps_windows(limit: int = 25) -> list[dict[str, str]]:
    """Busca projetos recentes de apps reais para Windows/Desktop/Local AI no GitHub."""
    desde = (now_brt() - timedelta(days=45)).strftime("%Y-%m-%d")
    itens, _ = _buscar_github_api(
        q=f"windows OR desktop OR electron OR tauri OR ollama created:>{desde} stars:>35 archived:false fork:false",
        fonte="GitHub Windows/PC 🔥",
        sort="stars",
        per_page=limit,
        prefixo_score="⭐",
    )
    return itens


def _explorar_github_profundo(
    ja_enviados_norm: set[str],
    state: dict[str, Any] | None,
    alvo_qtd: int = 12,
    filtro: str = "",
) -> list[dict[str, str]]:
    """Exploração profunda contínua em milhões de repositórios do GitHub (API paginada + fallback HTML por linguagem/tópico).

    Acionada automaticamente quando o Trending/Recentes já foi todo visto — garante sempre achados únicos, exclusivos e inéditos.
    """
    cursor = state.setdefault("alpha_cursor", {"idx": 0, "page": 1, "lang_idx": 0, "topic_idx": 0}) if state is not None else {"idx": 0, "page": 1, "lang_idx": 0, "topic_idx": 0}
    coletados: list[dict[str, str]] = []
    vistos: set[str] = set()
    rate_limited = False

    def _absorver(lote: list[dict[str, str]]) -> None:
        for x in lote:
            lk = _norm_key(x.get("link", ""))
            repo = _norm_key(x.get("repo", ""))
            if not lk or lk in vistos or (repo and repo in vistos):
                continue
            if not _compativel_windows(x.get("titulo", "")):
                continue
            if _ja_foi_enviado(x, ja_enviados_norm):
                continue
            vistos.add(lk)
            if repo:
                vistos.add(repo)
            coletados.append(x)

    # 1) Se o usuário passou um filtro específico, busca direto no GitHub por aquele tema (paginado)
    if filtro:
        for pg in range(1, 4):
            lote, rl = _buscar_github_api(
                q=f"{filtro} stars:>15 archived:false fork:false",
                fonte=f"Busca GitHub · {filtro}",
                sort="updated" if pg > 1 else "stars",
                per_page=30,
                page=pg,
                prefixo_score="🔎",
            )
            _absorver(lote)
            if rl:
                rate_limited = True
                break
            if len(coletados) >= alvo_qtd or len(lote) < 20:
                break

    # 2) Rotação pelo catálogo amplo de 24 nichos × até 10 páginas (= 7.200+ repos únicos só na rotação principal)
    n_queries = len(_GITHUB_DEEP_QUERIES)
    tentativas_api = 0
    while len(coletados) < alvo_qtd and not rate_limited and tentativas_api < 5:
        idx = int(cursor.get("idx", 0)) % n_queries
        page = max(1, min(int(cursor.get("page", 1)), 10))
        rotulo, query, sort_by = _GITHUB_DEEP_QUERIES[idx]
        lote, rl = _buscar_github_api(
            q=query,
            fonte=rotulo,
            sort=sort_by,
            per_page=30,
            page=page,
            prefixo_score="💎",
        )
        tentativas_api += 1
        # Avança para o próximo nicho a cada consulta (máxima variedade!); quando completa a volta nos 24 nichos, sobe a página
        prox_idx = (idx + 1) % n_queries
        prox_page = page + 1 if prox_idx == 0 else page
        if prox_page > 10:
            prox_page = 1
        cursor["idx"] = prox_idx
        cursor["page"] = prox_page
        if rl:
            rate_limited = True
            break
        _absorver(lote)

    # 3) Fallback HTML sem limite de Search API (GitHub Trending por linguagem + páginas de Tópicos)
    tentativas_html = 0
    while len(coletados) < alvo_qtd and tentativas_html < 6:
        tentativas_html += 1
        if tentativas_html % 2 == 1:
            l_idx = int(cursor.get("lang_idx", 0)) % len(_TRENDING_LANGS)
            lang = _TRENDING_LANGS[l_idx]
            cursor["lang_idx"] = (l_idx + 1) % len(_TRENDING_LANGS)
            since = "monthly" if (l_idx % 2 == 0) else "weekly"
            _absorver(_coletar_github_trending(25, since=since, lang=lang))
        else:
            t_idx = int(cursor.get("topic_idx", 0)) % len(_GITHUB_TOPICS_HTML)
            topic = _GITHUB_TOPICS_HTML[t_idx]
            cursor["topic_idx"] = (t_idx + 1) % len(_GITHUB_TOPICS_HTML)
            sort_t = "updated" if (t_idx % 2 == 0) else "stars"
            _absorver(_coletar_github_topic_html(topic, sort=sort_t, limit=20))

    return coletados


def _coletar_pool_inedito(
    state: dict[str, Any] | None,
    min_needed: int = 5,
    filtro: str = "",
    incluir_externos: bool = False,
) -> list[dict[str, str]]:
    """Coleta pool 100% inédito em 3 camadas:
    Camada 1: Trending (hoje/semana/mês) + Criado hoje + Novos explodindo + Apps Windows (+ HN/PH/Reddit no Alpha).
    Camada 2: Exploração profunda paginada no GitHub (24 nichos + faixas de estrelas) quando Camada 1 não basta.
    Camada 3: Fallback HTML (Trending por linguagem + Tópicos GitHub + HN/Reddit extras) se a API limitar.
    """
    hist = state.setdefault("alpha_hist", {}) if state is not None else {}
    ja_env_norm = {_norm_key(v) for v in (state.get("alpha_enviados") or []) if v} if state is not None else set()

    gh_hoje = _coletar_github_trending(25, since="daily")
    gh_sem = _coletar_github_trending(25, since="weekly")
    gh_mes = _coletar_github_trending(25, since="monthly")
    gh_nasc = _coletar_github_criado_hoje(25)
    gh_win = _coletar_github_apps_windows(25)
    gh_novos = _coletar_github_novos_explodindo(25)

    grupos: list[list[dict[str, str]]] = [gh_hoje, gh_nasc, gh_sem, gh_win, gh_novos, gh_mes]

    # Intercala os grupos do GitHub para garantir variedade máxima
    fila_intercalada: list[dict[str, str]] = []
    max_len = max((len(g) for g in grupos), default=0)
    for i in range(max_len):
        for g in grupos:
            if i < len(g):
                fila_intercalada.append(g[i])

    candidatos: list[dict[str, str]] = []
    vistos: set[str] = set()

    def _adicionar_lote(lote: list[dict[str, str]], aplicar_filtro: bool = True) -> None:
        nf = norm(filtro) if (filtro and aplicar_filtro) else ""
        for x in lote:
            lk = _norm_key(x.get("link", ""))
            repo = x.get("repo", "")
            repo_k = _norm_key(repo)
            if not lk or lk in vistos or (repo_k and repo_k in vistos):
                continue
            if not _compativel_windows(x.get("titulo", "")):
                continue
            vistos.add(lk)
            if repo_k:
                vistos.add(repo_k)
            stars_now = int(x.get("stars") or 0)
            hoje = int(x.get("stars_today") or 0)
            if repo and stars_now > 0:
                ant = int(hist.get(repo) or 0)
                if ant > 0 and stars_now > ant:
                    salto = stars_now - ant
                    x["score"] = f"{x['score']} · 📈 salto +{salto} ({ant}→{stars_now})"
                hist[repo] = stars_now
            if _ja_foi_enviado(x, ja_env_norm):
                continue
            if nf and nf not in norm(x.get("titulo", "")):
                continue
            if hoje >= 300 or stars_now >= 5000:
                x["tendencia"] = "🔥 EXPLODINDO"
            elif hoje >= 100 or stars_now >= 1000:
                x["tendencia"] = "📈 CRESCIMENTO FORTE"
            elif "Garimpo" in x.get("fonte", "") or "Joias" in x.get("fonte", "") or "Tópico" in x.get("fonte", ""):
                x["tendencia"] = "💎 GARIMPO EXCLUSIVO"
            else:
                x["tendencia"] = "🌱 SUBINDO RÁPIDO"
            candidatos.append(x)

    _adicionar_lote(fila_intercalada, aplicar_filtro=True)

    # Se a Camada 1 do GitHub acabou (ou não atingiu a meta), ativa automaticamente a Exploração Profunda no GitHub!
    if len(candidatos) < min_needed:
        profundos = _explorar_github_profundo(
            ja_enviados_norm=ja_env_norm | vistos,
            state=state,
            alvo_qtd=max(min_needed * 2, 12),
            filtro=filtro,
        )
        _adicionar_lote(profundos, aplicar_filtro=False)

    # No Alpha Radar, acrescenta alguns lançamentos de Product Hunt / Reddit / HN como complemento (sem dominar os repos GitHub)
    if incluir_externos:
        outros = _coletar_product_hunt(4) + _coletar_reddit_gringo(4) + _coletar_hn(4, feed="showstories")
        _adicionar_lote(outros, aplicar_filtro=True)
        if len(candidatos) < min_needed:
            extras_ext = (
                _coletar_hn(10, feed="topstories")
                + _coletar_hn(10, feed="beststories")
                + _coletar_reddit_gringo(8, subs=("SideProject", "software", "windowsapps", "DataHoarder"))
            )
            _adicionar_lote(extras_ext, aplicar_filtro=False)

    if state is not None and len(hist) > MAX_ALPHA_HIST:
        for k in list(hist)[:-MAX_ALPHA_HIST]:
            hist.pop(k, None)

    return candidatos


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
    """Coleta projetos INÉDITOS compatíveis com Windows em explosão ou garimpo profundo no GitHub, HN, Product Hunt e Reddit."""
    itens = _coletar_pool_inedito(state=state, min_needed=5, filtro=filtro, incluir_externos=True)

    if not itens:
        return "⚠️ <b>Alpha Radar Gringo (Windows)</b>\nInstabilidade momentânea ao consultar o GitHub e as fontes agora. Toque novamente em alguns segundos!"

    selecionados = itens[:12]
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
        f"Filtro do usuário: {filtro or 'programas úteis para Windows sem gastar tokens + projetos inéditos do GitHub'}\n\nItens inéditos coletados:\n{lista_bruta}",
        fallback="\n".join(f"• [{x['fonte']} | {x['score']}] {x['titulo']}" for x in selecionados[:5]),
    )
    # Identifica os itens efetivamente exibidos (no texto da IA + na lista de links) e marca TODOS para NUNCA repetir
    cur_low = curadoria.lower()
    exibidos: list[dict[str, str]] = []
    for x in selecionados:
        repo_short = (x.get("repo") or "").split("/")[-1].lower()
        tit_tok = (x.get("titulo") or "").split(":")[0].strip().lower()
        if (repo_short and repo_short in cur_low) or (tit_tok and tit_tok in cur_low):
            exibidos.append(x)
    if len(exibidos) < 5:
        for x in selecionados:
            if x not in exibidos:
                exibidos.append(x)
            if len(exibidos) >= 5:
                break
    exibidos = exibidos[:6]
    _registrar_enviados(state, exibidos)

    links = "\n".join(f'• <a href="{esc(x["link"])}">{esc(x["titulo"][:75])}</a> <i>({esc(x["score"])})</i>' for x in exibidos)
    cab = "🔥 <b>ALPHA RADAR GRINGO · Windows & Open-Source</b>" + (f" · <i>{esc(filtro)}</i>" if filtro else "")
    return f"{cab}\n<i>(100% inéditos · sem repetição · exploração contínua no GitHub & Open-Source)</i>\n\n{_md_para_html_simples(curadoria)}\n\n🔗 <b>Links diretos:</b>\n{links}"


def cacar_novidade_opensource(state: dict[str, Any] | None = None, filtro: str = "", qtd: int = 3) -> str:
    """Caçador contínuo de novidades inéditas no GitHub & Open-Source (compatível com Windows, nunca repete e nunca para)."""
    alvo = max(1, min(qtd, 5))
    candidatos = _coletar_pool_inedito(state=state, min_needed=alvo, filtro=filtro, incluir_externos=False)

    if not candidatos:
        return ""

    escolhidos = candidatos[:alvo]
    lista = "\n".join(
        f"- {x.get('repo') or x['titulo']} | {x['fonte']} | {x['score']} | Tendência: {x['tendencia']} | Descrição: {x['titulo']} | Link: {x['link']}"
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
        fallback="\n\n".join(f"🔥 {x.get('repo') or x['titulo']}\n⭐ {x['score']} · {x['tendencia']}\n📦 {x['titulo']}" for x in escolhidos),
    )

    _registrar_enviados(state, escolhidos)

    links = "\n".join(f'• <a href="{esc(x["link"])}">{esc(x.get("repo") or x["titulo"][:60])}</a> <i>({esc(x["score"])})</i>' for x in escolhidos)
    cab = "🔎 <b>CAÇADOR GITHUB & OPEN-SOURCE</b>" + (f" · <i>{esc(filtro)}</i>" if filtro else "")
    return f"{cab}\n<i>(100% inéditos · sem repetição · exploração contínua no GitHub)</i>\n\n{_md_para_html_simples(texto_ia)}\n\n🔗 <b>Abrir no GitHub:</b>\n{links}"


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
