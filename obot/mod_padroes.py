"""Módulo Padrões & Fontes (portado das fontes, temas e busca do CONSPIRACIONAL JP para o obot.jotap):
- Sensores Oficiais (ONU, OMS, WEF, gov.br, Câmara, Senado, UE, Federal Register)
- Sensores Internacionais (Vigilant Citizen, Corbett Report, Unlimited Hangout, UK Column, Off-Guardian, etc.)
- Sensores Nacionais (Fim dos Tempos, Telegram público t.me/s/*, YouTube RSS)
- Fóruns (Lemmy c/conspiracy — marcado como RUMOR)
- 42 subtemas + 12 transversais + 11 símbolos + dicionário PT/EN + destaque 🔴 TEM A VER
- Busca Mundial (Google News PT/EN) + Acervo (Archive.org + Open Library)
- Classificação objetiva: FATO (oficial) · SINAL (2+ fontes) · HIPÓTESE (alternativa) · RUMOR (fórum)
- Anti-repetição e anti-venda/promocional.
"""

from __future__ import annotations

import logging
import re
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import requests

from obot.ai_engine import ask_ai
from obot.config import DATA_DIR
from obot.mod_alpha import _md_para_html_simples
from obot.mod_vigia import (
    HEADERS,
    _parse_feed,
    clean_html,
    enviar_card_novidade,
    esc,
    fetch_text,
    norm,
    traduzir_pt,
)

logger = logging.getLogger(__name__)

MAX_PADROES_ENVIADOS = 3000
RSS_BRASIL_FILE = DATA_DIR / "rss_brasil.txt"
_RSS_BRASIL_CACHE: list[str] | None = None


def carregar_rss_brasil(path: Path | None = None) -> list[str]:
    """Carrega a lista de ~744 feeds RSS de notícias do Brasil (cópia do CONSPIRACIONAL JP)."""
    global _RSS_BRASIL_CACHE
    if path is None and _RSS_BRASIL_CACHE is not None:
        return _RSS_BRASIL_CACHE
    p = path or RSS_BRASIL_FILE
    urls: list[str] = []
    if p.exists():
        for ln in p.read_text(encoding="utf-8", errors="ignore").splitlines():
            u = ln.strip()
            if u.startswith(("http://", "https://")):
                urls.append(u)
    if path is None:
        _RSS_BRASIL_CACHE = urls
    return urls

# ==================== 1. FONTES / SENSORES ====================
SENSORES_OFICIAIS: tuple[dict[str, Any], ...] = (
    {"id": "o-onu-pt", "nome": "ONU News (PT)", "camada": "oficial", "idioma": "pt", "kind": "rss", "ref": "https://news.un.org/feed/subscribe/pt/news/all/rss.xml"},
    {"id": "o-onu", "nome": "ONU News (EN)", "camada": "oficial", "idioma": "en", "kind": "rss", "ref": "https://news.un.org/feed/subscribe/en/news/all/rss.xml"},
    {"id": "o-oms", "nome": "OMS / WHO", "camada": "oficial", "idioma": "en", "kind": "rss", "ref": "https://www.who.int/rss-feeds/news-english.xml"},
    {"id": "o-govbr", "nome": "Portal gov.br", "camada": "oficial", "idioma": "pt", "kind": "rss", "ref": "https://www.gov.br/rss.xml"},
    {"id": "o-camara", "nome": "Agência Câmara", "camada": "oficial", "idioma": "pt", "kind": "rss", "ref": "https://www.camara.leg.br/noticias/rss/ultimas-noticias"},
    {"id": "o-senado", "nome": "Agência Senado", "camada": "oficial", "idioma": "pt", "kind": "rss", "ref": "https://www12.senado.leg.br/noticias/feed/rss"},
    {"id": "o-ec", "nome": "Comissão Europeia", "camada": "oficial", "idioma": "en", "kind": "rss", "ref": "https://ec.europa.eu/commission/presscorner/api/rss?language=en"},
    {"id": "o-fedreg", "nome": "Federal Register (EUA)", "camada": "oficial", "idioma": "en", "kind": "rss", "ref": "https://www.federalregister.gov/api/v1/documents.rss?conditions%5Btype%5D%5B%5D=PRESDOCU"},
)

SENSORES_INTERNACIONAIS: tuple[dict[str, Any], ...] = (
    {"id": "i-vigilant", "nome": "Vigilant Citizen", "camada": "internacional", "idioma": "en", "kind": "rss", "ref": "https://vigilantcitizen.com/feed/"},
    {"id": "i-corbett", "nome": "The Corbett Report", "camada": "internacional", "idioma": "en", "kind": "rss", "ref": "https://www.corbettreport.com/feed/"},
    {"id": "i-hangout", "nome": "Unlimited Hangout", "camada": "internacional", "idioma": "en", "kind": "rss", "ref": "https://unlimitedhangout.com/feed/"},
    {"id": "i-tlav", "nome": "The Last American Vagabond", "camada": "internacional", "idioma": "en", "kind": "rss", "ref": "https://www.thelastamericanvagabond.com/feed/"},
    {"id": "i-ukcolumn", "nome": "UK Column", "camada": "internacional", "idioma": "en", "kind": "rss", "ref": "https://www.ukcolumn.org/rss.xml"},
    {"id": "i-offguardian", "nome": "Off-Guardian", "camada": "internacional", "idioma": "en", "kind": "rss", "ref": "https://off-guardian.org/feed/"},
    {"id": "i-geopolitics", "nome": "Geopolitics & Empire", "camada": "internacional", "idioma": "en", "kind": "rss", "ref": "https://geopoliticsandempire.com/feed/"},
    {"id": "i-iceage", "nome": "Ice Age Farmer", "camada": "internacional", "idioma": "en", "kind": "rss", "ref": "https://www.iceagefarmer.com/feed/"},
    {"id": "i-truthstream", "nome": "Truthstream Media", "camada": "internacional", "idioma": "en", "kind": "rss", "ref": "https://truthstreammedia.com/feed/"},
    {"id": "i-reallygraceful", "nome": "reallygraceful", "camada": "internacional", "idioma": "en", "kind": "rss", "ref": "https://reallygraceful.com/feed/"},
)

SENSORES_NACIONAIS: tuple[dict[str, Any], ...] = (
    {"id": "g-thiago", "nome": "Thiago Lima (YouTube)", "camada": "nacional", "idioma": "pt", "kind": "youtube", "ref": "UCul7RtuTpGhIW1m3sXfzuEw"},
    {"id": "g-fimtempos-rss", "nome": "Fim dos Tempos", "camada": "nacional", "idioma": "pt", "kind": "rss", "ref": "https://fimdostemposacademy.com/feed/"},
    {"id": "g-fimtempos-tg", "nome": "Fim dos Tempos (TG)", "camada": "nacional", "idioma": "pt", "kind": "telegram", "ref": "fimdostemposbrasil"},
    {"id": "g-globalismo", "nome": "GlobalismoNOM2030 (TG)", "camada": "nacional", "idioma": "pt", "kind": "telegram", "ref": "GlobalismoNOM2030"},
    {"id": "g-especulando", "nome": "Especulando os Fatos (TG)", "camada": "nacional", "idioma": "pt", "kind": "telegram", "ref": "EspeculandoOsFatosMinutosdaMente"},
    {"id": "g-antinova", "nome": "Anti Nova Ordem (TG)", "camada": "nacional", "idioma": "pt", "kind": "telegram", "ref": "antinovaordemoficial"},
)

SENSORES_FORUNS: tuple[dict[str, Any], ...] = (
    {"id": "f-lemmy", "nome": "Lemmy c/conspiracy", "camada": "forum", "idioma": "en", "kind": "rss", "ref": "https://lemmy.world/feeds/c/conspiracy.xml?sort=New"},
    {"id": "f-lemmy-ml", "nome": "Lemmy.ml c/conspiracy", "camada": "forum", "idioma": "en", "kind": "rss", "ref": "https://lemmy.ml/feeds/c/conspiracy.xml?sort=New"},
)

TODOS_SENSORES: tuple[dict[str, Any], ...] = (
    SENSORES_OFICIAIS + SENSORES_INTERNACIONAIS + SENSORES_NACIONAIS + SENSORES_FORUNS
)

CONSULTAS_ABERTAS: tuple[tuple[str, str], ...] = (
    ("CBDC & Moeda Digital", "CBDC OR Drex OR central bank digital currency"),
    ("Identidade Digital & Biometria", "digital identity wallet OR biometric ID law"),
    ("WEF & Grande Reset", "World Economic Forum OR Great Reset Davos"),
    ("OMS & Acordo Pandêmico", "WHO pandemic agreement OR IHR amendments"),
    ("Agenda 2030 & ONU", "Agenda 2030 UN OR SDG global governance"),
    ("Robôs Humanoides & Transhumanismo", "humanoid robot OR brain chip neuralink transhumanism"),
    ("Cidade 15 min & Crédito Carbono", "15 minute city OR personal carbon credit"),
    ("Simbolismo & Cultura Pop", "subliminal symbolism OR Economist World Ahead OR Simpsons predicted"),
    ("Documentos Desclassificados & MK Ultra", "declassified CIA MKUltra OR whistleblower leaked documents"),
    ("Geoengenharia & HAARP", "geoengineering stratospheric aerosol OR HAARP ionosphere"),
)

# ==================== 2. TEMAS, SÍMBOLOS E DICIONÁRIO PT/EN ====================
# (nome_pt, termos_busca[], fraco?)
TEMAS_REGRAS: tuple[tuple[str, tuple[str, ...], bool], ...] = (
    ("Pizzagate / Pedogate", ("pizzagate", "pedogate", "epstein files", "arquivos epstein", "rede epstein", "pedovore", "frazzledrip", "adrenocromo", "adrenochrome"), False),
    ("Sociedades Secretas", ("skull and bones", "caveira e ossos", "bohemian grove", "bosque boemio", "maconaria", "freemasonry", "freemasons", "illuminati", "iluminatis", "red shoes club", "black eye club"), False),
    ("Contaminação & Alimentos", ("chemtrails", "rastros quimicos", "geoengenharia", "geoengineering", "haarp", "fluoretacao", "water fluoridation", "fluor na agua", "black goo", "gosma preta", "comida envenenada", "aditivos alimentares", "alimento contaminado", "agua contaminada"), False),
    ("Agenda Cultural & Símbolos", ("baphomet", "templo satanico", "satanic temple", "agenda trans", "ideologia de genero", "simbolos invertidos", "cruz invertida", "moda infectada", "met gala occult", "mensagem subliminar", "subliminal message", "simbolismo oculto"), False),
    ("Controle Mental & Programação", ("mk ultra", "mkultra", "mk delta", "mk beta kitten", "controle mental", "mind control", "programacao preditiva", "predictive programming", "simpsons previram", "simpsons predicted", "borboleta monarch", "monarch programming"), False),
    ("Prelúdios do Fim & Reset", ("grande reset", "great reset", "acordo pandemico", "pandemic agreement", "tratado pandemico", "who pandemic treaty", "robos humanoides", "humanoid robot", "quarta revolucao industrial", "fourth industrial revolution", "klaus schwab", "transhumanismo", "transhumanism", "neuralink", "chip cerebral", "apocalipse orquestrado"), False),
    ("Conhecimento Oculto", ("gematria", "georgia guidestones", "pedras guias da georgia", "anjos caidos", "fallen angels", "nefilins", "nephilim", "livro de enoque", "book of enoch", "frequencia 432", "432 hz", "gobekli tepe"), False),
    ("Agenda 2030 / 21 & Globalismo", ("agenda 2030", "agenda 21", "agenda globalista", "globalismo", "globalist", "nova ordem mundial", "new world order", "governanca global", "global governance", "you will own nothing", "voce nao tera nada"), False),
    ("CBDC / Drex & Identidade Digital", ("cbdc", "drex", "real digital", "euro digital", "moeda digital", "digital currency", "identidade digital", "digital identity", "digital id", "reconhecimento facial", "facial recognition", "biometria obrigatoria", "passaporte vacinal", "vaccine passport"), False),
    ("Cidade 15 min, Carbono & Insetos", ("cidade de 15 minutos", "15-minute city", "15 minute city", "credito de carbono", "carbon credit", "pegada de carbono", "comida de inseto", "insetos comestiveis", "insect food", "farinha de grilo"), False),
    ("Capas The Economist", ("the world ahead", "economist cover", "capa da economist"), False),
    ("Símbolos Ocultos", ("olho que tudo ve", "all-seeing eye", "eye of providence", "piso xadrez", "checkered floor", "um olho tampado", "one eye covered", "666"), True),
)

GLOBAIS_FORTES: tuple[str, ...] = (
    "onu", "oms", "wef", "forum economico mundial", "world economic forum", "nacoes unidas",
    "united nations", "world health organization", "organizacao mundial da saude", "davos",
    "klaus schwab", "drex", "passaporte vacinal", "vaccine passport", "moeda digital",
    "digital currency", "implante de chip", "microchip", "chip subcutaneo", "tratado pandemico",
    "nova ordem mundial", "globalismo", "globalist",
)

GLOBAIS_FRACOS: tuple[str, ...] = (
    "vigilancia", "surveillance", "controle social", "social control", "censura", "censorship",
    "inteligencia artificial", "artificial intelligence", "biometria", "biometric",
    "reconhecimento facial", "facial recognition", "identidade digital", "digital identity",
    "documento vazado", "leaked document", "desclassificado", "declassified", "whistleblower",
)

NEG_REGRAS: dict[str, re.Pattern[str]] = {
    "Sociedades Secretas": re.compile(r"\b(ubisoft|epic games|gameplay|ps5|ps4|xbox|steam|boxe|ufc|mma|nocaute)\b", re.I),
}

DICIONARIO_PT_EN: tuple[tuple[str, str], ...] = (
    ("tráfico de órgãos", "organ trafficking"),
    ("conspiração", "conspiracy"),
    ("governo oculto", "shadow government"),
    ("nova ordem mundial", "new world order"),
    ("sociedades secretas", "secret societies"),
    ("controle mental", "mind control"),
    ("lavagem cerebral", "brainwashing"),
    ("vigilância", "surveillance"),
    ("censura", "censorship"),
    ("documento vazado", "leaked document"),
    ("desclassificado", "declassified"),
    ("operação secreta", "covert operation"),
    ("falso ataque", "false flag"),
    ("arma biológica", "bioweapon"),
    ("experimento humano", "human experiment"),
    ("desaparecidos", "missing persons"),
    ("maçonaria", "freemasonry"),
    ("adrenocromo", "adrenochrome"),
    ("clube do sapato vermelho", "red shoes club"),
    ("clube do olho roxo", "black eye club"),
    ("flúor na água", "water fluoridation"),
    ("comida envenenada", "poison food"),
    ("símbolos invertidos", "inverted symbols"),
    ("programação preditiva", "predictive programming"),
    ("grande reset", "great reset"),
    ("acordo pandêmico", "pandemic agreement"),
    ("robôs humanoides", "humanoid robots"),
    ("quarta revolução industrial", "fourth industrial revolution"),
    ("transhumanismo", "transhumanism"),
    ("pedras guias da geórgia", "georgia guidestones"),
    ("anjos caídos", "fallen angels"),
    ("identidade digital", "digital identity"),
    ("moeda digital", "central bank digital currency"),
    ("cidade de 15 minutos", "15 minute city"),
    ("crédito de carbono", "carbon credit"),
    ("comida de inseto", "edible insects"),
)

_PROMO_RE = re.compile(
    r"(hotmart\.com|kiwify|monetizze|eduzz|checkout|cupom|desconto|compre agora|inscreva-se no curso|chave pix|apoie via pix|oferta imperd)",
    re.I,
)


def expandir_termo_pt_en(termo: str) -> list[str]:
    """Expande uma consulta em PT para incluir equivalentes em EN usando o dicionário do projeto."""
    bruto = (termo or "").strip()
    if not bruto:
        return []
    n_bruto = norm(bruto)
    out = [bruto]
    for pt, en in DICIONARIO_PT_EN:
        n_pt, n_en = norm(pt), norm(en)
        if n_pt in n_bruto or n_bruto in n_pt:
            if en.lower() not in [x.lower() for x in out]:
                out.append(en)
        elif n_en in n_bruto or n_bruto in n_en:
            if pt.lower() not in [x.lower() for x in out]:
                out.append(pt)
    return out[:3]


def _eh_promocional(texto: str, link: str = "") -> bool:
    return bool(_PROMO_RE.search(f"{texto} {link}"))


def _achar_termo(txt_pad: str, termo_norm: str) -> bool:
    if len(termo_norm) >= 7:
        return f" {termo_norm}" in txt_pad
    return f" {termo_norm} " in txt_pad


def etiquetar_padrao(titulo: str, resumo: str = "") -> dict[str, Any]:
    """Avalia destaque 🔴 TEM A VER, temas e termos encontrados (mesma lógica do temas.js)."""
    txt_norm = norm(f"{titulo} {resumo}")
    txt_pad = f" {txt_norm} "
    temas_hit: list[str] = []
    termos_hit: list[str] = []
    fortes = 0
    fracos = 0

    for nome_tema, kws, eh_fraco in TEMAS_REGRAS:
        neg = NEG_REGRAS.get(nome_tema)
        if neg and neg.search(txt_norm):
            continue
        hits_local = [kw for kw in kws if _achar_termo(txt_pad, norm(kw))]
        if not hits_local:
            continue
        if eh_fraco:
            fracos += len(hits_local)
            if len(hits_local) >= 2:
                temas_hit.append(nome_tema)
                termos_hit.extend(hits_local)
        else:
            fortes += len(hits_local)
            temas_hit.append(nome_tema)
            termos_hit.extend(hits_local)

    for g in GLOBAIS_FORTES:
        if _achar_termo(txt_pad, g):
            fortes += 1
            termos_hit.append(g.upper() if len(g) <= 4 else g)
    for g in GLOBAIS_FRACOS:
        if _achar_termo(txt_pad, g):
            fracos += 1
            termos_hit.append(g)

    return {
        "vm": fortes > 0 or fracos >= 2,
        "temas": list(dict.fromkeys(temas_hit))[:3],
        "termos": list(dict.fromkeys(termos_hit))[:5],
        "fortes": fortes,
        "fracos": fracos,
    }


def _classe_fonte(camada: str) -> str:
    if camada == "oficial":
        return "🟢 FATO (Oficial)"
    if camada == "forum":
        return "⚪ RUMOR (Fórum)"
    if camada == "imprensa_br":
        return "🟡 SINAL (Imprensa BR)"
    if camada in ("acervo", "busca"):
        return "🟡 SINAL (Busca/Acervo)"
    return "🟠 HIPÓTESE (Alternativa)"


# ==================== 3. COLETORES DAS FONTES ====================
def _coletar_telegram_publico(canal: str, nome: str, limit: int = 8) -> list[dict[str, str]]:
    """Lê posts recentes de canais públicos do Telegram via t.me/s/<canal> (sem login)."""
    out: list[dict[str, str]] = []
    try:
        raw = fetch_text(f"https://t.me/s/{canal}", timeout=12)
        blocos = re.findall(r'<div class="tgme_widget_message_wrap[^"]*"[^>]*>(.*?)</div>\s*</div>\s*</div>', raw, re.S | re.I)
        if not blocos:
            blocos = raw.split("tgme_widget_message_bubble")[1:]
        for b in reversed(blocos[-limit * 2 :]):
            m_txt = re.search(r'class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', b, re.S | re.I)
            m_lk = re.search(r'href="(https://t\.me/[^"]+/\d+)"', b, re.I)
            if not m_txt:
                continue
            txt = clean_html(m_txt.group(1)).strip()
            if len(txt) < 20:
                continue
            link = m_lk.group(1) if m_lk else f"https://t.me/s/{canal}"
            m_img = re.search(r"background-image:url\(['\"]?(https?://[^'\"\)]+)", b, re.I)
            out.append({
                "fonte": nome,
                "camada": "nacional",
                "titulo": txt[:170],
                "resumo": txt[:320],
                "link": link,
                "img": m_img.group(1) if m_img else "",
                "data": "",
            })
            if len(out) >= limit:
                break
    except Exception as exc:
        logger.info("Telegram público %s falhou: %s", canal, exc)
    return out


def _coletar_sensor(sensor: dict[str, Any], limit: int = 6) -> list[dict[str, str]]:
    kind = sensor["kind"]
    ref = sensor["ref"]
    nome = sensor["nome"]
    camada = sensor["camada"]
    out: list[dict[str, str]] = []
    try:
        if kind == "telegram":
            return _coletar_telegram_publico(ref, nome, limit=limit)
        url = f"https://www.youtube.com/feeds/videos.xml?channel_id={ref}" if kind == "youtube" else ref
        raw = fetch_text(url, timeout=12)
        for it in _parse_feed(raw)[:limit]:
            tit = (it.get("titulo") or "").strip()
            lk = (it.get("link") or "").strip()
            res = (it.get("resumo") or "").strip()
            if tit and lk:
                out.append({
                    "fonte": nome,
                    "camada": camada,
                    "titulo": tit[:180],
                    "resumo": res[:300],
                    "link": lk,
                    "img": (it.get("img") or "").strip(),
                    "data": (it.get("data") or "").strip(),
                })
    except Exception as exc:
        logger.info("Sensor %s falhou: %s", nome, exc)
    return out


def _buscar_google_news_mundial(termo: str, limit: int = 8) -> list[dict[str, str]]:
    """Busca Mundial estilo nucleo.js: consulta Google News RSS em PT-BR e EN-US com expansão PT/EN."""
    out: list[dict[str, str]] = []
    termos = expandir_termo_pt_en(termo)
    alvos = [
        (termos[0], "pt-BR", "BR", "BR:pt-419", "Google News BR"),
        (termos[-1], "en-US", "US", "US:en", "Google News EN"),
    ]
    for q_txt, hl, gl, ceid, rot in alvos:
        try:
            q = urllib.parse.quote_plus(q_txt)
            url = f"https://news.google.com/rss/search?q={q}&hl={hl}&gl={gl}&ceid={ceid}"
            for it in _parse_feed(fetch_text(url, timeout=12))[: max(3, limit // 2)]:
                if it.get("titulo") and it.get("link"):
                    out.append({
                        "fonte": rot,
                        "camada": "busca",
                        "titulo": it["titulo"][:180],
                        "resumo": (it.get("resumo") or "")[:260],
                        "link": it["link"],
                        "img": (it.get("img") or "").strip(),
                        "data": (it.get("data") or "").strip(),
                    })
        except Exception as exc:
            logger.info("Google News (%s) falhou: %s", rot, exc)
    return out[:limit]


def _buscar_acervo_externo(termo: str, limit: int = 6) -> list[dict[str, str]]:
    """Busca no Acervo (Archive.org + Open Library) exatamente como em servidor/acervo.js."""
    out: list[dict[str, str]] = []
    termos = expandir_termo_pt_en(termo)
    q_en = termos[-1]
    # 1) Archive.org
    try:
        params = urllib.parse.urlencode({
            "q": f'"{q_en}"',
            "fl[]": ["identifier", "title", "year", "mediatype", "description"],
            "rows": 5,
            "output": "json",
            "sort[]": "downloads desc",
        }, doseq=True)
        r = requests.get(f"https://archive.org/advancedsearch.php?{params}", headers=HEADERS, timeout=12)
        if r.status_code == 200:
            for d in ((r.json().get("response") or {}).get("docs") or [])[:4]:
                ident = d.get("identifier") or ""
                tit = str(d.get("title") or ident)[:160]
                ano = f" ({d['year']})" if d.get("year") else ""
                desc = d.get("description")
                if isinstance(desc, list):
                    desc = " ".join(str(x) for x in desc[:2])
                if ident:
                    out.append({
                        "fonte": "Archive.org (Acervo)",
                        "camada": "acervo",
                        "titulo": f"{tit}{ano}",
                        "resumo": clean_html(str(desc or ""))[:240],
                        "link": f"https://archive.org/details/{ident}",
                    })
    except Exception as exc:
        logger.info("Archive.org falhou: %s", exc)
    # 2) Open Library
    try:
        r = requests.get(
            f"https://openlibrary.org/search.json?q={urllib.parse.quote_plus(q_en)}&limit=3",
            headers=HEADERS,
            timeout=10,
        )
        if r.status_code == 200:
            for d in (r.json().get("docs") or [])[:3]:
                key = d.get("key") or ""
                tit = str(d.get("title") or "")[:160]
                ano = f" ({d['first_publish_year']})" if d.get("first_publish_year") else ""
                if key and tit:
                    out.append({
                        "fonte": "Open Library (Acervo)",
                        "camada": "acervo",
                        "titulo": f"{tit}{ano}",
                        "resumo": ", ".join((d.get("author_name") or [])[:2]),
                        "link": f"https://openlibrary.org{key}",
                    })
    except Exception as exc:
        logger.info("Open Library falhou: %s", exc)
    return out[:limit]


# ==================== 4. RADAR & BUSCA PARA O TELEGRAM ====================
def _norm_lk(link: str) -> str:
    return (link or "").strip().split("?utm_")[0].rstrip("/").lower()


def _registrar_enviados_padroes(state: dict[str, Any] | None, itens: list[dict[str, Any]]) -> None:
    if state is None or not itens:
        return
    lst = list(state.get("padroes_enviados") or [])
    vistos = {_norm_lk(x) for x in lst if x}
    for it in itens:
        lk = _norm_lk(it.get("link", ""))
        if lk and lk not in vistos:
            vistos.add(lk)
            lst.append(lk)
    state["padroes_enviados"] = lst[-MAX_PADROES_ENVIADOS:]


def _coletar_rss_br_url(url: str, limit: int = 8) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    try:
        dom = urllib.parse.urlparse(url).netloc.replace("www.", "") or "RSS BR"
        raw = fetch_text(url, timeout=6)
        for it in _parse_feed(raw)[:limit]:
            tit = (it.get("titulo") or "").strip()
            lk = (it.get("link") or "").strip()
            res = (it.get("resumo") or "").strip()
            if tit and lk:
                out.append({
                    "fonte": f"RSS BR · {dom}",
                    "camada": "imprensa_br",
                    "titulo": tit[:180],
                    "resumo": res[:280],
                    "link": lk,
                    "img": (it.get("img") or "").strip(),
                    "data": (it.get("data") or "").strip(),
                })
    except Exception:
        pass
    return out


def _coletar_lote_rss_brasil(cursor: dict[str, Any], lote_qtd: int = 12) -> list[dict[str, str]]:
    """Varre um lote rotativo dos ~744 feeds RSS brasileiros em paralelo e mantém apenas matérias com 🔴 TEM A VER."""
    urls = carregar_rss_brasil()
    if not urls:
        return []
    n = len(urls)
    r_idx = int(cursor.get("rss_idx", 0)) % n
    lote = [urls[(r_idx + i) % n] for i in range(min(lote_qtd, n))]
    cursor["rss_idx"] = (r_idx + len(lote)) % n

    filtrados: list[dict[str, str]] = []
    with ThreadPoolExecutor(max_workers=8) as ex:
        for itens in ex.map(_coletar_rss_br_url, lote):
            for it in itens:
                tag = etiquetar_padrao(it.get("titulo", ""), it.get("resumo", ""))
                if tag["vm"]:
                    filtrados.append(it)
    return filtrados


def varrer_padroes(state: dict[str, Any] | None = None, qtd: int = 5, apenas_vermelho: bool = False) -> str:
    """Varre fontes oficiais, internacionais, nacionais, fóruns, ~744 RSS BR e busca aberta com rotação contínua e zero repetição."""
    ja_env = {_norm_lk(x) for x in (state.get("padroes_enviados") or []) if x} if state is not None else set()
    cursor = state.setdefault("padroes_cursor", {"s_idx": 0, "q_idx": 0, "rss_idx": 0}) if state is not None else {"s_idx": 0, "q_idx": 0, "rss_idx": 0}

    brutos: list[dict[str, str]] = []
    # Seleciona um lote equilibrado de sensores (rotação contínua em todas as camadas)
    n_sens = len(TODOS_SENSORES)
    s_idx = int(cursor.get("s_idx", 0)) % n_sens
    lote_sensores = [TODOS_SENSORES[(s_idx + i) % n_sens] for i in range(min(8, n_sens))]
    cursor["s_idx"] = (s_idx + 8) % n_sens

    with ThreadPoolExecutor(max_workers=6) as ex:
        for itens_s in ex.map(lambda s: _coletar_sensor(s, limit=5), lote_sensores):
            brutos.extend(itens_s)

    # Varre também um lote rotativo dos ~744 RSS de notícias do Brasil (filtra só 🔴 TEM A VER para não virar ruído)
    brutos.extend(_coletar_lote_rss_brasil(cursor, lote_qtd=12))

    # Acrescenta 1 consulta aberta rotativa (Google News PT/EN) para garantir amplitude mundial
    q_idx = int(cursor.get("q_idx", 0)) % len(CONSULTAS_ABERTAS)
    rot_q, q_str = CONSULTAS_ABERTAS[q_idx]
    cursor["q_idx"] = (q_idx + 1) % len(CONSULTAS_ABERTAS)
    brutos.extend(_buscar_google_news_mundial(q_str, limit=6))

    candidatos: list[dict[str, Any]] = []
    vistos: set[str] = set()
    for it in brutos:
        lk = _norm_lk(it.get("link", ""))
        if not lk or lk in vistos or lk in ja_env:
            continue
        if _eh_promocional(f"{it.get('titulo', '')} {it.get('resumo', '')}", lk):
            continue
        vistos.add(lk)
        tag = etiquetar_padrao(it.get("titulo", ""), it.get("resumo", ""))
        if apenas_vermelho and not tag["vm"]:
            continue
        it_out = dict(it)
        it_out["vm"] = tag["vm"]
        it_out["temas"] = tag["temas"]
        it_out["termos"] = tag["termos"]
        it_out["score_vm"] = tag["fortes"] * 3 + tag["fracos"]
        it_out["classe"] = _classe_fonte(it.get("camada", ""))
        candidatos.append(it_out)

    # Prioriza 🔴 TEM A VER e maior pontuação de temas
    candidatos.sort(key=lambda x: (1 if x["vm"] else 0, x["score_vm"]), reverse=True)
    if not candidatos:
        return "" if apenas_vermelho else "⚠️ Instabilidade momentânea ao consultar as fontes de Padrões agora. Tente novamente em instantes!"

    escolhidos = candidatos[: max(1, min(qtd, 6))]
    lista = "\n".join(
        f"- [{'🔴 TEM A VER' if x['vm'] else '⚪ Radar'} | {x['classe']} | Fonte: {x['fonte']}"
        + (f" | Temas: {', '.join(x['temas'])}" if x["temas"] else "")
        + f"] {x['titulo']} — {x.get('resumo', '')[:160]} ({x['link']})"
        for x in escolhidos
    )
    resumo_ia = ask_ai(
        "Você é o analista do módulo PADRÕES & FONTES (baseado em fontes oficiais, internacionais, nacionais e fóruns). "
        "SEMPRE separe claramente FATO (fonte oficial), SINAL, HIPÓTESE e RUMOR — nunca afirme hipótese como fato.\n"
        "NUNCA use tabelas (|), NUNCA use <br>, NUNCA use ###.\n"
        "Traduza títulos em inglês para português do Brasil e entregue uma ficha enxuta para CADA item da lista:\n\n"
        "🔴/⚪ [Título traduzido em PT-BR] · [Classe: FATO / SINAL / HIPÓTESE / RUMOR]\n"
        "🏷️ Fonte: [fonte] · Tema: [tema ou Geral]\n"
        "📌 [Resumo objetivo em 2 frases simples em PT-BR, dizendo o que é fato verificável e o que é interpretação].",
        f"Itens inéditos coletados (rotação: {rot_q}):\n{lista}",
        fallback="\n\n".join(
            f"{'🔴' if x['vm'] else '⚪'} {x['titulo']}\n{x['classe']} · {x['fonte']}"
            for x in escolhidos
        ),
    )

    _registrar_enviados_padroes(state, escolhidos)
    links = "\n".join(
        f'• <a href="{esc(x["link"])}">{esc(x["titulo"][:75])}</a> <i>({esc(x["fonte"])})</i>'
        for x in escolhidos
    )
    cab = "👁️ <b>RADAR PADRÕES & FONTES</b>"
    return f"{cab}\n<i>(Oficiais · Internacionais · Nacionais · 744 RSS BR · Fóruns · Foco: {esc(rot_q)})</i>\n\n{_md_para_html_simples(resumo_ia)}\n\n🔗 <b>Fontes diretas:</b>\n{links}"


def buscar_padroes_mundial(termo: str, state: dict[str, Any] | None = None) -> str:
    """Busca Mundial (Google News PT+EN) + Acervo (Archive.org + Open Library) + sensores locais com expansão PT/EN."""
    q = (termo or "").strip()
    if not q:
        return (
            "👁️ <b>Busca Mundial & Acervo (Padrões)</b>\n"
            "Mande o assunto para pesquisar em PT + EN (Google News, Archive.org, Open Library e fontes do radar).\n"
            "Ex.: <code>/padroes identidade digital</code> ou <code>/padroes MK Ultra</code>"
        )
    termos = expandir_termo_pt_en(q)
    resultados = _buscar_google_news_mundial(q, limit=8) + _buscar_acervo_externo(q, limit=6)

    unicos: list[dict[str, Any]] = []
    vistos: set[str] = set()
    for it in resultados:
        lk = _norm_lk(it.get("link", ""))
        if not lk or lk in vistos or _eh_promocional(it.get("titulo", ""), lk):
            continue
        vistos.add(lk)
        tag = etiquetar_padrao(it.get("titulo", ""), it.get("resumo", ""))
        it_out = dict(it)
        it_out["vm"] = tag["vm"]
        it_out["temas"] = tag["temas"]
        it_out["classe"] = _classe_fonte(it.get("camada", ""))
        unicos.append(it_out)

    if not unicos:
        return f"👁️ <b>Busca Padrões · {esc(q)}</b>\nNenhum resultado encontrado agora nas fontes públicas/acervo para esse termo."

    unicos.sort(key=lambda x: (1 if x["vm"] else 0, 1 if x.get("camada") == "acervo" else 0), reverse=True)
    selecionados = unicos[:7]
    lista = "\n".join(
        f"- [{'🔴' if x['vm'] else '⚪'} {x['fonte']} | {x['classe']}] {x['titulo']} — {x.get('resumo', '')[:160]} ({x['link']})"
        for x in selecionados
    )
    analise = ask_ai(
        "Você é o pesquisador do módulo PADRÕES & ACERVO. Analise os resultados da Busca Mundial (PT+EN) e do Acervo (Archive.org/Open Library).\n"
        "NUNCA use tabelas (|), NUNCA use <br>, NUNCA use ###.\n"
        "Responda em português do Brasil em formato direto e limpo:\n"
        "1) Em 2 linhas, o panorama geral separando o que é FATO documentado do que é HIPÓTESE/interpretação.\n"
        "2) Lista com até 5 achados mais relevantes (traduzidos para PT-BR) explicando em 1-2 frases cada.",
        f"Termo buscado: {q} (expandido: {', '.join(termos)})\n\nResultados:\n{lista}",
        fallback="\n".join(f"• [{x['fonte']}] {x['titulo']}" for x in selecionados[:5]),
    )
    links = "\n".join(
        f'• <a href="{esc(x["link"])}">{esc(x["titulo"][:75])}</a> <i>({esc(x["fonte"])})</i>'
        for x in selecionados[:6]
    )
    exp_txt = f" · <i>também busquei: {esc(', '.join(termos[1:]))}</i>" if len(termos) > 1 else ""
    return (
        f"👁️ <b>BUSCA MUNDIAL & ACERVO · {esc(q)}</b>{exp_txt}\n\n"
        f"{_md_para_html_simples(analise)}\n\n"
        f"🔗 <b>Links diretos ({len(selecionados)}):</b>\n{links}"
    )


def _rotulo_card_padrao(x: dict[str, Any]) -> str:
    selo = "🔴" if x.get("vm") else "⚪"
    classe_curta = (x.get("classe") or "HIPÓTESE").split(" ", 1)[-1].split("(")[0].strip()
    tema_txt = f" · {x['temas'][0]}" if x.get("temas") else ""
    return f"{selo} {classe_curta} · {x.get('fonte', 'Padrões')}{tema_txt}"


def _coletar_candidatos_padroes(
    state: dict[str, Any] | None = None,
    apenas_vermelho: bool = False,
) -> tuple[list[dict[str, Any]], str]:
    ja_env = {_norm_lk(x) for x in (state.get("padroes_enviados") or []) if x} if state is not None else set()
    cursor = state.setdefault("padroes_cursor", {"s_idx": 0, "q_idx": 0, "rss_idx": 0}) if state is not None else {"s_idx": 0, "q_idx": 0, "rss_idx": 0}

    brutos: list[dict[str, str]] = []
    n_sens = len(TODOS_SENSORES)
    s_idx = int(cursor.get("s_idx", 0)) % n_sens
    lote_sensores = [TODOS_SENSORES[(s_idx + i) % n_sens] for i in range(min(8, n_sens))]
    cursor["s_idx"] = (s_idx + 8) % n_sens

    with ThreadPoolExecutor(max_workers=6) as ex:
        for itens_s in ex.map(lambda s: _coletar_sensor(s, limit=5), lote_sensores):
            brutos.extend(itens_s)

    brutos.extend(_coletar_lote_rss_brasil(cursor, lote_qtd=12))

    q_idx = int(cursor.get("q_idx", 0)) % len(CONSULTAS_ABERTAS)
    rot_q, q_str = CONSULTAS_ABERTAS[q_idx]
    cursor["q_idx"] = (q_idx + 1) % len(CONSULTAS_ABERTAS)
    brutos.extend(_buscar_google_news_mundial(q_str, limit=6))

    candidatos: list[dict[str, Any]] = []
    vistos: set[str] = set()
    for it in brutos:
        lk = _norm_lk(it.get("link", ""))
        if not lk or lk in vistos or lk in ja_env:
            continue
        if _eh_promocional(f"{it.get('titulo', '')} {it.get('resumo', '')}", lk):
            continue
        vistos.add(lk)
        tag = etiquetar_padrao(it.get("titulo", ""), it.get("resumo", ""))
        if apenas_vermelho and not tag["vm"]:
            continue
        it_out = dict(it)
        it_out["vm"] = tag["vm"]
        it_out["temas"] = tag["temas"]
        it_out["termos"] = tag["termos"]
        it_out["score_vm"] = tag["fortes"] * 3 + tag["fracos"]
        it_out["classe"] = _classe_fonte(it.get("camada", ""))
        candidatos.append(it_out)

    candidatos.sort(key=lambda x: (1 if x["vm"] else 0, x["score_vm"]), reverse=True)
    return candidatos, rot_q


def enviar_padroes_com_foto(
    tg,
    chat_id: str,
    ch: dict[str, Any],
    state: dict[str, Any] | None = None,
    qtd: int = 5,
    apenas_vermelho: bool = False,
) -> int:
    """Envia cada matéria inédita do Radar Padrões no mesmo estilo de card visual com FOTO de capa + botões do Vigia."""
    candidatos, _ = _coletar_candidatos_padroes(state=state, apenas_vermelho=apenas_vermelho)
    if not candidatos:
        if not apenas_vermelho:
            tg.send_message(chat_id, "⚠️ Instabilidade momentânea ao consultar as fontes de Padrões agora. Tente novamente em instantes!")
        return 0

    escolhidos = candidatos[: max(1, min(qtd, 6))]
    for x in escolhidos:
        tit_pt, lang = traduzir_pt(x["titulo"])
        tit_final = tit_pt or x["titulo"]
        enviar_card_novidade(
            tg,
            chat_id,
            ch,
            titulo_pt=tit_final,
            link=x["link"],
            site=_rotulo_card_padrao(x),
            data_txt=x.get("data", ""),
            lang=lang or "pt",
            img_url=x.get("img", ""),
        )
    _registrar_enviados_padroes(state, escolhidos)
    return len(escolhidos)


def enviar_busca_padroes_com_foto(
    tg,
    chat_id: str,
    ch: dict[str, Any],
    termo: str,
    state: dict[str, Any] | None = None,
    qtd: int = 5,
) -> int:
    """Busca Mundial (PT+EN) + Acervo (Archive.org + Open Library) e envia cada achado como card com FOTO de capa."""
    q = (termo or "").strip()
    if not q:
        tg.send_message(
            chat_id,
            "👁️ <b>Busca Mundial & Acervo (Padrões)</b>\n"
            "Mande o assunto para pesquisar em PT + EN (Google News, Archive.org, Open Library e fontes do radar).\n"
            "Ex.: <code>/padroes identidade digital</code> ou <code>/padroes MK Ultra</code>",
        )
        return 0

    resultados = _buscar_google_news_mundial(q, limit=8) + _buscar_acervo_externo(q, limit=6)
    unicos: list[dict[str, Any]] = []
    vistos: set[str] = set()
    for it in resultados:
        lk = _norm_lk(it.get("link", ""))
        if not lk or lk in vistos or _eh_promocional(it.get("titulo", ""), lk):
            continue
        vistos.add(lk)
        tag = etiquetar_padrao(it.get("titulo", ""), it.get("resumo", ""))
        it_out = dict(it)
        it_out["vm"] = tag["vm"]
        it_out["temas"] = tag["temas"]
        it_out["classe"] = _classe_fonte(it.get("camada", ""))
        unicos.append(it_out)

    if not unicos:
        tg.send_message(chat_id, f"👁️ <b>Busca Padrões · {esc(q)}</b>\nNenhum resultado encontrado agora nas fontes públicas/acervo para esse termo.")
        return 0

    unicos.sort(key=lambda x: (1 if x["vm"] else 0, 1 if x.get("camada") == "acervo" else 0), reverse=True)
    escolhidos = unicos[: max(1, min(qtd, 6))]
    for x in escolhidos:
        tit_pt, lang = traduzir_pt(x["titulo"])
        tit_final = tit_pt or x["titulo"]
        enviar_card_novidade(
            tg,
            chat_id,
            ch,
            titulo_pt=tit_final,
            link=x["link"],
            site=_rotulo_card_padrao(x),
            data_txt=x.get("data", ""),
            lang=lang or "pt",
            img_url=x.get("img", ""),
        )
    return len(escolhidos)
