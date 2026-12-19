"""Configuração central e gerenciamento de estado por grupo do obot.jotap."""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

load_dotenv()

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
STATE_FILE = DATA_DIR / "state.json"
PROFESSOR_KB_FILE = DATA_DIR / "professor_biblico.json"
TMP_DIR = ROOT_DIR / "tmp_files"

TIMEZONE = ZoneInfo("America/Sao_Paulo")

TELEGRAM_TOKEN = (os.getenv("TELEGRAM_TOKEN") or "").strip()
OWNER_ID = int((os.getenv("OWNER_ID") or "551453458").strip() or "551453458")

GEMINI_API_KEY = (os.getenv("GEMINI_API_KEY") or "").strip()
GEMINI_MODEL = (os.getenv("GEMINI_MODEL") or "gemini-2.5-flash").strip() or "gemini-2.5-flash"
GROQ_API_KEY = (os.getenv("GROQ_API_KEY") or "").strip()
GROQ_MODEL = (os.getenv("GROQ_MODEL") or "openai/gpt-oss-120b").strip() or "openai/gpt-oss-120b"
OPENROUTER_API_KEY = (os.getenv("OPENROUTER_API_KEY") or "").strip()
OPENROUTER_MODEL = (os.getenv("OPENROUTER_MODEL") or "meta-llama/llama-3.3-70b-instruct:free").strip() or "meta-llama/llama-3.3-70b-instruct:free"
META_TOKEN = (os.getenv("META_TOKEN") or "").strip()

ALL_MODULES: dict[str, str] = {
    "vigia": "🌍 Vigia Global (sites, RSS, YouTube, preços)",
    "sherlock": "🕵️ Sherlock Universal (pente fino e investigação)",
    "youtube": "🎥 YouTube & Áudios (resumo/transcrição)",
    "checar": "🛡️ Checador de Boatos & Notícias",
    "biblico": "📖 Prof. Bíblico (estudos e devocionais)",
    "padroes": "👁️ Padrões & Fontes (Radar + Busca Mundial)",
}

ESTILOS: list[str] = ["direto", "explicativo", "jornalistico"]


def now_brt() -> datetime:
    return datetime.now(TIMEZONE)


def load_state(path: Path | None = None) -> dict[str, Any]:
    p = path or STATE_FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    return {
        "last_update_id": 0,
        "chats": {},
        "dossie": {},
        "menu_ids": {},
    }


def save_state(state: dict[str, Any], path: Path | None = None) -> None:
    p = path or STATE_FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def get_chat_cfg(state: dict[str, Any], chat_id: str, title: str = "") -> dict[str, Any]:
    chats = state.setdefault("chats", {})
    ch = chats.setdefault(
        str(chat_id),
        {
            "autorizado": False,
            "titulo": title or str(chat_id),
            "modules": ["vigia", "sherlock", "youtube", "checar"],
            "estilo": "explicativo",
            "silencio": {"ativo": True, "inicio": 22, "fim": 7},
            "vigias": [],
            "alertas_preco": [],
            "enviados_urls": [],
            "enviados_hashes": [],
            "preferencias": {"gostou": [], "ignorar": []},
            "biblico": {"clean_chat": True, "packs": ["maira", "marialuisa", "jeff", "noite_mae", "noite_casal"]},
            "aguardando": {},
            "ultimos_textos": {},
        },
    )
    if title:
        ch["titulo"] = title
    return ch


def em_silencio(ch: dict[str, Any], dt: datetime | None = None) -> bool:
    sil = ch.get("silencio") or {}
    if not sil.get("ativo"):
        return False
    h = (dt or now_brt()).hour
    ini = int(sil.get("inicio", 22))
    fim = int(sil.get("fim", 7))
    if ini > fim:
        return h >= ini or h < fim
    return ini <= h < fim
