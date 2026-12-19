"""Roteador central do obot.jotap: /ativar por grupo, /painel, menu dinâmico, 👍/👎, PDF/Áudio/YouTube/Sites."""

from __future__ import annotations

import hashlib
import logging
import re
from typing import Any

from obot.ai_engine import ask_ai, ask_vision
from obot.audio_engine import gerar_audio_tts, transcrever_e_resumir_audio
from obot.config import ALL_MODULES, OWNER_ID, TMP_DIR, em_silencio, get_chat_cfg, now_brt
from obot.mod_alpha import cacar_novidade_opensource, conselho_3_especialistas, detector_ponto_cego, gerar_alpha_radar
from obot.mod_biblico import gerar_devocional
from obot.mod_padroes import buscar_padroes_mundial, enviar_busca_padroes_com_foto, enviar_padroes_com_foto, varrer_padroes
from obot.mod_cerebro import (
    adicionar_diff,
    adicionar_regra,
    checar_diffs_chat,
    consultar_cerebro,
    listar_favoritos,
    memorizar_item,
    salvar_favorito,
)
from obot.mod_checar import checar_assunto
from obot.mod_sherlock import consultar_dossie, extrair_texto_pdf, pente_fino_texto, pente_fino_url
from obot.mod_studio import (
    TOM_INSTRUCOES,
    comparar_links,
    cortes_youtube,
    extrair_pagina_completa,
    extrair_texto_docx,
    gerar_podcast_2_vozes,
    gerar_post_pronto,
    gerar_reel_vertical,
    instrucao_tom,
    investigar_profundo,
    radar_tema,
    resumir_link_3_pontos,
    traduzir_explicar,
)
from obot.mod_vigia import (
    buscar_recentes_sem_repetir,
    card_kb_compacto,
    card_kb_expandido,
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

TOM_ORDEM = ["direto", "sherlock", "criador", "familia"]
RADIO_OPCOES = [[], [8], [8, 19], [19]]


def build_dynamic_menu(state: dict[str, Any], chat_id: str) -> dict[str, Any]:
    """Monta menu enxuto no rodapé contendo apenas os módulos ligados naquele grupo."""
    ch = (state.get("chats") or {}).get(str(chat_id)) or {}
    mods = set(ch.get("modules") or [])
    rows: list[list[dict[str, str]]] = []
    row1 = []
    if "vigia" in mods:
        row1.append({"text": "🌍 Vigiar", "callback_data": "act:vigiar"})
        row1.append({"text": "📋 Meus vigias", "callback_data": "vg:list"})
    if "checar" in mods or "sherlock" in mods:
        row1.append({"text": "🕵️ Investigar", "callback_data": "act:investigar"})
    if row1:
        rows.append(row1)

    row2 = []
    row2.append({"text": "🔎 Vasculhar", "callback_data": "act:vasculhar"})
    row2.append({"text": "🔥 Alpha Gringo", "callback_data": "act:alpha"})
    row2.append({"text": "⚖️ Conselho", "callback_data": "act:conselho"})
    rows.append(row2)

    row3 = []
    if "youtube" in mods:
        row3.append({"text": "🎥 YouTube", "callback_data": "act:youtube"})
    row3.append({"text": "🎙️ Podcast", "callback_data": "act:podcast"})
    row3.append({"text": "⭐ Salvos", "callback_data": "fav:list"})
    if "biblico" in mods and len(row3) < 3:
        row3.append({"text": "📖 Bíblico", "callback_data": "act:biblico"})
    rows.append(row3)

    if "padroes" in mods:
        rows.append([
            {"text": "👁️ Radar Padrões", "callback_data": "act:padroes"},
            {"text": "🔍 Buscar Padrões", "callback_data": "act:padroes_busca"},
        ])

    pausado = bool(ch.get("pausado"))
    btn_pausa = {"text": "▶️ Retomar", "callback_data": "vg:pause:all"} if pausado else {"text": "⏸ Pausar", "callback_data": "vg:pause:all"}
    rows.append([
        {"text": "📻 Rádio", "callback_data": "act:radio"},
        btn_pausa,
        {"text": "⚙️ Config", "callback_data": "cfg:menu"},
    ])
    return {"inline_keyboard": rows}


def _config_menu_ui(ch: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    mods = set(ch.get("modules") or [])
    sil = ch.get("silencio") or {}
    sil_on = bool(sil.get("ativo", True))
    tom = ch.get("tom") or "direto"
    rad = ch.get("radio_horas") or []
    rad_txt = " e ".join(f"{h:02d}h" for h in rad) if rad else "DESLIGADA"
    rows = []
    for k, label in ALL_MODULES.items():
        mark = "✅" if k in mods else "⬜"
        rows.append([{"text": f"{mark} {label}", "callback_data": f"cfg:mod:{k}"}])
    sinal_on = bool(ch.get("filtro_sinal", False))
    cac_on = bool(ch.get("cacador_gh_1h", True))
    pad_auto_on = bool(ch.get("padroes_auto", True))
    rows.append([{"text": f"🔎 Caçador GitHub (1h): {'LIGADO' if cac_on else 'DESLIGADO'}", "callback_data": "cfg:cacador"}])
    if "padroes" in mods:
        rows.append([{"text": f"👁️ Alerta Padrões (2h): {'LIGADO' if pad_auto_on else 'DESLIGADO'}", "callback_data": "cfg:padroes_auto"}])
    rows.append([{"text": f"🎯 Filtro de Sinal (nota ≥7): {'LIGADO' if sinal_on else 'DESLIGADO'}", "callback_data": "cfg:sinal"}])
    rows.append([{"text": f"🧠 Tom do grupo: {tom.upper()}", "callback_data": "cfg:tom"}])
    rows.append([{"text": f"📻 Rádio automática: {rad_txt}", "callback_data": "cfg:radio"}])
    rows.append([{"text": f"🌙 Silêncio 22h–07h: {'LIGADO' if sil_on else 'DESLIGADO'}", "callback_data": "cfg:sil"}])
    txt = (
        f"⚙️ <b>Configuração · {esc(ch.get('titulo', 'Grupo'))}</b>\n"
        "Personalize módulos, tom das respostas, Rádio automática e silêncio:"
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
            {"text": "🔄 Atualizar", "callback_data": "vg:now:all"},
            btn_pause_all,
            {"text": "🗑️ Excluir todos", "callback_data": "vg:del:all"},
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
            {"text": f"🗑️ #{i + 1}", "callback_data": f"vg:del:{i}"},
        ])
    linhas.append("\nUse <b>⏸ Pausar</b> para silenciar temporariamente ou <b>🗑️ Excluir</b> para apagar da lista.")
    return "\n".join(linhas), {"inline_keyboard": rows}


def _clear_temp(tg, chat_id: str, ch: dict[str, Any], *slots: str) -> None:
    """Apaga mensagens temporárias anteriores (prompts, listas, status, config) para manter o chat limpo."""
    ui = ch.setdefault("ui_msg_ids", {})
    for s in slots:
        mid = ui.pop(s, None)
        if mid and hasattr(tg, "delete_message"):
            try:
                tg.delete_message(chat_id, int(mid))
            except Exception:
                pass


def _send_temp(tg, chat_id: str, ch: dict[str, Any], slot: str, text: str, **kw) -> dict[str, Any]:
    """Apaga a versão anterior daquele slot e envia a nova (renovando no lugar certo sem acumular)."""
    _clear_temp(tg, chat_id, ch, slot)
    res = tg.send_message(chat_id, text, **kw)
    if res and res.get("ok") and (res.get("result") or {}).get("message_id"):
        ch.setdefault("ui_msg_ids", {})[slot] = res["result"]["message_id"]
    return res


def _send_vigias_list(tg, chat_id: str, ch: dict[str, Any], edit_msg_id: int | None = None) -> None:
    txt, kb = _vigias_list_ui(ch)
    if edit_msg_id and hasattr(tg, "edit_message"):
        tg.edit_message(chat_id, edit_msg_id, txt, reply_markup=kb)
    else:
        _send_temp(tg, chat_id, ch, "vigias", txt, reply_markup=kb)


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


def _oferecer_opcoes_conteudo(tg, chat_id: str, ch: dict[str, Any], titulo: str, texto: str, link: str = "", origem: str = "arquivo") -> None:
    """Salva o conteúdo extraído (PDF, Word, TXT, MP3 ou Link) e pergunta com botões o que fazer."""
    h = _save_last_text(ch, texto[:6000] if texto else titulo)
    ult = ch.setdefault("ultimos_textos", {})
    ult[f"tit_{h}"] = titulo[:140]
    if link:
        ult[f"lk_{h}"] = link
    memorizar_item(ch, origem, titulo, texto[:600], link)
    rows = [
        [
            {"text": "✨ Resumir", "callback_data": f"st:sumtxt:{h}"},
            {"text": "🕵️ Pente Fino", "callback_data": f"st:pente:{h}"},
            {"text": "🎧 Leitura em Áudio", "callback_data": f"tts:{h}"},
        ],
        [
            {"text": "🎙️ Podcast 2 Vozes", "callback_data": f"st:pod:{h}"},
            {"text": "🎬 Reel 9:16", "callback_data": f"st:reel:{h}"},
            {"text": "📱 Post Pronto", "callback_data": f"st:post:{h}"},
        ],
        [
            {"text": "🌐 Traduzir/Explicar", "callback_data": f"st:trad:{h}"},
            {"text": "⭐ Salvar", "callback_data": f"fav:add:{h}"},
        ],
    ]
    if link and extrair_video_id(link):
        ult[f"yt_{h}"] = link
        rows.append([
            {"text": "✂️ Cortes", "callback_data": f"st:cut:{h}"},
            {"text": "🎵 Áudio MP3", "callback_data": f"yt:aud:{h}"},
            {"text": "⏩ Vídeo 1.5x", "callback_data": f"yt:spd:{h}"},
        ])
    _send_temp(
        tg,
        chat_id,
        ch,
        "opcoes",
        f"📥 <b>Recebi:</b> {esc(titulo[:120])}\n"
        f"<i>({len(texto)} caracteres prontos para análise)</i>\n\n"
        "O que você quer que eu faça agora? 👇\n"
        "<i>(Você pode tocar em vários botões ou responder por cima fazendo perguntas!)</i>",
        reply_markup={"inline_keyboard": rows},
    )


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

    # 1. Arquivo encaminhado (PDF, Word .docx, TXT/MD) -> extrai e pergunta o que fazer!
    doc = msg.get("document")
    if doc:
        fname = (doc.get("file_name") or "arquivo").strip()
        ext = fname.lower().rsplit(".", 1)[-1] if "." in fname else ""
        if ext in ("pdf", "docx", "txt", "md"):
            tg.send_message(chat_id, f"📄 Recebi <b>{esc(fname)}</b>! Lendo conteúdo…", touch_menu=False)
            dest = TMP_DIR / f"doc_{doc['file_unique_id']}.{ext}"
            if tg.download_file(doc["file_id"], dest):
                try:
                    if ext == "pdf":
                        txt_doc = extrair_texto_pdf(dest)
                    elif ext == "docx":
                        txt_doc = extrair_texto_docx(dest)
                    else:
                        txt_doc = dest.read_text(encoding="utf-8", errors="ignore")
                    if not txt_doc.strip():
                        tg.send_message(chat_id, f"⚠️ Não consegui extrair texto de <b>{esc(fname)}</b> (pode ser imagem escaneada).")
                    else:
                        _oferecer_opcoes_conteudo(tg, chat_id, ch, fname, txt_doc, origem=ext)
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

    # 2. Áudio/Voz encaminhado -> Transcrição + Voz→Ação inteligente + Segundo Cérebro
    voice = msg.get("voice") or msg.get("audio")
    if voice and "youtube" in mods:
        tg.send_message(chat_id, "🎙️ Recebi o áudio! Ouvindo e processando…", touch_menu=False)
        dest = TMP_DIR / f"aud_{voice['file_unique_id']}.ogg"
        if tg.download_file(voice["file_id"], dest):
            try:
                resp = transcrever_e_resumir_audio(dest)
                memorizar_item(ch, "audio", "Áudio transcrito", resp)
                # Se for MP3/áudio maior (>15s ou arquivo de áudio), oferece também Podcast/Resumo/Post/Leitura
                if msg.get("audio") or int(voice.get("duration") or 0) >= 15:
                    nome_a = (voice.get("file_name") or voice.get("title") or "Áudio enviado").strip()
                    _oferecer_opcoes_conteudo(tg, chat_id, ch, nome_a, resp, origem="audio")
                else:
                    tg.send_message(chat_id, resp)
                # Detecta comando falado (Voz -> Ação)
                m_trans = re.search(r"Transcrição:\s*(.+)", resp, re.S | re.I)
                falado = (m_trans.group(1).strip() if m_trans else "").splitlines()[0].strip()
                nf = norm(falado)
                if nf.startswith(("investiga", "pesquisa a fundo")):
                    tema_v = re.sub(r"^(?:investiga\w*|pesquisa a fundo)\s+(?:sobre\s+)?", "", falado, flags=re.I).strip()
                    if tema_v:
                        msg_inv, pdf_p = investigar_profundo(tema_v, ch)
                        tg.send_message(chat_id, msg_inv)
                        if pdf_p and hasattr(tg, "send_document"):
                            try:
                                tg.send_document(chat_id, pdf_p, caption=f"📄 Dossiê PDF · {tema_v}")
                            finally:
                                pdf_p.unlink(missing_ok=True)
                elif nf.startswith(("radar ", "o que esta bombando")):
                    tema_v = re.sub(r"^(?:radar|o que esta bombando(?:\s+sobre)?)\s*", "", falado, flags=re.I).strip()
                    if tema_v:
                        tg.send_message(chat_id, radar_tema(tema_v, ch))
                elif nf.startswith(("vigia", "monitora")):
                    alvo_v = re.sub(r"^(?:vigia\w*|monitora\w*)\s+", "", falado, flags=re.I).strip()
                    if alvo_v:
                        _ativar_vigia(tg, chat_id, ch, alvo_v)
                elif nf.startswith(("checa", "verifica")):
                    q_v = re.sub(r"^(?:checa\w*|verifica\w*)\s+", "", falado, flags=re.I).strip()
                    if q_v:
                        tg.send_message(chat_id, checar_assunto(q_v))
            finally:
                dest.unlink(missing_ok=True)
        return

    texto = (msg.get("text") or "").strip()
    if not texto:
        return

    raw_cmd, _, resto = texto.partition(" ")
    cmd = raw_cmd.split("@")[0].lower() if raw_cmd.startswith("/") else ""
    acao = ch.get("aguardando", {}).pop(str(uid), None)
    if acao:
        _clear_temp(tg, chat_id, ch, "prompt", "status")

    # Reply Inteligente: responder por cima de qualquer mensagem do bot para perguntar/explicar
    rep = msg.get("reply_to_message")
    if rep and not cmd and not acao and (rep.get("from") or {}).get("is_bot"):
        ctx_rep = (rep.get("text") or rep.get("caption") or "").strip()
        if ctx_rep:
            resp_ctx = ask_ai(
                f"O usuário respondeu (Reply) em cima de uma mensagem anterior sua. {instrucao_tom(ch)}\n"
                "Responda à pergunta dele em português do Brasil usando o contexto da mensagem original.",
                f"MENSAGEM ORIGINAL:\n{ctx_rep[:3500]}\n\nPERGUNTA DO USUÁRIO:\n{texto}",
                fallback="Não consegui processar agora, tente reformular.",
            )
            h = _save_last_text(ch, resp_ctx)
            tg.send_message(chat_id, f"💬 {esc(resp_ctx)}", reply_markup=_audio_btn(h))
            return

    if cmd in ("/start", "/ativar", "/config", "/menu"):
        txt, kb = _config_menu_ui(ch)
        _send_temp(tg, chat_id, ch, "config", txt, reply_markup=kb)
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

    if cmd == "/investigar" or acao == "investigar":
        tema_i = (resto if cmd == "/investigar" else texto).strip()
        if not tema_i:
            tg.send_message(chat_id, "🕵️ Use: <code>/investigar assunto ou pessoa</code>")
            return
        tg.send_message(chat_id, f"🕵️ Iniciando <b>Deep Research</b> sobre <i>{esc(tema_i)}</i>… cruzando múltiplas fontes.", touch_menu=False)
        msg_inv, pdf_p = investigar_profundo(tema_i, ch)
        h = _save_last_text(ch, msg_inv)
        memorizar_item(ch, "deep_research", tema_i, msg_inv)
        tg.send_message(chat_id, msg_inv, reply_markup=_result_btns(ch, h, alvo_vigiar=tema_i))
        if pdf_p and hasattr(tg, "send_document"):
            try:
                tg.send_document(chat_id, pdf_p, caption=f"📄 Dossiê Deep Research · {tema_i[:60]}")
            finally:
                pdf_p.unlink(missing_ok=True)
        return

    if cmd == "/podcast" or acao == "podcast":
        arg_p = (resto if cmd == "/podcast" else texto).strip()
        if not arg_p:
            hoje = now_brt().strftime("%Y-%m-%d")
            novs = ch.get("novidades_hoje") if ch.get("novidades_dia") == hoje else []
            if not novs:
                tg.send_message(chat_id, "🎙️ Mande <code>/podcast assunto ou link</code> (ou aguarde entrar novidades hoje).")
                return
            conteudo_p, tit_p = "\n".join(novs[:12]), f"Novidades de {hoje}"
        elif re.match(r"^https?://\S+$", arg_p, re.I):
            tit_p, conteudo_p, _ = extrair_pagina_completa(arg_p)
            tit_p = tit_p or arg_p[:60]
        else:
            tit_p, conteudo_p = arg_p[:80], arg_p
        tg.send_message(chat_id, "🎙️ Produzindo <b>Podcast de 2 apresentadores</b> (Antônio & Francisca)… aguarde ~20s.", touch_menu=False)
        mp3_p, err_p = gerar_podcast_2_vozes(conteudo_p or tit_p, tit_p)
        if mp3_p:
            try:
                tg.send_audio(chat_id, mp3_p, title=f"Podcast · {tit_p[:60]}", performer="Antônio & Francisca · obot.jotap",
                              caption=f"🎙️ <b>Podcast 2 Vozes · {esc(tit_p[:80])}</b>")
            finally:
                mp3_p.unlink(missing_ok=True)
        else:
            tg.send_message(chat_id, f"⚠️ Não consegui gerar o podcast agora ({esc(err_p)}).")
        return

    if cmd == "/reel":
        arg_r = resto.strip()
        if not arg_r:
            tg.send_message(chat_id, "🎬 Use: <code>/reel https://link-da-noticia</code> ou <code>/reel texto</code>")
            return
        tg.send_message(chat_id, "🎬 Renderizando <b>Reel 9:16 com narração e legendas</b>… aguarde ~30s.", touch_menu=False)
        if re.match(r"^https?://\S+$", arg_r, re.I):
            tit_r, txt_r, _ = extrair_pagina_completa(arg_r)
            mp4_r, err_r = gerar_reel_vertical(tit_r or arg_r[:60], txt_r or arg_r, arg_r)
        else:
            mp4_r, err_r = gerar_reel_vertical(arg_r[:80], arg_r)
        if mp4_r:
            try:
                tg.send_video(chat_id, mp4_r, caption="🎬 <b>Reel 9:16 pronto</b> (voz + zoom + legendas · obot.jotap)")
            finally:
                mp4_r.unlink(missing_ok=True)
        else:
            tg.send_message(chat_id, f"⚠️ Não consegui renderizar o Reel agora ({esc(err_r)}).")
        return

    if cmd == "/radar" or acao == "radar":
        tema_r = (resto if cmd == "/radar" else texto).strip()
        if not tema_r:
            tg.send_message(chat_id, "📈 Use: <code>/radar Premiere</code> ou <code>/radar Corinthians</code>")
            return
        resp = radar_tema(tema_r, ch)
        h = _save_last_text(ch, resp)
        tg.send_message(chat_id, resp, reply_markup=_result_btns(ch, h, alvo_vigiar=tema_r))
        return

    if cmd in ("/salvos", "/favoritos"):
        tg.send_message(chat_id, listar_favoritos(ch, resto.strip()))
        return

    if cmd in ("/cerebro", "/lembrar", "/memoria") or acao == "cerebro":
        perg = (resto if cmd in ("/cerebro", "/lembrar", "/memoria") else texto).strip()
        if re.match(r"^https?://\S+$", perg, re.I):
            tg.send_message(chat_id, "🧠 Guardando esse link no seu <b>Segundo Cérebro</b> e lendo o conteúdo…", touch_menu=False)
            tit_l, txt_l, _ = extrair_pagina_completa(perg)
            _oferecer_opcoes_conteudo(tg, chat_id, ch, tit_l or perg[:80], txt_l or perg, link=perg, origem="link")
            return
        tg.send_message(chat_id, consultar_cerebro(ch, perg) if perg else "🧠 Pergunte algo: <code>/cerebro qual vídeo falava sobre...</code>")
        return

    if cmd == "/comparar":
        urls_c = re.findall(r"https?://\S+", resto)
        if len(urls_c) < 2:
            tg.send_message(chat_id, "⚖️ Mande 2 links: <code>/comparar https://link1 https://link2</code>")
            return
        tg.send_message(chat_id, comparar_links(urls_c[0], urls_c[1], ch))
        return

    if cmd == "/diff":
        u_d = resto.strip()
        if not re.match(r"^https?://\S+$", u_d, re.I):
            tg.send_message(chat_id, "🧬 Use: <code>/diff https://site-para-vigiar-mudancas</code>")
            return
        tg.send_message(chat_id, adicionar_diff(ch, u_d))
        return

    if cmd == "/regra":
        tg.send_message(chat_id, adicionar_regra(ch, resto.strip()) if resto.strip() else "⚡ Use: <code>/regra se sair Premiere grátis gera resumo e post</code>")
        return

    if cmd == "/regras":
        rgs = ch.get("regras") or []
        if not rgs:
            tg.send_message(chat_id, "⚡ Nenhuma regra autônoma criada. Exemplo: <code>/regra se sair Premiere grátis gera post e áudio</code>")
        else:
            tg.send_message(chat_id, "⚡ <b>Regras Autônomas:</b>\n" + "\n".join(f"{i}. {esc(r['texto'])}" for i, r in enumerate(rgs, 1)))
        return

    if cmd == "/tom":
        t_novo = resto.strip().lower()
        if t_novo in TOM_INSTRUCOES:
            ch["tom"] = t_novo
            tg.send_message(chat_id, f"🧠 Tom deste chat atualizado para: <b>{t_novo.upper()}</b>")
        else:
            tg.send_message(chat_id, "🧠 Escolha: <code>/tom direto</code> · <code>/tom sherlock</code> · <code>/tom criador</code> · <code>/tom familia</code>")
        return

    if cmd == "/traduzir":
        tg.send_message(chat_id, traduzir_explicar(resto.strip()) if resto.strip() else "🌐 Use: <code>/traduzir texto em outro idioma ou termo técnico</code>")
        return

    if cmd == "/cortes":
        tg.send_message(chat_id, cortes_youtube(resto.strip()))
        return

    if cmd == "/vasculhar":
        _send_temp(tg, chat_id, ch, "status", "🔎 Vasculhando projetos inéditos no GitHub & Open-Source…", touch_menu=False)
        resp = cacar_novidade_opensource(state=state, filtro=resto.strip(), qtd=3)
        _clear_temp(tg, chat_id, ch, "status")
        if not resp:
            tg.send_message(chat_id, "⚠️ Instabilidade momentânea ao consultar o GitHub agora. Tente novamente em alguns segundos!")
            return
        h = _save_last_text(ch, resp)
        tg.send_message(chat_id, resp, reply_markup=_audio_btn(h))
        return

    if cmd == "/alpha":
        _send_temp(tg, chat_id, ch, "status", "🔥 Varrendo GitHub Trending, projetos novos explodindo, HN, Product Hunt e Reddit…", touch_menu=False)
        resp = gerar_alpha_radar(resto.strip(), state=state)
        _clear_temp(tg, chat_id, ch, "status")
        h = _save_last_text(ch, resp)
        tg.send_message(chat_id, resp, reply_markup=_audio_btn(h))
        return

    if cmd in ("/padroes", "/padrões", "/conspiracional") or acao == "padroes_busca":
        mods_at = set(ch.get("modules") or [])
        if "padroes" not in mods_at:
            kb_on = {"inline_keyboard": [[{"text": "✅ Ativar Padrões & Fontes", "callback_data": "cfg:mod:padroes"}]]}
            tg.send_message(chat_id, "👁️ O módulo <b>Padrões & Fontes</b> está <b>DESLIGADO</b> neste chat.\nToque abaixo ou vá em ⚙️ Config para ativar:", reply_markup=kb_on)
            return
        termo_p = (resto if cmd in ("/padroes", "/padrões", "/conspiracional") else texto).strip()
        if termo_p:
            _send_temp(tg, chat_id, ch, "status", f"👁️ Buscando '{termo_p}' no Google News Mundial (PT+EN) e Acervo (Archive.org + Open Library)…", touch_menu=False)
            enviar_busca_padroes_com_foto(tg, chat_id, ch, termo_p, state=state, qtd=5)
        else:
            _send_temp(tg, chat_id, ch, "status", "👁️ Varrendo fontes oficiais, internacionais, nacionais, 745 RSS BR e fóruns…", touch_menu=False)
            enviar_padroes_com_foto(tg, chat_id, ch, state=state, qtd=5)
        _clear_temp(tg, chat_id, ch, "status")
        return

    if cmd == "/conselho" or acao == "conselho":
        arg_c = (resto if cmd == "/conselho" else texto).strip()
        if not arg_c:
            tg.send_message(chat_id, "⚖️ Use: <code>/conselho sua ideia, dúvida ou link</code>")
            return
        _send_temp(tg, chat_id, ch, "status", "⚖️ Reunindo o Conselho de 3 Especialistas…", touch_menu=False)
        resp = conselho_3_especialistas(arg_c)
        _clear_temp(tg, chat_id, ch, "status")
        h = _save_last_text(ch, resp)
        tg.send_message(chat_id, resp, reply_markup=_audio_btn(h))
        return

    if cmd in ("/pontocego", "/ponto_cego"):
        arg_b = resto.strip()
        if not arg_b:
            tg.send_message(chat_id, "🔎 Use: <code>/pontocego manchete ou link da notícia</code>")
            return
        _send_temp(tg, chat_id, ch, "status", "🔎 Cruzando fontes para detectar pontos cegos…", touch_menu=False)
        resp = detector_ponto_cego(arg_b)
        _clear_temp(tg, chat_id, ch, "status")
        h = _save_last_text(ch, resp)
        tg.send_message(chat_id, resp, reply_markup=_audio_btn(h))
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

    if cmd == "/youtube" or acao == "youtube":
        alvo_u = (resto if cmd == "/youtube" else texto).strip()
        resp = resumir_youtube(alvo_u)
        h = _save_last_text(ch, resp)
        tg.send_message(chat_id, resp, reply_markup=_result_btns(ch, h, alvo_vigiar=alvo_u))
        return

    if cmd == "/sherlock" or acao == "sherlock":
        alvo_u = (resto if cmd == "/sherlock" else texto).strip()
        resp = pente_fino_url(alvo_u, state)
        h = _save_last_text(ch, resp)
        tg.send_message(chat_id, resp, reply_markup=_result_btns(ch, h, alvo_vigiar=alvo_u))
        return

    # Link solto (notícia, site ou vídeo do YouTube) -> lê o conteúdo e pergunta o que fazer!
    if not cmd and not acao and re.match(r"^https?://\S+$", texto, re.I):
        _send_temp(tg, chat_id, ch, "status", "🔗 Recebi o link! Lendo o conteúdo…", touch_menu=False)
        tit_l, txt_l, _ = extrair_pagina_completa(texto)
        _clear_temp(tg, chat_id, ch, "status")
        _oferecer_opcoes_conteudo(tg, chat_id, ch, tit_l or texto[:80], txt_l or texto, link=texto, origem="link")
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
        _send_temp(tg, chat_id, ch, "config", txt, reply_markup=kb)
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
    if data == "cfg:cacador":
        ch["cacador_gh_1h"] = not bool(ch.get("cacador_gh_1h", True))
        tg.answer_callback(cb_id, "🔎 Caçador GitHub (1h) LIGADO!" if ch["cacador_gh_1h"] else "🔎 Caçador GitHub (1h) DESLIGADO")
        txt, kb = _config_menu_ui(ch)
        if msg_id and hasattr(tg, "edit_message"):
            tg.edit_message(chat_id, msg_id, txt, reply_markup=kb)
        else:
            tg.send_message(chat_id, txt, reply_markup=kb)
        return
    if data == "cfg:padroes_auto":
        ch["padroes_auto"] = not bool(ch.get("padroes_auto", True))
        tg.answer_callback(cb_id, "👁️ Alerta Padrões (2h) LIGADO!" if ch["padroes_auto"] else "👁️ Alerta Padrões (2h) DESLIGADO")
        txt, kb = _config_menu_ui(ch)
        if msg_id and hasattr(tg, "edit_message"):
            tg.edit_message(chat_id, msg_id, txt, reply_markup=kb)
        else:
            tg.send_message(chat_id, txt, reply_markup=kb)
        return
    if data == "cfg:sinal":
        ch["filtro_sinal"] = not bool(ch.get("filtro_sinal", False))
        tg.answer_callback(cb_id, "🎯 Filtro de Sinal LIGADO (só nota ≥7)!" if ch["filtro_sinal"] else "🎯 Filtro de Sinal DESLIGADO")
        txt, kb = _config_menu_ui(ch)
        if msg_id and hasattr(tg, "edit_message"):
            tg.edit_message(chat_id, msg_id, txt, reply_markup=kb)
        else:
            tg.send_message(chat_id, txt, reply_markup=kb)
        return
    if data == "cfg:tom":
        atual = ch.get("tom") or "direto"
        prox = TOM_ORDEM[(TOM_ORDEM.index(atual) + 1) % len(TOM_ORDEM)] if atual in TOM_ORDEM else "direto"
        ch["tom"] = prox
        tg.answer_callback(cb_id, f"🧠 Tom: {prox.upper()}")
        txt, kb = _config_menu_ui(ch)
        if msg_id and hasattr(tg, "edit_message"):
            tg.edit_message(chat_id, msg_id, txt, reply_markup=kb)
        else:
            tg.send_message(chat_id, txt, reply_markup=kb)
        return
    if data == "cfg:radio":
        atual_r = list(ch.get("radio_horas") or [])
        idx_r = RADIO_OPCOES.index(atual_r) if atual_r in RADIO_OPCOES else 0
        ch["radio_horas"] = list(RADIO_OPCOES[(idx_r + 1) % len(RADIO_OPCOES)])
        tg.answer_callback(cb_id, "📻 Horário da Rádio atualizado!")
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
        if op == "vasculhar":
            tg.answer_callback(cb_id, "🔎 Vasculhando GitHub & Open-Source…")
            _send_temp(tg, chat_id, ch, "status", "🔎 Vasculhando projetos inéditos no GitHub & Open-Source…", touch_menu=False)
            resp = cacar_novidade_opensource(state=state, qtd=3)
            _clear_temp(tg, chat_id, ch, "status")
            if not resp:
                tg.send_message(chat_id, "⚠️ Instabilidade momentânea ao consultar o GitHub agora. Toque novamente em alguns segundos!")
                return
            h = _save_last_text(ch, resp)
            tg.send_message(chat_id, resp, reply_markup=_audio_btn(h))
            return
        if op == "alpha":
            tg.answer_callback(cb_id, "🔥 Buscando Alpha Radar Gringo…")
            _send_temp(tg, chat_id, ch, "status", "🔥 Varrendo GitHub Trending, projetos novos explodindo, HN, Product Hunt e Reddit…", touch_menu=False)
            resp = gerar_alpha_radar(state=state)
            _clear_temp(tg, chat_id, ch, "status")
            h = _save_last_text(ch, resp)
            tg.send_message(chat_id, resp, reply_markup=_audio_btn(h))
            return
        if op == "padroes":
            if "padroes" not in set(ch.get("modules") or []):
                tg.answer_callback(cb_id, "👁️ Padrões está desligado em ⚙️ Config.")
                return
            tg.answer_callback(cb_id, "👁️ Varrendo Padrões & Fontes…")
            _send_temp(tg, chat_id, ch, "status", "👁️ Varrendo fontes oficiais, internacionais, nacionais, 745 RSS BR e fóruns…", touch_menu=False)
            enviar_padroes_com_foto(tg, chat_id, ch, state=state, qtd=5)
            _clear_temp(tg, chat_id, ch, "status")
            return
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
            "investigar": "🕵️ Qual assunto/pessoa/tema você quer que o Agente Deep Research investigue a fundo (com PDF)?",
            "radar": "📈 Qual assunto você quer no Radar das últimas 24h? (ex.: Premiere, Corinthians, IA)",
            "cerebro": "🧠 O que você quer procurar no seu Segundo Cérebro? (vídeos, PDFs, links, prints salvos)",
            "podcast": "🎙️ Mande um link, assunto ou texto para gerar o Podcast com 2 apresentadores (ou mande /podcast vazio para resumir o dia).",
            "conselho": "⚖️ Mande qualquer ideia, dúvida, ferramenta ou link para o Conselho de 3 Especialistas debater e dar o veredito:",
            "padroes_busca": "👁️ Qual tema/termo você quer pesquisar na Busca Mundial (PT+EN) + Acervo (Archive.org / Open Library)? (ex.: identidade digital, MK Ultra, Agenda 2030)",
        }
        _send_temp(tg, chat_id, ch, "prompt", perguntas.get(op, "Mande sua mensagem:"), reply_markup={"force_reply": True})
        return
    if data.startswith("card:"):
        _, modo_c, hc = data.split(":", 2)
        ult = ch.get("ultimos_textos") or {}
        is_yt = bool(ult.get(f"yt_{hc}"))
        kb_novo = card_kb_expandido(hc, is_yt=is_yt) if modo_c == "more" else card_kb_compacto(hc)
        tg.answer_callback(cb_id)
        if msg_id and hasattr(tg, "edit_reply_markup"):
            tg.edit_reply_markup(chat_id, msg_id, kb_novo)
        return
    if data.startswith("al:"):
        _, acao_al, hc = data.split(":", 2)
        ult = ch.get("ultimos_textos") or {}
        tit = ult.get(hc, "")
        lk = ult.get(f"lk_{hc}") or ult.get(f"yt_{hc}") or ""
        alvo_al = lk or tit
        if not alvo_al:
            tg.answer_callback(cb_id, "Item expirado.")
            return
        if acao_al == "blind":
            tg.answer_callback(cb_id, "🔎 Cruzando outras fontes…")
            resp = detector_ponto_cego(tit or lk)
            h_b = _save_last_text(ch, resp)
            tg.send_message(chat_id, resp, reply_markup=_audio_btn(h_b))
            return
        if acao_al == "counc":
            tg.answer_callback(cb_id, "⚖️ Reunindo 3 especialistas…")
            resp = conselho_3_especialistas(alvo_al)
            h_c = _save_last_text(ch, resp)
            tg.send_message(chat_id, resp, reply_markup=_audio_btn(h_c))
            return
    if data == "fav:list":
        tg.answer_callback(cb_id)
        tg.send_message(chat_id, listar_favoritos(ch))
        return
    if data.startswith("fav:add:"):
        hc = data.split(":", 2)[2]
        ult = ch.get("ultimos_textos") or {}
        tit = ult.get(hc, "")
        lk = ult.get(f"lk_{hc}") or ult.get(f"yt_{hc}") or ""
        if not tit and not lk:
            tg.answer_callback(cb_id, "Item expirado.")
            return
        novo = salvar_favorito(ch, tit or lk, lk)
        tg.answer_callback(cb_id, "⭐ Salvo no cofre (/salvos)!" if novo else "⭐ Já estava salvo!")
        return
    if data.startswith("st:"):
        _, acao_st, hc = data.split(":", 2)
        ult = ch.get("ultimos_textos") or {}
        txt_salvo = ult.get(hc, "")
        tit = ult.get(f"tit_{hc}") or txt_salvo[:80]
        lk = ult.get(f"lk_{hc}") or ult.get(f"yt_{hc}") or ""
        if not txt_salvo and not lk:
            tg.answer_callback(cb_id, "Item expirado, envie novamente.")
            return
        if acao_st == "sumtxt":
            tg.answer_callback(cb_id, "✨ Resumindo…")
            resp = ask_ai(
                f"Faça um resumo claro e estruturado em português do Brasil. {instrucao_tom(ch)}\n"
                "Entregue:\n📌 Ideia central (1 frase)\n• 3 a 5 pontos principais\n💡 Conclusão prática.",
                f"Título: {tit}\n\nConteúdo:\n{txt_salvo[:7000]}",
                fallback=txt_salvo[:600],
            )
            h_r = _save_last_text(ch, resp)
            tg.send_message(chat_id, f"✨ <b>Resumo · {esc(tit[:80])}</b>\n\n{esc(resp)}", reply_markup=_audio_btn(h_r))
            return
        if acao_st == "pente":
            tg.answer_callback(cb_id, "🕵️ Fazendo pente fino…")
            resp = pente_fino_texto(txt_salvo, tit or "Documento", state, link=lk)
            h_p = _save_last_text(ch, resp)
            tg.send_message(chat_id, resp, reply_markup=_audio_btn(h_p))
            return
        if acao_st == "trad":
            tg.answer_callback(cb_id, "🌐 Traduzindo e explicando…")
            resp = traduzir_explicar(txt_salvo[:4000])
            h_t = _save_last_text(ch, resp)
            tg.send_message(chat_id, resp, reply_markup=_audio_btn(h_t))
            return
        if acao_st == "sum":
            tg.answer_callback(cb_id, "✨ Resumindo página…")
            msg_r, img_r = resumir_link_3_pontos(lk, ch) if lk else (f"✨ {esc(tit)}", "")
            h_r = _save_last_text(ch, msg_r)
            if img_r and hasattr(tg, "send_photo_url") and len(msg_r) <= 950:
                res_p = tg.send_photo_url(chat_id, img_r, caption=msg_r, reply_markup=_audio_btn(h_r))
                if not res_p.get("ok"):
                    tg.send_message(chat_id, msg_r, reply_markup=_audio_btn(h_r), disable_preview=False)
            else:
                tg.send_message(chat_id, msg_r, reply_markup=_audio_btn(h_r), disable_preview=False)
            return
        if acao_st == "post":
            tg.answer_callback(cb_id, "📱 Gerando post pronto…")
            _, txt_p, _ = extrair_pagina_completa(lk) if (lk and len(txt_salvo) < 200) else ("", txt_salvo, "")
            resp = gerar_post_pronto(tit, txt_p or txt_salvo, lk, ch)
            h_p = _save_last_text(ch, resp)
            tg.send_message(chat_id, resp, reply_markup=_audio_btn(h_p))
            return
        if acao_st == "pod":
            tg.answer_callback(cb_id, "🎙️ Produzindo Podcast 2 vozes…")
            tg.send_message(chat_id, "🎙️ Produzindo <b>Podcast 2 apresentadores</b>… aguarde ~20s.", touch_menu=False)
            _, txt_p, _ = extrair_pagina_completa(lk) if (lk and len(txt_salvo) < 200) else ("", txt_salvo, "")
            mp3_p, err_p = gerar_podcast_2_vozes(txt_p or txt_salvo, tit or "Resumo")
            if mp3_p:
                try:
                    tg.send_audio(chat_id, mp3_p, title=f"Podcast · {tit[:60]}", performer="Antônio & Francisca · obot.jotap",
                                  caption=f"🎙️ <b>Podcast 2 Vozes</b> · {esc(tit[:80])}")
                finally:
                    mp3_p.unlink(missing_ok=True)
            else:
                tg.send_message(chat_id, f"⚠️ Falha no podcast ({esc(err_p)}).")
            return
        if acao_st == "reel":
            tg.answer_callback(cb_id, "🎬 Renderizando Reel 9:16…")
            tg.send_message(chat_id, "🎬 Renderizando <b>Reel 9:16</b> (voz + zoom + legendas)… aguarde ~30s.", touch_menu=False)
            _, txt_p, _ = extrair_pagina_completa(lk) if (lk and len(txt_salvo) < 200) else ("", txt_salvo, "")
            mp4_r, err_r = gerar_reel_vertical(tit or "Novidade", txt_p or txt_salvo, lk)
            if mp4_r:
                try:
                    tg.send_video(chat_id, mp4_r, caption=f"🎬 <b>Reel 9:16</b> · {esc(tit[:80])}")
                finally:
                    mp4_r.unlink(missing_ok=True)
            else:
                tg.send_message(chat_id, f"⚠️ Falha ao gerar o Reel ({esc(err_r)}).")
            return
        if acao_st == "cut":
            tg.answer_callback(cb_id, "✂️ Caçando melhores cortes…")
            resp = cortes_youtube(lk)
            h_c = _save_last_text(ch, resp)
            tg.send_message(chat_id, resp, reply_markup=_audio_btn(h_c))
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
    agora = now_brt()
    chave_hora = agora.strftime("%Y-%m-%d-%H")
    for cid, ch in (state.get("chats") or {}).items():
        if not ch.get("autorizado") or ch.get("pausado") or em_silencio(ch):
            continue
        if "vigia" in (ch.get("modules") or []):
            total += checar_vigias_chat(tg, cid, ch)
        if ch.get("diffs"):
            total += checar_diffs_chat(tg, cid, ch)
        # Caçador automático de novidades GitHub & Open-Source a cada 1 hora (1 achado inédito/hora)
        if ch.get("cacador_gh_1h", True) and ch.get("ultimo_cacador_gh") != chave_hora:
            ch["ultimo_cacador_gh"] = chave_hora
            resp_gh = cacar_novidade_opensource(state=state, qtd=1)
            if resp_gh:
                h_gh = _save_last_text(ch, resp_gh)
                tg.send_message(cid, resp_gh, reply_markup=_audio_btn(h_gh))
                total += 1
        # Radar Padrões & Fontes automático (a cada 2h, SOMENTE se o módulo 'padroes' e 'padroes_auto' estiverem ligados)
        if (
            "padroes" in (ch.get("modules") or [])
            and ch.get("padroes_auto", True)
            and agora.hour % 2 == 0
            and ch.get("ultimo_padroes_auto") != chave_hora
        ):
            ch["ultimo_padroes_auto"] = chave_hora
            total += enviar_padroes_com_foto(tg, cid, ch, state=state, qtd=2, apenas_vermelho=True)
        # Rádio Áudio automática no horário escolhido em ⚙️ Config
        horas_rad = ch.get("radio_horas") or []
        if agora.hour in horas_rad and ch.get("ultima_radio_auto") != chave_hora:
            if ch.get("novidades_dia") == agora.strftime("%Y-%m-%d") and ch.get("novidades_hoje"):
                ch["ultima_radio_auto"] = chave_hora
                _enviar_radio_diario(tg, cid, ch)
                total += 1
    return total
