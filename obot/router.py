"""Roteador central do obot.jotap: /ativar por grupo, /painel, menu dinâmico, 👍/👎, PDF/Áudio/YouTube/Sites."""

from __future__ import annotations

import hashlib
import logging
import re
from typing import Any

from obot.audio_engine import gerar_audio_tts, transcrever_e_resumir_audio
from obot.config import ALL_MODULES, OWNER_ID, TMP_DIR, em_silencio, get_chat_cfg
from obot.mod_biblico import gerar_devocional
from obot.mod_checar import checar_assunto
from obot.mod_sherlock import consultar_dossie, extrair_texto_pdf, pente_fino_texto, pente_fino_url
from obot.mod_vigia import buscar_recentes_sem_repetir, checar_vigias_chat, esc, hash_conteudo, norm, url_do_alvo_vigia
from obot.mod_youtube import extrair_video_id, resumir_youtube

logger = logging.getLogger(__name__)


def build_dynamic_menu(state: dict[str, Any], chat_id: str) -> dict[str, Any]:
    """Monta menu enxuto no rodapé contendo apenas os módulos ligados naquele grupo."""
    ch = (state.get("chats") or {}).get(str(chat_id)) or {}
    mods = set(ch.get("modules") or [])
    rows: list[list[dict[str, str]]] = []
    row1 = []
    if "checar" in mods:
        row1.append({"text": "🛡️ Checar", "callback_data": "act:checar"})
    if "vigia" in mods:
        row1.append({"text": "🌍 Vigiar", "callback_data": "act:vigiar"})
        row1.append({"text": "📋 Meus vigias", "callback_data": "vg:list"})
    if row1:
        rows.append(row1)

    row2 = []
    if "sherlock" in mods:
        row2.append({"text": "🕵️ Pente Fino", "callback_data": "act:sherlock"})
        row2.append({"text": "🗂️ Dossiê", "callback_data": "act:dossie"})
    if row2:
        rows.append(row2)

    row3 = []
    if "youtube" in mods:
        row3.append({"text": "🎥 YouTube", "callback_data": "act:youtube"})
    if "biblico" in mods:
        row3.append({"text": "📖 Prof. Bíblico", "callback_data": "act:biblico"})
    if row3:
        rows.append(row3)

    rows.append([{"text": "⚙️ Configurar grupo", "callback_data": "cfg:menu"}])
    return {"inline_keyboard": rows}


def _config_menu_ui(ch: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    mods = set(ch.get("modules") or [])
    sil = ch.get("silencio") or {}
    sil_on = bool(sil.get("ativo", True))
    rows = []
    for k, label in ALL_MODULES.items():
        mark = "✅" if k in mods else "⬜"
        rows.append([{"text": f"{mark} {label}", "callback_data": f"cfg:mod:{k}"}])
    rows.append([{"text": f"🌙 Silêncio 22h–07h: {'LIGADO' if sil_on else 'DESLIGADO'}", "callback_data": "cfg:sil"}])
    txt = (
        f"⚙️ <b>Configuração · {esc(ch.get('titulo', 'Grupo'))}</b>\n"
        "Escolha quais módulos do <b>obot.jotap</b> ficam ativos neste chat:"
    )
    return txt, {"inline_keyboard": rows}


def _save_last_text(ch: dict[str, Any], texto: str) -> str:
    h = hashlib.sha1((texto or "")[:200].encode("utf-8")).hexdigest()[:8]
    ult = ch.setdefault("ultimos_textos", {})
    ult[h] = texto[:2600]
    for k in list(ult)[:-20]:
        ult.pop(k, None)
    return h


def _audio_btn(h: str) -> dict[str, Any]:
    return {"inline_keyboard": [[{"text": "🎧 Ouvir em áudio", "callback_data": f"tts:{h}"}]]}


def _send_vigias_list(tg, chat_id: str, ch: dict[str, Any]) -> None:
    vs = ch.get("vigias") or []
    if not vs:
        tg.send_message(chat_id, "📋 Você ainda não está vigiando nada neste chat. Toque em <b>🌍 Vigiar</b> para adicionar.")
        return
    linhas = ["📋 <b>Vigiando neste chat:</b>"]
    rows = []
    for i, v in enumerate(vs):
        lbl = v.get("label") or v.get("url") or ""
        linhas.append(f"{i + 1}. {esc(lbl)}")
        rows.append([{"text": f"🛑 Parar {i + 1}: {lbl[:28]}", "callback_data": f"vg:del:{i}"}])
    linhas.append("\nToque em <b>🛑 Parar</b> para remover algum.")
    tg.send_message(chat_id, "\n".join(linhas), reply_markup={"inline_keyboard": rows[:15]})


def handle_update(tg, state: dict[str, Any], upd: dict[str, Any]) -> None:
    cb = upd.get("callback_query")
    msg = upd.get("message")
    if cb:
        chat = cb.get("message", {}).get("chat", {})
        chat_id = str(chat.get("id", ""))
        uid = int(cb.get("from", {}).get("id", 0))
        ch = get_chat_cfg(state, chat_id, chat.get("title") or chat.get("first_name") or "")
        if uid == OWNER_ID and not ch["autorizado"]:
            ch["autorizado"] = True
        if not ch["autorizado"]:
            return
        _handle_callback(tg, state, ch, chat_id, uid, cb["id"], cb.get("data", ""))
        return

    if not msg:
        return
    chat = msg.get("chat", {})
    chat_id = str(chat.get("id", ""))
    uid = int(msg.get("from", {}).get("id", 0))
    privado = chat.get("type") == "private"
    ch = get_chat_cfg(state, chat_id, chat.get("title") or chat.get("first_name") or "")

    if uid == OWNER_ID and not ch["autorizado"]:
        ch["autorizado"] = True
        txt, kb = _config_menu_ui(ch)
        tg.send_message(chat_id, f"✅ <b>obot.jotap</b> ativado aqui!\n\n{txt}", reply_markup=kb)

    if not ch["autorizado"]:
        return

    mods = set(ch.get("modules") or [])

    # 1. PDF encaminhado -> Sherlock Pente Fino automático
    doc = msg.get("document")
    if doc and "sherlock" in mods and (doc.get("file_name") or "").lower().endswith(".pdf"):
        tg.send_message(chat_id, "📄 Recebi o PDF! Fazendo o pente fino do Sherlock…", touch_menu=False)
        dest = TMP_DIR / f"doc_{doc['file_unique_id']}.pdf"
        if tg.download_file(doc["file_id"], dest):
            try:
                txt_pdf = extrair_texto_pdf(dest)
                resp = pente_fino_texto(txt_pdf, doc.get("file_name", "PDF"), state)
                h = _save_last_text(ch, resp)
                tg.send_message(chat_id, resp, reply_markup=_audio_btn(h))
            finally:
                dest.unlink(missing_ok=True)
        return

    # 2. Áudio/Voz encaminhado -> Transcrição + 3 bullets curtos
    voice = msg.get("voice") or msg.get("audio")
    if voice and "youtube" in mods:
        tg.send_message(chat_id, "🎙️ Recebi o áudio! Transcrevendo e resumindo…", touch_menu=False)
        dest = TMP_DIR / f"aud_{voice['file_unique_id']}.ogg"
        if tg.download_file(voice["file_id"], dest):
            try:
                resp = transcrever_e_resumir_audio(dest)
                tg.send_message(chat_id, resp)
            finally:
                dest.unlink(missing_ok=True)
        return

    texto = (msg.get("text") or "").strip()
    if not texto:
        return

    raw_cmd, _, resto = texto.partition(" ")
    cmd = raw_cmd.split("@")[0].lower() if raw_cmd.startswith("/") else ""
    acao = ch.get("aguardando", {}).pop(str(uid), None)

    if cmd in ("/start", "/ativar", "/config", "/menu"):
        txt, kb = _config_menu_ui(ch)
        tg.send_message(chat_id, txt, reply_markup=kb)
        return

    if cmd == "/painel" and uid == OWNER_ID:
        linhas = ["🎛️ <b>Painel Central · obot.jotap</b>\n"]
        for cid, c in (state.get("chats") or {}).items():
            ms = ", ".join(c.get("modules") or [])
            linhas.append(f"• <b>{esc(c.get('titulo', cid))}</b> ({cid}) — módulos: <i>{esc(ms)}</i> · vigias: {len(c.get('vigias') or [])}")
        tg.send_message(chat_id, "\n".join(linhas))
        return

    if cmd in ("/vigias", "/lista"):
        _send_vigias_list(tg, chat_id, ch)
        return

    if cmd == "/vigiar" or acao == "vigiar":
        alvo = (resto if cmd == "/vigiar" else texto).strip()
        if not alvo:
            tg.send_message(chat_id, "🌍 Mande um link (site, RSS, YouTube) ou uma frase/tema para vigiar.")
            return
        url_real = url_do_alvo_vigia(alvo)
        h_ref = _save_last_text(ch, alvo)
        kb_vg = {
            "inline_keyboard": [
                [
                    {"text": "⏱ Última 1h (só novos)", "callback_data": f"vg:rec:1:{h_ref}"},
                    {"text": "⏱ Últimas 24h (só novos)", "callback_data": f"vg:rec:24:{h_ref}"},
                ]
            ]
        }
        if any(v.get("url", "").rstrip("/").lower() == url_real.rstrip("/").lower() for v in ch["vigias"]):
            tg.send_message(
                chat_id,
                f"👀 Já estou vigiando <b>{esc(alvo)}</b> neste grupo.\n"
                "Quer conferir o que saiu agora (sem repetir o que você já viu)?",
                reply_markup=kb_vg,
            )
            return
        msg_rec, u_ok, h_ok = buscar_recentes_sem_repetir(ch, alvo, horas=24)
        ch["enviados_urls"] = list(dict.fromkeys((ch.get("enviados_urls") or []) + u_ok))[-2000:]
        ch["enviados_hashes"] = list(dict.fromkeys((ch.get("enviados_hashes") or []) + h_ok))[-2000:]
        ch["vigias"].append({"label": alvo, "url": url_real, "iniciado": True, "vistos": u_ok})
        tg.send_message(
            chat_id,
            f"🌍 Comecei a vigiar: <b>{esc(alvo)}</b>\n"
            "Daqui para frente só aviso o que for <b>novo</b> (nunca repito o que já foi enviado).\n\n"
            + msg_rec,
            reply_markup=kb_vg,
        )
        return

    if cmd == "/preco":
        partes = resto.split()
        if len(partes) < 2 or not re.match(r"^https?://", partes[0], re.I):
            tg.send_message(chat_id, "🏷️ Use: <code>/preco https://link-do-produto 199.90</code>")
            return
        try:
            alvo_v = float(partes[1].replace("R$", "").replace(".", "").replace(",", "."))
        except ValueError:
            tg.send_message(chat_id, "🏷️ Valor inválido. Exemplo: <code>/preco https://site.com/produto 199,90</code>")
            return
        ch.setdefault("alertas_preco", []).append({"url": partes[0], "alvo": alvo_v, "ativo": True})
        tg.send_message(chat_id, f"🏷️ Alerta criado! Aviso aqui assim que baixar para <b>R$ {alvo_v:,.2f}</b> ou menos.")
        return

    if cmd == "/dossie" or acao == "dossie":
        termo = (resto if cmd == "/dossie" else texto).strip()
        tg.send_message(chat_id, consultar_dossie(state, termo) if termo else "🗂️ Use: <code>/dossie nome ou empresa</code>")
        return

    if cmd == "/biblico" or acao == "biblico":
        arg = (resto if cmd == "/biblico" else texto).strip()
        perfil = "marialuisa" if "maria" in arg.lower() else ("maira" if "maira" in arg.lower() or "maíra" in arg.lower() else "jeff")
        tema = re.sub(r"\b(jeff|ma[ií]ra|maria\s*lu[ií]sa)\b", "", arg, flags=re.I).strip()
        resp = gerar_devocional(perfil=perfil, tema=tema)
        h = _save_last_text(ch, resp)
        tg.send_message(chat_id, resp, reply_markup=_audio_btn(h))
        return

    if cmd == "/checar" or acao == "checar":
        alvo_q = (resto if cmd == "/checar" else texto).strip()
        resp = pente_fino_url(alvo_q, state) if re.match(r"^https?://\S+$", alvo_q, re.I) else checar_assunto(alvo_q)
        h = _save_last_text(ch, resp)
        tg.send_message(chat_id, resp, reply_markup=_audio_btn(h))
        return

    if cmd == "/youtube" or acao == "youtube" or (extrair_video_id(texto) and "youtube" in mods):
        alvo_u = (resto if cmd == "/youtube" else texto).strip()
        resp = resumir_youtube(alvo_u)
        h = _save_last_text(ch, resp)
        tg.send_message(chat_id, resp, reply_markup=_audio_btn(h))
        return

    if cmd == "/sherlock" or acao == "sherlock" or (re.match(r"^https?://\S+$", texto, re.I) and "sherlock" in mods):
        alvo_u = (resto if cmd == "/sherlock" else texto).strip()
        resp = pente_fino_url(alvo_u, state)
        h = _save_last_text(ch, resp)
        tg.send_message(chat_id, resp, reply_markup=_audio_btn(h))
        return

    if privado and not cmd and "checar" in mods:
        resp = checar_assunto(texto)
        h = _save_last_text(ch, resp)
        tg.send_message(chat_id, resp, reply_markup=_audio_btn(h))
        return


def _handle_callback(tg, state: dict[str, Any], ch: dict[str, Any], chat_id: str, uid: int, cb_id: str, data: str) -> None:
    if data == "cfg:menu":
        tg.answer_callback(cb_id)
        txt, kb = _config_menu_ui(ch)
        tg.send_message(chat_id, txt, reply_markup=kb)
        return
    if data == "cfg:sil":
        sil = ch.setdefault("silencio", {"ativo": True, "inicio": 22, "fim": 7})
        sil["ativo"] = not bool(sil.get("ativo", True))
        tg.answer_callback(cb_id, "🌙 Silêncio atualizado!")
        txt, kb = _config_menu_ui(ch)
        tg.send_message(chat_id, txt, reply_markup=kb)
        return
    if data.startswith("cfg:mod:"):
        mod = data.split(":", 2)[2]
        mods = list(ch.get("modules") or [])
        if mod in mods:
            mods.remove(mod)
            tg.answer_callback(cb_id, f"⬜ {mod} desligado")
        else:
            mods.append(mod)
            tg.answer_callback(cb_id, f"✅ {mod} ligado")
        ch["modules"] = mods
        txt, kb = _config_menu_ui(ch)
        tg.send_message(chat_id, txt, reply_markup=kb)
        return
    if data == "vg:list":
        tg.answer_callback(cb_id)
        _send_vigias_list(tg, chat_id, ch)
        return
    if data.startswith("vg:del:"):
        try:
            idx = int(data.split(":", 2)[2])
            rem = ch.get("vigias", []).pop(idx)
            tg.answer_callback(cb_id, f"🛑 Parei: {(rem.get('label') or rem.get('url') or '')[:30]}")
        except Exception:
            tg.answer_callback(cb_id, "Já tinha sido removido.")
        _send_vigias_list(tg, chat_id, ch)
        return
    if data.startswith("vg:rec:"):
        _, _, hs_str, h_ref = data.split(":", 3)
        alvo = (ch.get("ultimos_textos") or {}).get(h_ref, "")
        tg.answer_callback(cb_id, "Buscando novidades…")
        if alvo:
            msg_rec, u_ok, h_ok = buscar_recentes_sem_repetir(ch, alvo, horas=int(hs_str))
            ch["enviados_urls"] = list(dict.fromkeys((ch.get("enviados_urls") or []) + u_ok))[-2000:]
            ch["enviados_hashes"] = list(dict.fromkeys((ch.get("enviados_hashes") or []) + h_ok))[-2000:]
            tg.send_message(chat_id, msg_rec)
        return
    if data.startswith("act:"):
        op = data.split(":", 1)[1]
        tg.answer_callback(cb_id)
        if op == "biblico":
            resp = gerar_devocional(perfil="jeff")
            h = _save_last_text(ch, resp)
            tg.send_message(chat_id, resp, reply_markup=_audio_btn(h))
            return
        ch.setdefault("aguardando", {})[str(uid)] = op
        perguntas = {
            "checar": "🛡️ O que você quer checar? Pode escrever normal, como numa conversa.",
            "vigiar": "🌍 Mande o link do site, RSS ou Google Notícias que quer vigiar.",
            "sherlock": "🕵️ Mande o link de qualquer página/PDF (ou encaminhe um arquivo PDF) para o pente fino.",
            "dossie": "🗂️ Qual nome ou empresa você quer consultar no Dossiê?",
            "youtube": "🎥 Cole o link do vídeo do YouTube para eu resumir com minutagem.",
        }
        tg.send_message(chat_id, perguntas.get(op, "Mande sua mensagem:"), reply_markup={"force_reply": True})
        return
    if data.startswith("tts:"):
        h = data.split(":", 1)[1]
        txt = (ch.get("ultimos_textos") or {}).get(h)
        if not txt:
            tg.answer_callback(cb_id, "Texto expirado, peça novamente.")
            return
        tg.answer_callback(cb_id, "🎧 Gerando áudio…")
        mp3 = gerar_audio_tts(txt)
        if mp3:
            try:
                tg.send_voice(chat_id, mp3, caption="🎧 Áudio gerado pelo obot.jotap")
            finally:
                mp3.unlink(missing_ok=True)
        return
    if data.startswith("fb:"):
        _, tipo, h = data.split(":", 2)
        txt = (ch.get("ultimos_textos") or {}).get(h, "")
        prefs = ch.setdefault("preferencias", {"gostou": [], "ignorar": []})
        pal = [w for w in norm(txt).split() if len(w) >= 5][:2]
        if tipo == "up":
            prefs["gostou"] = list(dict.fromkeys((prefs.get("gostou") or []) + pal))[-50:]
            tg.answer_callback(cb_id, "👍 Anotado! Vou priorizar assuntos parecidos.")
        else:
            prefs["ignorar"] = list(dict.fromkeys((prefs.get("ignorar") or []) + pal))[-50:]
            tg.answer_callback(cb_id, "👎 Anotado! Vou evitar mandar assuntos parecidos.")
        return
    tg.answer_callback(cb_id)


def run_periodic_checks(tg, state: dict[str, Any]) -> int:
    total = 0
    for cid, ch in (state.get("chats") or {}).items():
        if not ch.get("autorizado") or em_silencio(ch):
            continue
        if "vigia" in (ch.get("modules") or []):
            total += checar_vigias_chat(tg, cid, ch)
    return total
