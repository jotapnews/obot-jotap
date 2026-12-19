"""Vigia Global Multilíngue + Alerta de Preço/Vaga (qualquer site, RSS/Atom, Google Notícias)."""

from __future__ import annotations

import hashlib
import html as html_lib
import logging
import re
import unicodedata
import urllib.parse
from datetime import datetime
from email.utils import parsedate_to_datetime
from typing import Any

import requests

from obot.config import now_brt

logger = logging.getLogger(__name__)
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 obot.jotap/1.0"}


def norm(t: str) -> str:
    t = unicodedata.normalize("NFD", str(t or "").lower())
    return re.sub(r"[^a-z0-9 ]+", " ", "".join(c for c in t if unicodedata.category(c) != "Mn")).strip()


def esc(t: str) -> str:
    return html_lib.escape(str(t or ""))


def clean_html(raw: str) -> str:
    s = re.sub(r"<(script|style|noscript)\b.*?</\1>", " ", raw or "", flags=re.S | re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", html_lib.unescape(s)).strip()


def fetch_text(url: str, timeout: int = 20) -> str:
    r = requests.get(url, headers=HEADERS, timeout=timeout)
    r.raise_for_status()
    return r.text


def traduzir_pt(texto: str) -> tuple[str, str]:
    """Traduz automaticamente para português quando o texto vem em outro idioma (gratuito, sem chave)."""
    t = (texto or "").strip()
    if not t:
        return "", ""
    try:
        url = "https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl=pt&dt=t&q=" + urllib.parse.quote(t[:1400])
        r = requests.get(url, timeout=12)
        if r.status_code == 200:
            d = r.json()
            lang = d[2] if len(d) > 2 else ""
            if lang and not str(lang).startswith("pt"):
                pt = "".join(seg[0] for seg in d[0] if seg and seg[0])
                return pt, str(lang)
    except Exception:
        pass
    return t, "pt"


def hash_conteudo(titulo: str, resumo: str = "") -> str:
    base = f"{norm(titulo)[:120]}|{norm(resumo)[:120]}".strip("|")
    return hashlib.sha1(base.encode("utf-8")).hexdigest()[:12] if base else ""


def _parse_feed(xml_txt: str) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for bloco in re.findall(r"<(?:item|entry)\b.*?</(?:item|entry)>", xml_txt, re.S | re.I)[:25]:
        t = re.search(r"<title[^>]*>(.*?)</title>", bloco, re.S | re.I)
        lk = re.search(r"<link>([^<]+)</link>", bloco) or re.search(r"<link[^>]+rel=['\"]alternate['\"][^>]+href=['\"]([^'\"]+)", bloco)
        if not (t and lk):
            continue
        titulo = clean_html(re.sub(r"<!\[CDATA\[|\]\]>", "", t.group(1)))
        link = lk.group(1).strip()
        data_txt = ""
        d = re.search(r"<(?:pubDate|published|updated)[^>]*>([^<]+)<", bloco)
        if d:
            try:
                raw_d = d.group(1).strip()
                dt_p = parsedate_to_datetime(raw_d) if "," in raw_d else datetime.fromisoformat(raw_d.replace("Z", "+00:00"))
                data_txt = dt_p.astimezone(now_brt().tzinfo).strftime("%d/%m/%Y %Hh%M")
            except Exception:
                pass
        img_u = ""
        m_im = (
            re.search(r'<media:(?:thumbnail|content)[^>]+url=["\'](https?://[^"\']+)', bloco, re.I)
            or re.search(r'<enclosure[^>]+url=["\'](https?://[^"\']+\.(?:jpg|jpeg|png|webp)[^"\']*)', bloco, re.I)
            or re.search(r'<img[^>]+src=["\'](https?://[^"\']+\.(?:jpg|jpeg|png|webp)[^"\']*)', html_lib.unescape(bloco), re.I)
        )
        if m_im:
            img_u = m_im.group(1).strip()
        if titulo and link:
            out.append({"titulo": titulo[:180], "link": link, "data": data_txt, "img": img_u})
    return out


def _coletar_via_jina(url: str) -> list[dict[str, str]]:
    """Alternativa open-source gratuita (Jina Reader) quando o site bloqueia ou exige JS."""
    raw_md = fetch_text("https://r.jina.ai/" + url, timeout=22)
    out: list[dict[str, str]] = []
    vistos: set[str] = set()
    for tit, lk in re.findall(r"\[([^\]]{15,180})\]\((https?://[^)\s]+)\)", raw_md):
        titulo = re.sub(r"\s+", " ", tit).strip()
        if re.search(r"^(leia mais|saiba mais|ver mais|acessar|clique aqui|image|imagem)", titulo, re.I):
            continue
        if re.search(r"/privacidade|/contato|/login|/cadastro|\.(?:png|jpg|jpeg|svg|gif|webp)(?:\?|$)", lk, re.I):
            continue
        if lk in vistos:
            continue
        vistos.add(lk)
        out.append({"titulo": titulo[:180], "link": lk, "data": ""})
        if len(out) >= 20:
            break
    return out


def _coletar_via_google_news_site(url: str) -> list[dict[str, str]]:
    """Terceira alternativa gratuita: busca matérias recentes daquele domínio no Google Notícias RSS."""
    dom = urllib.parse.urlsplit(url).netloc.replace("www.", "")
    if not dom:
        return []
    q = urllib.parse.quote_plus(f"site:{dom}")
    return _parse_feed(fetch_text(f"https://news.google.com/rss/search?q={q}&hl=pt-BR&gl=BR&ceid=BR:pt-419", timeout=15))


def coletar_pagina(url: str) -> list[dict[str, str]]:
    """Coleta matérias/posts de qualquer site, canal do YouTube, feed RSS/Atom ou Google Notícias, com fallbacks automáticos."""
    sp = urllib.parse.urlsplit(url)
    if "news.google.com" in sp.netloc.lower() and sp.path.startswith("/search"):
        rss_url = urllib.parse.urlunsplit((sp.scheme, sp.netloc, "/rss" + sp.path, sp.query, ""))
        return _parse_feed(fetch_text(rss_url))
    if "youtube.com" in sp.netloc.lower() and re.search(r"/(?:@|channel/|c/)", sp.path, re.I):
        from obot.mod_youtube import coletar_canal_youtube
        vids = coletar_canal_youtube(url)
        if vids:
            return vids
        raise RuntimeError("Canal do YouTube indisponível em todas as fontes alternativas no momento")

    raw = ""
    erro_primario: Exception | None = None
    try:
        raw = fetch_text(url)
    except Exception as exc:
        erro_primario = exc

    out: list[dict[str, str]] = []
    if raw:
        if re.match(r"^\s*(?:<\?xml|<rss\b|<feed\b)", raw[:300], re.I):
            out = _parse_feed(raw)
        else:
            # Tenta descobrir feed RSS da página inicial
            if not sp.path.strip("/"):
                f = re.search(r'<link[^>]+type=["\']application/rss\+xml["\'][^>]+href=["\']([^"\']+)', raw, re.I)
                if f:
                    try:
                        feed_items = _parse_feed(fetch_text(urllib.parse.urljoin(url, f.group(1))))
                        if feed_items:
                            return feed_items
                    except Exception:
                        pass

            # Fallback HTML limpo (ignora menus fixos, transparência, login, redes sociais)
            raw_clean = re.sub(r"<(script|style|noscript)\b.*?</\1>", " ", raw, flags=re.S | re.I)
            vistos: set[str] = set()
            for href, txt in re.findall(r'<a\b[^>]*href="([^"#]+)"[^>]*>(.*?)</a>', raw_clean, re.S | re.I):
                titulo = clean_html(txt)
                if len(titulo) < 20 or re.search(r"^(leia mais|saiba mais|ver mais|acessar|clique aqui)", titulo, re.I):
                    continue
                link = urllib.parse.urljoin(url, href)
                if re.search(r"/transparencia/|/servicos/|/secretarias/|/privacidade|/contato|/login|/cadastro|/turismo/|/galeria", link, re.I):
                    continue
                if link in vistos:
                    continue
                vistos.add(link)
                out.append({"titulo": titulo[:180], "link": link, "data": ""})
                if len(out) >= 25:
                    break

    if out:
        return out

    # Alternativa 2 (open-source): Jina Reader (resolve bloqueios 403/503 e sites em JS)
    try:
        out_jina = _coletar_via_jina(url)
        if out_jina:
            return out_jina
    except Exception:
        pass

    # Alternativa 3 (gratuita): Google Notícias filtrado para o domínio do site
    try:
        out_gn = _coletar_via_google_news_site(url)
        if out_gn:
            return out_gn
    except Exception:
        pass

    if erro_primario:
        raise erro_primario
    return []


def extrair_menor_preco(url: str) -> float | None:
    """Extrai o menor valor em R$ visível na página (para alerta de queda de preço)."""
    txt = clean_html(fetch_text(url))
    vals = []
    for m in re.findall(r"R\$\s*([\d\.]+,\d{2})", txt):
        try:
            v = float(m.replace(".", "").replace(",", "."))
            if v >= 1.0:
                vals.append(v)
        except ValueError:
            pass
    return min(vals) if vals else None


def separar_filtro(alvo: str) -> tuple[str, str]:
    """Separa 'site/tema | palavra-chave' em (alvo, filtro)."""
    txt = (alvo or "").strip()
    if "|" not in txt:
        return txt, ""
    parte_alvo, _, parte_filtro = txt.partition("|")
    return parte_alvo.strip(), parte_filtro.strip()


def _bate_filtro(texto: str, filtro: str) -> bool:
    f = norm(filtro)
    if not f:
        return True
    t = norm(texto)
    return all(tok in t for tok in f.split() if tok)


def registrar_novidade_dia(ch: dict[str, Any], titulo: str, fonte: str = "") -> None:
    """Registra novidades reais de hoje para o resumo falado da Rádio obot.jotap."""
    hoje = now_brt().strftime("%Y-%m-%d")
    if ch.get("novidades_dia") != hoje:
        ch["novidades_dia"] = hoje
        ch["novidades_hoje"] = []
    item = f"{fonte}: {titulo}" if fonte else titulo
    lst = ch.setdefault("novidades_hoje", [])
    if item not in lst:
        lst.append(item[:220])
        ch["novidades_hoje"] = lst[-25:]


def url_do_alvo_vigia(alvo: str) -> str:
    """Aceita URL direta ou frase/tema (converte frase para feed RSS do Google Notícias)."""
    a, _ = separar_filtro(alvo)
    if re.match(r"^https?://", a, re.I):
        return a
    if re.match(r"^www\.[a-z0-9.-]+\.[a-z]{2,}", a, re.I):
        return "https://" + a
    q = urllib.parse.quote_plus(f"{a} when:1d")
    return f"https://news.google.com/rss/search?q={q}&hl=pt-BR&gl=BR&ceid=BR:pt-419"


def _parse_data_br(data_str: str) -> datetime | None:
    m = re.search(r"(\d{2})/(\d{2})/(20\d{2})(?:\s+(\d{1,2})h(\d{2}))?", data_str or "")
    if not m:
        return None
    try:
        return datetime(
            int(m.group(3)), int(m.group(2)), int(m.group(1)),
            int(m.group(4) or 12), int(m.group(5) or 0),
            tzinfo=now_brt().tzinfo,
        )
    except ValueError:
        return None


def card_kb_compacto(hc: str) -> dict[str, Any]:
    """Layout limpo estilo App Pago: 1 única linha enxuta com 'Ler aqui' e '⋯ Mais'."""
    return {
        "inline_keyboard": [
            [
                {"text": "📖 Ler aqui", "callback_data": f"st:sum:{hc}"},
                {"text": "🎙️ Podcast", "callback_data": f"st:pod:{hc}"},
                {"text": "⭐ Salvar", "callback_data": f"fav:add:{hc}"},
                {"text": "⋯ Mais", "callback_data": f"card:more:{hc}"},
            ]
        ]
    }


def card_kb_expandido(hc: str, is_yt: bool = False) -> dict[str, Any]:
    """Layout expandido no lugar ao clicar em '⋯ Mais'."""
    rows = [
        [
            {"text": "📖 Ler aqui", "callback_data": f"st:sum:{hc}"},
            {"text": "🎙️ Podcast", "callback_data": f"st:pod:{hc}"},
            {"text": "⭐ Salvar", "callback_data": f"fav:add:{hc}"},
            {"text": "🔼 Menos", "callback_data": f"card:less:{hc}"},
        ],
        [
            {"text": "🔎 Ponto Cego", "callback_data": f"al:blind:{hc}"},
            {"text": "⚖️ Conselho", "callback_data": f"al:counc:{hc}"},
            {"text": "📱 Post", "callback_data": f"st:post:{hc}"},
            {"text": "🎬 Reel", "callback_data": f"st:reel:{hc}"},
        ],
        [
            {"text": "👍", "callback_data": f"fb:up:{hc}"},
            {"text": "👎", "callback_data": f"fb:dn:{hc}"},
            {"text": "🎧 Ouvir", "callback_data": f"tts:{hc}"},
        ],
    ]
    if is_yt:
        rows.append([
            {"text": "✂️ Cortes", "callback_data": f"st:cut:{hc}"},
            {"text": "🎵 Áudio MP3", "callback_data": f"yt:aud:{hc}"},
            {"text": "⏩ Vídeo 1.5x", "callback_data": f"yt:spd:{hc}"},
        ])
    return {"inline_keyboard": rows}


def _descobrir_imagem_link(url: str) -> str:
    """Encontra a imagem de capa (YouTube thumb, og:image, twitter:image ou <img> principal) de qualquer link."""
    m_yt = re.search(r"(?:v=|youtu\.be/|shorts/|live/)([A-Za-z0-9_-]{11})", url or "")
    if m_yt:
        return f"https://i.ytimg.com/vi/{m_yt.group(1)}/hqdefault.jpg"
    if not re.match(r"^https?://", url or "", re.I):
        return ""
    try:
        r = requests.get(url, headers=HEADERS, timeout=8)
        if r.status_code != 200:
            return ""
        raw = r.text[:45000]
        m = (
            re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)', raw, re.I)
            or re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']', raw, re.I)
            or re.search(r'<meta[^>]+name=["\']twitter:image["\'][^>]+content=["\']([^"\']+)', raw, re.I)
            or re.search(r'<img[^>]+(?:data-src|src)=["\'](https?://[^"\']+\.(?:jpg|jpeg|png|webp)[^"\']*)', raw, re.I)
        )
        if m:
            u = urllib.parse.urljoin(url, m.group(1).strip())
            if not re.search(r"(logo|favicon|icon|avatar|pixel|blank|spinner)", u, re.I):
                return u
    except Exception:
        pass
    return ""


def enviar_card_novidade(
    tg,
    chat_id: str,
    ch: dict[str, Any],
    titulo_pt: str,
    link: str,
    site: str,
    data_txt: str = "",
    lang: str = "pt",
    nota_sinal: int | None = None,
    img_url: str = "",
) -> str:
    """Envia 1 card visual limpo com IMAGEM DE CAPA real (sendPhoto) + 1 linha de botões expansível via '⋯ Mais'."""
    hc = hash_conteudo(titulo_pt)
    nota_lang = f" <i>(traduzido de {lang})</i>" if lang and lang != "pt" else ""
    tag_sinal = f" · 🎯 <b>{nota_sinal}/10</b>" if nota_sinal is not None else ""
    msg = (
        f"🌍 <b>{esc(site)}</b>{tag_sinal}\n"
        f'🆕 <a href="{esc(link)}"><b>{esc(titulo_pt)}</b></a>{nota_lang}'
        + (f"\n🕒 {esc(data_txt)}" if data_txt else "")
    )
    ult = ch.setdefault("ultimos_textos", {})
    ult[hc] = titulo_pt
    ult[f"lk_{hc}"] = link
    if re.search(r"(?:youtube\.com/watch\?v=|youtu\.be/|youtube\.com/shorts/)", link, re.I):
        ult[f"yt_{hc}"] = link
    registrar_novidade_dia(ch, titulo_pt, site)

    kb = card_kb_compacto(hc)
    enviado_foto = False
    capa = (img_url or "").strip() or _descobrir_imagem_link(link)
    if capa and hasattr(tg, "send_photo_url"):
        res_f = tg.send_photo_url(chat_id, capa, caption=msg, reply_markup=kb)
        if res_f and res_f.get("ok"):
            enviado_foto = True
        elif hasattr(tg, "send_photo_bytes"):
            # Se o site bloqueia hotlink do Telegram, baixa com Referer e sobe os bytes direto!
            try:
                h_img = dict(HEADERS, Referer=link)
                ri = requests.get(capa, headers=h_img, timeout=10)
                if ri.status_code == 200 and len(ri.content) > 2500 and "image" in (ri.headers.get("Content-Type") or "image"):
                    res_b = tg.send_photo_bytes(chat_id, ri.content, caption=msg, reply_markup=kb)
                    enviado_foto = bool(res_b and res_b.get("ok"))
            except Exception:
                pass
    if not enviado_foto:
        tg.send_message(chat_id, msg, reply_markup=kb, disable_preview=False)
    try:
        from obot.mod_cerebro import avaliar_regras_item, memorizar_item
        memorizar_item(ch, "novidade", titulo_pt, f"{site} · {titulo_pt}", link)
        avaliar_regras_item(tg, chat_id, ch, titulo_pt, link)
    except Exception:
        pass
    return hc


def enviar_recentes_com_imagem(tg, chat_id: str, ch: dict[str, Any], alvo: str, horas: int = 24, filtro: str = "") -> tuple[int, list[str], list[str], str]:
    """Busca itens recentes (1h ou 24h) pulando já vistos e envia cada um como card com imagem (disable_preview=False)."""
    alvo_base, filtro_auto = separar_filtro(alvo)
    filtro_ef = (filtro or filtro_auto).strip()
    url = url_do_alvo_vigia(alvo_base)
    rot = "última 1 hora" if horas <= 1 else f"últimas {horas} horas"
    tag_f = f" · filtro: <i>{esc(filtro_ef)}</i>" if filtro_ef else ""
    try:
        itens = coletar_pagina(url)
    except Exception as exc:
        return 0, [], [], f"⚠️ Não consegui ler <b>{esc(alvo_base)}</b> agora ({esc(str(exc)[:80])})."

    env_urls = set(ch.get("enviados_urls") or [])
    env_hashes = set(ch.get("enviados_hashes") or [])
    agora = now_brt()
    site = urllib.parse.urlsplit(url).netloc.replace("www.", "") or alvo_base[:40]
    urls_ok: list[str] = []
    hashes_ok: list[str] = []
    enviados = 0

    for it in itens:
        if it["link"] in env_urls:
            continue
        dt_i = _parse_data_br(it.get("data", ""))
        if dt_i and (agora - dt_i).total_seconds() > horas * 3600:
            continue
        titulo_pt, lang = traduzir_pt(it["titulo"])
        if re.search(r"(por que isso aconteceu|why did this happen|unusual traffic|just a moment|cloudflare|access denied)", titulo_pt, re.I):
            continue
        if not _bate_filtro(titulo_pt, filtro_ef):
            continue
        hc = hash_conteudo(titulo_pt)
        if hc and hc in env_hashes:
            continue
        enviar_card_novidade(tg, chat_id, ch, titulo_pt, it["link"], site, it.get("data", ""), lang, img_url=it.get("img", ""))
        urls_ok.append(it["link"])
        if hc:
            hashes_ok.append(hc)
            env_hashes.add(hc)
        env_urls.add(it["link"])
        enviados += 1
        if enviados >= 5:
            break

    if enviados == 0:
        return 0, [], [], f"🌍 <b>{esc(alvo_base[:70])}</b>{tag_f} — nada novo ainda não visto nas {rot}."
    return enviados, urls_ok, hashes_ok, f"🌍 <b>{enviados} novidade(s) ({rot}) · {esc(alvo_base[:70])}</b>{tag_f} enviadas acima com imagem."


def buscar_recentes_sem_repetir(ch: dict[str, Any], alvo: str, horas: int = 24, filtro: str = "") -> tuple[str, list[str], list[str]]:
    """Busca itens recentes (1h ou 24h) pulando tudo o que já foi enviado neste chat. Devolve (mensagem, urls, hashes)."""
    alvo_base, filtro_auto = separar_filtro(alvo)
    filtro_ef = (filtro or filtro_auto).strip()
    url = url_do_alvo_vigia(alvo_base)
    try:
        itens = coletar_pagina(url)
    except Exception as exc:
        return f"⚠️ Não consegui ler <b>{esc(alvo_base)}</b> agora ({esc(str(exc)[:80])}).", [], []

    env_urls = set(ch.get("enviados_urls") or [])
    env_hashes = set(ch.get("enviados_hashes") or [])
    agora = now_brt()
    novos: list[tuple[str, str, str, str]] = []
    urls_ok: list[str] = []
    hashes_ok: list[str] = []

    for it in itens:
        if it["link"] in env_urls:
            continue
        dt_i = _parse_data_br(it.get("data", ""))
        if dt_i and (agora - dt_i).total_seconds() > horas * 3600:
            continue
        titulo_pt, lang = traduzir_pt(it["titulo"])
        if not _bate_filtro(titulo_pt, filtro_ef):
            continue
        hc = hash_conteudo(titulo_pt)
        if hc and hc in env_hashes:
            continue
        nota = f" <i>({lang}→pt)</i>" if lang and lang != "pt" else ""
        novos.append((titulo_pt, it["link"], it.get("data", ""), nota))
        registrar_novidade_dia(ch, titulo_pt, alvo_base[:40])
        urls_ok.append(it["link"])
        if hc:
            hashes_ok.append(hc)
            env_hashes.add(hc)
        env_urls.add(it["link"])
        if len(novos) >= 5:
            break

    rot = "última 1 hora" if horas <= 1 else f"últimas {horas} horas"
    tag_f = f" · filtro: <i>{esc(filtro_ef)}</i>" if filtro_ef else ""
    if not novos:
        return f"🌍 <b>{esc(alvo_base[:70])}</b>{tag_f} — nada novo ainda não visto nas {rot}.", [], []

    linhas = [f"🌍 <b>Novidades ({rot}) · {esc(alvo_base[:70])}</b>{tag_f}\n"]
    for tit, lk, dt_s, nota in novos:
        linhas.append(f'🆕 <a href="{esc(lk)}"><b>{esc(tit)}</b></a>{nota}' + (f"\n🕒 {esc(dt_s)}" if dt_s else ""))
    return "\n\n".join(linhas), urls_ok, hashes_ok


def checar_vigias_chat(tg, chat_id: str, ch: dict[str, Any]) -> int:
    """Checa sites/RSS vigiados + alertas de queda de preço deste chat. Silencioso se nada novo."""
    enviados = 0
    env_urls = set(ch.get("enviados_urls") or [])
    env_hashes = set(ch.get("enviados_hashes") or [])
    ignorar = [norm(w) for w in (ch.get("preferencias") or {}).get("ignorar") or [] if w]

    for v in ch.get("vigias") or []:
        if v.get("pausado"):
            continue
        url = v.get("url", "")
        if not url:
            continue
        filtro = (v.get("filtro") or "").strip()
        try:
            itens = coletar_pagina(url)
        except Exception as exc:
            logger.warning("Vigia falhou em %s: %s", url, exc)
            continue
        vistos = set(v.get("vistos") or [])
        if not v.get("iniciado"):
            v["vistos"] = [it["link"] for it in itens][-1000:]
            v["iniciado"] = True
            continue
        novos = [it for it in itens if it["link"] not in vistos and it["link"] not in env_urls]
        agora = now_brt()
        for it in novos[:4]:
            dt_i = _parse_data_br(it.get("data", ""))
            if dt_i and (agora - dt_i).total_seconds() > 48 * 3600:
                continue
            titulo_pt, lang = traduzir_pt(it["titulo"])
            if re.search(r"(por que isso aconteceu|why did this happen|unusual traffic|just a moment|cloudflare|access denied)", titulo_pt, re.I):
                continue
            if not _bate_filtro(titulo_pt, filtro):
                continue
            if any(w and w in norm(titulo_pt) for w in ignorar):
                continue
            hc = hash_conteudo(titulo_pt)
            if hc and hc in env_hashes:
                continue
            site = urllib.parse.urlsplit(url).netloc.replace("www.", "")
            nota_s: int | None = None
            if ch.get("filtro_sinal"):
                from obot.mod_alpha import avaliar_nota_sinal
                gostou = (ch.get("preferencias") or {}).get("gostou") or []
                nota_s = avaliar_nota_sinal(titulo_pt, gostou, ignorar)
                if nota_s < 7:
                    # Baixo sinal: guarda silenciosamente pro resumo/Rádio do dia sem interromper!
                    registrar_novidade_dia(ch, titulo_pt, site)
                    env_urls.add(it["link"])
                    if hc:
                        env_hashes.add(hc)
                    continue
            enviar_card_novidade(tg, chat_id, ch, titulo_pt, it["link"], site, it.get("data", ""), lang, nota_sinal=nota_s, img_url=it.get("img", ""))
            env_urls.add(it["link"])
            if hc:
                env_hashes.add(hc)
            enviados += 1
        v["vistos"] = list(dict.fromkeys(list(vistos) + [it["link"] for it in itens]))[-1000:]

    # Alertas de queda de preço
    for al in ch.get("alertas_preco") or []:
        if not al.get("ativo", True):
            continue
        try:
            atual = extrair_menor_preco(al["url"])
        except Exception:
            continue
        if atual is not None:
            if not al.get("preco_inicial"):
                al["preco_inicial"] = atual
            if atual <= float(al["alvo"]) and atual != al.get("ultimo_aviso"):
                al["ultimo_aviso"] = atual
                ini_p = float(al.get("preco_inicial") or atual)
                pct = ((ini_p - atual) / ini_p * 100.0) if ini_p > atual else 0.0
                pct_txt = f" (<b>-{pct:.0f}%</b> em relação a R$ {ini_p:,.2f})" if pct >= 1 else ""
                tg.send_message(
                    chat_id,
                    f"🏷️ <b>ALERTA DE PREÇO BAIXOU!</b>\n"
                    f"💰 Agora por <b>R$ {atual:,.2f}</b>{pct_txt}\n"
                    f"🎯 Sua meta: R$ {al['alvo']:,.2f}\n"
                    f"🔗 {esc(al['url'])}",
                )
                enviados += 1

    ch["enviados_urls"] = list(env_urls)[-2000:]
    ch["enviados_hashes"] = list(env_hashes)[-2000:]
    return enviados
