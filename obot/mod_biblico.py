"""Módulo Bíblico & Prof. Bíblico do obot.jotap (Chat Limpo: Maíra, Maria Luísa, Jeff + agrupado, 100% sem chave)."""

from __future__ import annotations

import json
import random
import re
import unicodedata
from typing import Any

import requests

from obot.config import PROFESSOR_KB_FILE

_KB_CACHE: dict[str, Any] | None = None

_USFM_TO_PT: dict[str, tuple[int, str]] = {
    "GEN": (1, "Gênesis"), "EXO": (2, "Êxodo"), "LEV": (3, "Levítico"), "NUM": (4, "Números"),
    "DEU": (5, "Deuteronômio"), "JOS": (6, "Josué"), "JDG": (7, "Juízes"), "RUT": (8, "Rute"),
    "1SA": (9, "1 Samuel"), "2SA": (10, "2 Samuel"), "1KI": (11, "1 Reis"), "2KI": (12, "2 Reis"),
    "PSA": (19, "Salmos"), "PRO": (20, "Provérbios"), "ECC": (21, "Eclesiastes"),
    "ISA": (23, "Isaías"), "JER": (24, "Jeremias"), "DAN": (27, "Daniel"),
    "MAT": (40, "Mateus"), "MRK": (41, "Marcos"), "LUK": (42, "Lucas"), "JHN": (43, "João"),
    "ACT": (44, "Atos"), "ROM": (45, "Romanos"), "1CO": (46, "1 Coríntios"), "2CO": (47, "2 Coríntios"),
    "GAL": (48, "Gálatas"), "EPH": (49, "Efésios"), "PHP": (50, "Filipenses"), "COL": (51, "Colossenses"),
    "1TH": (52, "1 Tessalonicenses"), "1TI": (54, "1 Timóteo"), "2TI": (55, "2 Timóteo"),
    "HEB": (58, "Hebreus"), "JAS": (59, "Tiago"), "1PE": (60, "1 Pedro"), "1JN": (62, "1 João"),
    "REV": (66, "Apocalipse"),
}


def _norm(t: str) -> str:
    nfkd = unicodedata.normalize("NFKD", t or "")
    return "".join(c for c in nfkd if not unicodedata.combining(c)).lower()


def load_kb() -> dict[str, Any]:
    global _KB_CACHE
    if _KB_CACHE is None:
        _KB_CACHE = json.loads(PROFESSOR_KB_FILE.read_text(encoding="utf-8")) if PROFESSOR_KB_FILE.exists() else {}
    return _KB_CACHE


def _fetch_usfm(ref: str, try_live: bool = True) -> str:
    m = re.match(r"^\s*([1-3]?[A-Z]{2,3})\s+(\d+):(\d+)", (ref or "").strip().upper())
    if not m:
        return ref
    info = _USFM_TO_PT.get(m.group(1))
    if not info:
        return ref
    book_id, nome_pt = info
    cap, vers = int(m.group(2)), int(m.group(3))
    label = f"{nome_pt} {cap}:{vers}"
    if not try_live:
        return label
    try:
        r = requests.get(f"https://bolls.life/get-verse/ARA/{book_id}/{cap}/{vers}/", timeout=10)
        if r.status_code == 200:
            txt = re.sub(r"<[^>]+>", "", str((r.json() or {}).get("text", ""))).strip()
            if txt:
                return f"{label} — {txt}"
    except Exception:
        pass
    return label


def gerar_devocional(perfil: str = "jeff", tema: str = "", try_live: bool = True) -> str:
    """Gera uma aula/estudo completo do Prof. Bíblico (contexto histórico, explicação profunda, 3 lições e oração)."""
    from obot.ai_engine import ask_ai
    from obot.mod_vigia import esc

    kb = load_kb()
    busca = _norm(tema)
    p_low = _norm(perfil)
    rot = "👩 Maíra" if "maira" in p_low else ("👧 Maria Luísa" if "maria" in p_low else "👨 Jeff")
    publico = (
        "criança (linguagem carinhosa, simples e divertida, com historinha)"
        if "maria" in p_low
        else ("mulher, esposa e mãe (tom acolhedor, sabedoria e paz no lar)" if "maira" in p_low else "homem adulto, pai e líder (tom firme, prático, sabedoria e propósito)")
    )

    titulo_base = tema or "Palavra do Dia"
    vers = ""
    contexto_base = ""

    # 1. Personagem
    if busca:
        for k, val in (kb.get("personagens") or {}).items():
            if isinstance(val, list) and len(val) >= 2 and (re.search(rf"\b{_norm(k)}\b", busca) or re.search(rf"\b{_norm(val[0])}\b", busca)):
                refs = val[2] if len(val) > 2 and isinstance(val[2], list) else []
                vers = _fetch_usfm(refs[0], try_live=try_live) if refs else "Hebreus 12:1"
                titulo_base = f"Personagem Bíblico: {val[0]}"
                contexto_base = val[1]
                break

    # 2. Infantil (história)
    if not vers and "maria" in p_low and (kb.get("historias") or []):
        h = random.choice(kb["historias"])
        vers = _fetch_usfm(f"{h[1]} {h[2]}:{h[3]}", try_live=try_live)
        titulo_base = tema or h[0]
        contexto_base = f"História bíblica: {h[0]}."

    # 3. Tema
    if not vers and busca:
        for tk, tv in (kb.get("temas") or {}).items():
            if isinstance(tv, dict) and (tk in busca or any(_norm(p) in busca for p in (tv.get("p") or []))):
                refs = tv.get("r") or []
                vers = _fetch_usfm(random.choice(refs), try_live=try_live) if refs else "Salmos 23:1"
                titulo_base = tema or tk.capitalize()
                contexto_base = tv.get("d") or tv.get("c") or f"Ensino bíblico sobre {titulo_base}."
                break

    # 4. Diário geral
    if not vers:
        diarios = kb.get("diarios") or ["PSA 23:1"]
        vers = _fetch_usfm(random.choice(diarios), try_live=try_live)
        contexto_base = "Estudo bíblico diário."

    acao_kb = random.choice(kb.get("desafios") or ["Aplique este ensino em uma conversa ou atitude concreta hoje."])
    fallback_rico = (
        f"🏛️ <b>Contexto:</b> {esc(contexto_base)}\n\n"
        f"💡 <b>Ensino do Prof. Bíblico:</b> A Palavra de Deus em <i>{esc(vers.split('—')[0].strip())}</i> mostra um princípio eterno: "
        "viver com sabedoria e fé não depende das circunstâncias ao redor, mas de alinhar mente, coração e atitudes com o que Deus ensina.\n\n"
        f"✅ <b>Prática hoje:</b> {esc(acao_kb)}\n\n"
        "🙏 <b>Oração:</b> Senhor, obrigado por nos ensinar através da Tua Palavra. Dá-nos entendimento, paz e firmeza para viver isso hoje. Amém."
    )

    aula = ask_ai(
        f"Você é o Prof. Bíblico, um excelente professor da Bíblia falando para: {publico}.\n"
        "Escreva uma aula clara, envolvente e didática em português (sem cortar no meio!) exatamente com estes 4 blocos:\n"
        "🏛️ Contexto da época (2 frases explicando o cenário bíblico desse versículo)\n"
        "💡 O que o Prof. Bíblico ensina (explicação profunda e fácil de entender em 1 parágrafo)\n"
        "✅ 3 lições práticas para hoje (3 bullets curtos)\n"
        "🙏 Oração curta (2 frases).",
        f"Tema: {titulo_base}\nVersículo (ARA): {vers}\nNota base: {contexto_base}",
        fallback=fallback_rico,
    )
    if aula == fallback_rico:
        corpo = aula
    else:
        corpo = esc(aula)

    return (
        f"📚 <b>Prof. Bíblico</b> · {rot}\n"
        f"📌 <b>{esc(titulo_base)}</b>\n\n"
        f"📖 <b>Versículo:</b> {esc(vers)}\n\n"
        f"{corpo}"
    )
