"""Roteador central do obot.jotap: /ativar por grupo, /painel, menu dinâmico, 👍/👎, PDF/Áudio/YouTube/Sites."""

from __future__ import annotations

import hashlib
import logging
import re
from typing import Any

from obot.ai_engine import ask_ai, ask_vision
from obot.audio_engine import gerar_audio_tts, transcrever_e_resumir_audio
from obot.config import ALL_MODULES, OWNER_ID, TMP_DIR, em_silencio, get_chat_cfg, now_brt
from obot.mod_biblico import gerar_devocional
from obot.mod_checar import checar_assunto
from obot.mod_sherlock import consultar_dossie, extrair_texto_pdf, pente_fino_texto, pente_fino_url
from obot.mod_vigia import (
    buscar_recentes_sem_repetir,
    checar_vigias_chat,
    enviar_recentes_com_imagem,
    esc,
    hash_conteudo,
    norm,
    separar_filtro,
    url_do_alvo_vigia,
)
from obot.mod_youtube import baixar_audio_youtube, baixar_video_acelerado, extrair_video_id, resumir_youtube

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

    pausado = bool(ch.get("pausado"))
    btn_pausa = {"text": "▶️ Retomar", "callback_data": "vg:pause:all"} if pausado else {"text": "⏸ Pausar", "callback_data": "vg:pause:all"}
    rows.append([
        {"text": "📻 Rádio Áudio", "callback_data": "act:radio"},
        btn_pausa,
        {"text": "⚙️ Config", "callback_data": "cfg:menu"},
    ])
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
    for k in list(ult)[:-30]:
        ult.pop(k, None)
    return h


def _audio_btn(h: str) -> dict[str, Any]:
    return {"inline_keyboard": [[{"text": "🎧 Ouvir em áudio", "callback_data": f"tts:{h}"}]]}


def _result_btns(ch: dict[str, Any], h: str, alvo_vigiar: str = "") -> dict[str, Any]:
    row = [{"text": "🎧 Ouvir em áudio", "callback_data": f"tts:{h}"}]
    alvo = (alvo_vigiar or "").strip()
    if alvo and "vigia" in (ch.get("modules") or []):
        h_vg = _save_last_text(ch, alvo)
        row.append({"text": "👀 Vigiar isso", "callback_data": f"vg:add:{h_vg}"})
    rows = [row]
    if alvo and extrair_video_id(alvo):
        h_yt = _save_last_text(ch, alvo)
        ch.setdefault("ultimos_textos", {})[f"yt_{h_yt}"] = alvo
        rows.append([
            {"text": "🎵 Áudio MP3", "callback_data": f"yt:aud:{h_yt}"},
            {"text": "⏩ Vídeo 1.5x", "callback_data": f"yt:spd:{h_yt}"},
        ])
    return {"inline_keyboard": rows}


def _vigias_list_ui(ch: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
    vs = ch.get("vigias") or []
    if not vs:
        return "📋 Você ainda não está vigiando nada neste chat. Toque em <b>🌍 Vigiar</b> para adicionar.", None
    pausado_all = bool(ch.get("pausado"))
    status_all = "⏸ <b>PAUSADO</b>" if pausado_all else "🟢 ativo (a cada ~4 min)"
    linhas = [f"📋 <b>Vigiando neste chat ({status_all}):</b>"]
    btn_pause_all = {"text": "▶️ Retomar todos", "callback_data": "vg:pause:all"} if pausado_all else {"text": "⏸ Pausar todos", "callback_data": "vg:pause:all"}
    rows: list[list[dict[str, str]]] = [
        [
            {"text": "🔄 Atualizar agora", "callback_data": "vg:now:all"},
            btn_pause_all,
            {"text": "🛑 Parar todos", "callback_data": "vg:del:all"},
        ]
    ]
    for i, v in enumerate(vs[:12]):
        lbl = v.get("label") or v.get("url") or ""
        flt = (v.get("filtro") or "").strip()
        extra = f" <i>(filtro: {esc(flt)})</i>" if flt else ""
        tag_p = " <b>[⏸ pausado]</b>" if v.get("pausado") else ""
        linhas.append(f"{i + 1}. {esc(lbl)}{extra}{tag_p}")
        btn_p = {"text": f"▶️ #{i + 1}", "callback_data": f"vg:tog:{i}"} if v.get("pausado") else {"text": f"⏸ #{i + 1}", "callback_data": f"vg:tog:{i}"}
        rows.append([
            {"text": f"⏱ 1h (#{i + 1})", "callback_data": f"vg:chk:1:{i}"},
            {"text": f"⏱ 24h (#{i + 1})", "callback_data": f"vg:chk:24:{i}"},
            btn_p,
            {"text": f"🛑 #{i + 1}", "callback_data": f"vg:del:{i}"},
        ])
    linhas.append("\nUse <b>⏸ Pausar</b> para silenciar temporariamente ou <b>🛑 Parar</b> para remover.")
    return "\n".join(linhas), {"inline_keyboard": rows}


def _send_vigias_list(tg, chat_id: str, ch: dict[str, Any], edit_msg_id: int | None = None) -> None:
    txt, kb = _vigias_list_ui(ch)
    if edit_msg_id and hasattr(tg, "edit_message"):
        tg.edit_message(chat_id, edit_msg_id, txt, reply_markup=kb)
    else:
        tg.send_message(chat_id, txt, reply_markup=kb)


def _ativar_vigia(tg, chat_id: str, ch: dict[str, Any], alvo_raw: str) -> None:
    alvo_base, filtro = separar_filtro(alvo_raw)
    if not alvo_base:
        tg.send_message(chat_id, "🌍 Mande um link (site, RSS, YouTube) ou uma frase/tema.\n💡 Dica: use <code>| palavra</code> para filtrar só o que interessa.")
        return
    url_real = url_do_alvo_vigia(alvo_base)
    h_ref = _save_last_text(ch, alvo_raw.strip())
    kb_vg = {
        "inline_keyboard": [
            [
                {"text": "⏱ Última 1h (só novos)", "callback_data": f"vg:rec:1:{h_ref}"},
                {"text": "⏱ Últimas 24h (só novos)", "callback_data": f"vg:rec:24:{h_ref}"},
            ]
        ]
    }
    chave_nova = (url_real.rstrip("/").lower(), norm(filtro))
    if any((v.get("url", "").rstrip("/").lower(), norm(v.get("filtro", ""))) == chave_nova for v in ch["vigias"]):
        tg.send_message(
            chat_id,
            f"👀 Já estou vigiando <b>{esc(alvo_raw.strip())}</b> neste grupo.\n"
            "Quer conferir o que saiu agora (sem repetir o que você já viu)?",
            reply_markup=kb_vg,
        )
        return
    qtd_rec, u_ok, h_ok, msg_rec = enviar_recentes_com_imagem(tg, chat_id, ch, alvo_base, horas=24, filtro=filtro)
    ch["enviados_urls"] = list(dict.fromkeys((ch.get("enviados_urls") or []) + u_ok))[-2000:]
    ch["enviados_hashes"] = list(dict.fromkeys((ch.get("enviados_hashes") or []) + h_ok))[-2000:]
    ch["vigias"].append({"label": alvo_base, "url": url_real, "filtro": filtro, "iniciado": True, "vistos": u_ok})
    tag_f = f"\n🎯 Filtro ativo: <b>{esc(filtro)}</b>" if filtro else ""
    tg.send_message(
        chat_id,
        f"🌍 Comecei a vigiar: <b>{esc(alvo_base)}</b>{tag_f}\n"
        "Daqui para frente só aviso o que for <b>novo</b> (sempre com imagem quando disponível).\n\n"
        + msg_rec,
        reply_markup=kb_vg,
    )


def _enviar_radio_diario(tg, chat_id: str, ch: dict[str, Any]) -> None:
    hoje = now_brt().strftime("%Y-%m-%d")
    novs = ch.get("novidades_hoje") if ch.get("novidades_dia") == hoje else []
    if not novs:
        tg.send_message(
            chat_id,
            "📻 <b>Rádio obot.jotap</b>\nAinda não entrou nenhuma novidade hoje neste chat.\n"
            "Adicione sites ou temas em <b>🌍 Vigiar</b> que eu monto o resumo falado do dia!",
        )
        return
    lista_txt = "\n".join(f"- {n}" for n in novs[:15])
    roteiro = ask_ai(
        f"Faça um boletim falado de rádio em português do Brasil (máx. 120 palavras, tom jornalístico natural e direto, "
        f"sem emojis e sem markdown) resumindo as novidades de hoje ({hoje}):\n{lista_txt}",
        max_tokens=320,
    )
    if not roteiro:
        roteiro = f"Boletim da Rádio obot jotap com as principais novidades de hoje. " + ". ".join(novs[:8]) + "."
    mp3 = gerar_audio_tts(roteiro)
    if mp3:
        try:
            tg.send_voice(chat_id, mp3, caption=f"📻 Rádio obot.jotap · Resumo de hoje ({len(novs)} novidades)")
        finally:
            mp3.unlink(missing_ok=True)
    else:
        tg.send_message(chat_id, f"📻 <b>Rádio obot.jotap · Resumo de hoje</b>\n\n{esc(roteiro)}")


def handle_update(tg, state: dict[str, Any], upd: dict[str, Any]) -> None:
    cb = upd.get("callback_query")
    msg = upd.get("message")
    if cb:
        cb_msg = cb.get("message") or {}
        chat = cb_msg.get("chat", {})
        chat_id = str(chat.get("id", ""))
        msg_id = cb_msg.get("message_id")
        uid = int(cb.get("from", {}).get("id", 0))
        ch = get_chat_cfg(state, chat_id, chat.get("title") or chat.get("first_name") or "")
        if uid == OWNER_ID and not ch["autorizado"]:
            ch["autorizado"] = True
        if not ch["autorizado"]:
            return
        _handle_callback(tg, state, ch, chat_id, uid, cb["id"], cb.get("data", ""), msg_id=msg_id)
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
                tg.send_message(chat_id, resp, reply_markup=_result_btns(ch, h))
            finally:
                dest.unlink(missing_ok=True)
        return

    # 1b. Foto/Print encaminhado -> Sherlock Visão (leitura e análise de print/documento)
    photos = msg.get("photo")
    if photos and "sherlock" in mods:
        tg.send_message(chat_id, "🖼️ Recebi a imagem! Fazendo o pente fino do Sherlock…", touch_menu=False)
        best = photos[-1]
        dest = TMP_DIR / f"img_{best['file_unique_id']}.jpg"
        if tg.download_file(best["file_id"], dest):
            try:
                cap = (msg.get("caption") or "").strip()
                extra_cap = f"\nPergunta/contexto do usuário: {cap}" if cap else ""
                analise = ask_vision(
                    dest.read_bytes(),
                    "Você é o detetive Sherlock. Leia todo o texto desta imagem/print e explique em português claro e direto:\n"
                    "1) O que a imagem mostra\n"
                    "2) Valores, datas, nomes ou números importantes\n"
                    "3) Pontos de atenção ou algo fora do comum (se houver)." + extra_cap,
                )
                resp = f"🕵️ <b>SHERLOCK · Leitura de Imagem</b>\n\n{esc(analise)}"
                h = _save_last_text(ch, resp)
                tg.send_message(chat_id, resp, reply_markup=_result_btns(ch, h))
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

    if cmd in ("/pausar", "/pausar_vigias"):
        ch["pausado"] = True
        tg.send_message(chat_id, "⏸ <b>Alertas pausados</b> neste chat. Seus vigias continuam salvos — toque em <b>▶️ Retomar</b> quando quiser voltar.")
        return

    if cmd in ("/retomar", "/continuar", "/despausar"):
        ch["pausado"] = False
        tg.send_message(chat_id, "▶️ <b>Alertas retomados!</b> Volto a avisar quando sair novidade.")
        return

    if cmd in ("/parar", "/parar_todos", "/parar_vigias"):
        qtd = len(ch.get("vigias") or [])
        ch["vigias"] = []
        ch["pausado"] = False
        tg.send_message(chat_id, f"🛑 <b>Pronto!</b> Removi todos os vigias deste chat ({qtd} removido(s)).")
        return

    if cmd == "/radio":
        _enviar_radio_diario(tg, chat_id, ch)
        return

    if cmd == "/vigiar" or acao == "vigiar":
        alvo = (resto if cmd == "/vigiar" else texto).strip()
        _ativar_vigia(tg, chat_id, ch, alvo)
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
        tg.send_message(chat_id, resp, reply_markup=_result_btns(ch, h, alvo_vigiar=alvo_q))
        return

    if cmd == "/youtube" or acao == "youtube" or (extrair_video_id(texto) and "youtube" in mods):
        alvo_u = (resto if cmd == "/youtube" else texto).strip()
        resp = resumir_youtube(alvo_u)
        h = _save_last_text(ch, resp)
        tg.send_message(chat_id, resp, reply_markup=_result_btns(ch, h, alvo_vigiar=alvo_u))
        return

    if cmd == "/sherlock" or acao == "sherlock" or (re.match(r"^https?://\S+$", texto, re.I) and "sherlock" in mods):
        alvo_u = (resto if cmd == "/sherlock" else texto).strip()
        resp = pente_fino_url(alvo_u, state)
        h = _save_last_text(ch, resp)
        tg.send_message(chat_id, resp, reply_markup=_result_btns(ch, h, alvo_vigiar=alvo_u))
        return

    if privado and not cmd and "checar" in mods:
        resp = checar_assunto(texto)
        h = _save_last_text(ch, resp)
        tg.send_message(chat_id, resp, reply_markup=_result_btns(ch, h, alvo_vigiar=texto))
        return


def _handle_callback(
    tg,
    state: dict[str, Any],
    ch: dict[str, Any],
    chat_id: str,
    uid: int,
    cb_id: str,
    data: str,
    msg_id: int | None = None,
) -> None:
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
        if msg_id and hasattr(tg, "edit_message"):
            tg.edit_message(chat_id, msg_id, txt, reply_markup=kb)
        else:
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
        if msg_id and hasattr(tg, "edit_message"):
            tg.edit_message(chat_id, msg_id, txt, reply_markup=kb)
        else:
            tg.send_message(chat_id, txt, reply_markup=kb)
        return
    if data == "vg:list":
        tg.answer_callback(cb_id)
        _send_vigias_list(tg, chat_id, ch)
        return
    if data == "vg:now:all":
        tg.answer_callback(cb_id, "🔄 Conferindo todos os vigias agora…")
        qtd = checar_vigias_chat(tg, chat_id, ch)
        if qtd == 0:
            tg.send_message(chat_id, "✅ Conferi todos os seus vigias agora — nada novo ainda não visto.")
        return
    if data.startswith("vg:chk:"):
        try:
            _, _, hs_str, idx_str = data.split(":", 3)
            v = (ch.get("vigias") or [])[int(idx_str)]
        except Exception:
            tg.answer_callback(cb_id, "Vigia não encontrado.")
            return
        tg.answer_callback(cb_id, f"⏱ Buscando novidades ({hs_str}h)…")
        alvo_v = v.get("label") or v.get("url") or ""
        qtd_rec, u_ok, h_ok, msg_rec = enviar_recentes_com_imagem(tg, chat_id, ch, alvo_v, horas=int(hs_str), filtro=v.get("filtro", ""))
        ch["enviados_urls"] = list(dict.fromkeys((ch.get("enviados_urls") or []) + u_ok))[-2000:]
        ch["enviados_hashes"] = list(dict.fromkeys((ch.get("enviados_hashes") or []) + h_ok))[-2000:]
        if qtd_rec == 0:
            tg.send_message(chat_id, msg_rec)
        return
    if data == "vg:pause:all":
        ch["pausado"] = not bool(ch.get("pausado"))
        eh_menu = bool(msg_id and hasattr(tg, "menu_ids") and tg.menu_ids.get(chat_id) == msg_id)
        if ch["pausado"]:
            tg.answer_callback(cb_id, "⏸ Alertas pausados!")
            if msg_id and not eh_menu:
                _send_vigias_list(tg, chat_id, ch, edit_msg_id=msg_id)
            else:
                tg.send_message(chat_id, "⏸ <b>Alertas pausados</b> neste chat. Seus vigias continuam salvos — toque em <b>▶️ Retomar</b> quando quiser voltar.")
        else:
            tg.answer_callback(cb_id, "▶️ Alertas retomados!")
            if msg_id and not eh_menu:
                _send_vigias_list(tg, chat_id, ch, edit_msg_id=msg_id)
            else:
                tg.send_message(chat_id, "▶️ <b>Alertas retomados!</b> Volto a avisar assim que sair novidade.")
        return
    if data.startswith("vg:tog:"):
        try:
            idx = int(data.split(":", 2)[2])
            v = (ch.get("vigias") or [])[idx]
            v["pausado"] = not bool(v.get("pausado"))
            tg.answer_callback(cb_id, "⏸ Pausado!" if v["pausado"] else "▶️ Retomado!")
        except Exception:
            tg.answer_callback(cb_id, "Vigia não encontrado.")
        _send_vigias_list(tg, chat_id, ch, edit_msg_id=msg_id)
        return
    if data == "vg:del:all":
        qtd = len(ch.get("vigias") or [])
        ch["vigias"] = []
        ch["pausado"] = False
        tg.answer_callback(cb_id, f"🛑 Removi todos ({qtd})")
        _send_vigias_list(tg, chat_id, ch, edit_msg_id=msg_id)
        return
    if data.startswith("vg:del:"):
        try:
            idx = int(data.split(":", 2)[2])
            rem = ch.get("vigias", []).pop(idx)
            tg.answer_callback(cb_id, f"🛑 Parei: {(rem.get('label') or rem.get('url') or '')[:30]}")
        except Exception:
            tg.answer_callback(cb_id, "Já tinha sido removido.")
        _send_vigias_list(tg, chat_id, ch, edit_msg_id=msg_id)
        return
    if data.startswith("vg:add:"):
        h_vg = data.split(":", 2)[2]
        alvo = (ch.get("ultimos_textos") or {}).get(h_vg, "")
        if not alvo:
            tg.answer_callback(cb_id, "Link expirado, mande em 🌍 Vigiar.")
            return
        tg.answer_callback(cb_id, "👀 Adicionando aos vigias…")
        _ativar_vigia(tg, chat_id, ch, alvo)
        return
    if data.startswith("vg:rec:"):
        _, _, hs_str, h_ref = data.split(":", 3)
        alvo = (ch.get("ultimos_textos") or {}).get(h_ref, "")
        tg.answer_callback(cb_id, "Buscando novidades…")
        if alvo:
            qtd_rec, u_ok, h_ok, msg_rec = enviar_recentes_com_imagem(tg, chat_id, ch, alvo, horas=int(hs_str))
            ch["enviados_urls"] = list(dict.fromkeys((ch.get("enviados_urls") or []) + u_ok))[-2000:]
            ch["enviados_hashes"] = list(dict.fromkeys((ch.get("enviados_hashes") or []) + h_ok))[-2000:]
            if qtd_rec == 0:
                tg.send_message(chat_id, msg_rec)
        return
    if data.startswith("act:"):
        op = data.split(":", 1)[1]
        if op == "radio":
            tg.answer_callback(cb_id, "📻 Preparando Rádio obot.jotap…")
            _enviar_radio_diario(tg, chat_id, ch)
            return
        tg.answer_callback(cb_id)
        if op == "biblico":
            resp = gerar_devocional(perfil="jeff")
            h = _save_last_text(ch, resp)
            tg.send_message(chat_id, resp, reply_markup=_audio_btn(h))
            return
        ch.setdefault("aguardando", {})[str(uid)] = op
        perguntas = {
            "checar": "🛡️ O que você quer checar? Pode escrever normal, como numa conversa.",
            "vigiar": "🌍 Mande o link (site, RSS, YouTube) ou uma frase/tema.\n💡 Opcional: filtre com <code>| palavra</code> (ex.: <code>https://site.com | promoção</code>).",
            "sherlock": "🕵️ Mande um link, encaminhe um PDF ou envie um print/foto para o pente fino.",
            "dossie": "🗂️ Qual nome ou empresa você quer consultar no Dossiê?",
            "youtube": "🎥 Cole o link do vídeo do YouTube para eu resumir com minutagem.",
        }
        tg.send_message(chat_id, perguntas.get(op, "Mande sua mensagem:"), reply_markup={"force_reply": True})
        return
    if data.startswith("yt:"):
        _, acao_yt, hc = data.split(":", 2)
        url_yt = (ch.get("ultimos_textos") or {}).get(f"yt_{hc}") or ""
        if not url_yt:
            tg.answer_callback(cb_id, "Link expirado, mande o link do vídeo novamente.")
            return
        if acao_yt == "sum":
            tg.answer_callback(cb_id, "📝 Resumindo vídeo…")
            resp = resumir_youtube(url_yt)
            h = _save_last_text(ch, resp)
            tg.send_message(chat_id, resp, reply_markup=_result_btns(ch, h, alvo_vigiar=url_yt))
            return
        if acao_yt == "aud":
            tg.answer_callback(cb_id, "🎵 Extraindo áudio do vídeo…")
            tg.send_message(chat_id, "🎵 Extraindo áudio do YouTube… aguarde alguns segundos.", touch_menu=False)
            arq, tit, erro = baixar_audio_youtube(url_yt)
            if arq:
                try:
                    tg.send_audio(
                        chat_id,
                        arq,
                        title=tit,
                        performer="YouTube · obot.jotap",
                        caption=f"🎵 <b>{esc(tit)}</b>\n💡 No player do Telegram dá para ouvir em <b>1.5x / 2x</b> e salvar no PC!",
                    )
                finally:
                    arq.unlink(missing_ok=True)
            else:
                # Fallback automático: gera resumo em áudio se o YouTube bloquear download na nuvem
                resp = resumir_youtube(url_yt)
                h = _save_last_text(ch, resp)
                tg.send_message(
                    chat_id,
                    f"⚠️ YouTube bloqueou o download direto do áudio na nuvem agora ({esc(erro[:80])}).\n"
                    f"Mas já puxei o <b>resumo completo</b> pra você:\n\n{resp}",
                    reply_markup=_audio_btn(h),
                )
            return
        if acao_yt == "spd":
            tg.answer_callback(cb_id, "⏩ Gerando vídeo acelerado 1.5x…")
            tg.send_message(chat_id, "⏩ Baixando e acelerando o vídeo para <b>1.5x</b>… aguarde.", touch_menu=False)
            mp4, tit, erro = baixar_video_acelerado(url_yt, vel=1.5)
            if mp4:
                try:
                    tg.send_video(
                        chat_id,
                        mp4,
                        caption=f"⏩ <b>{esc(tit)}</b> (acelerado 1.5x · vídeo + áudio)",
                    )
                finally:
                    mp4.unlink(missing_ok=True)
            else:
                # Fallback automático: tenta enviar só o áudio MP3 (que tem controle 1.5x/2x nativo no Telegram)
                arq, tit_a, erro_a = baixar_audio_youtube(url_yt)
                if arq:
                    try:
                        tg.send_audio(
                            chat_id,
                            arq,
                            title=tit_a or tit,
                            performer="YouTube · obot.jotap",
                            caption=f"ℹ️ {esc(erro)}\n🎵 Enviei o <b>áudio completo</b> — toque em <b>1.5x / 2x</b> direto no player do Telegram!",
                        )
                    finally:
                        arq.unlink(missing_ok=True)
                else:
                    tg.send_message(
                        chat_id,
                        f"⚠️ Não foi possível baixar o vídeo agora ({esc(erro or erro_a)}).\n"
                        f'▶️ <a href="{esc(url_yt)}">Abrir no player do YouTube</a>',
                    )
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
        if not ch.get("autorizado") or ch.get("pausado") or em_silencio(ch):
            continue
        if "vigia" in (ch.get("modules") or []):
            total += checar_vigias_chat(tg, cid, ch)
    return total
