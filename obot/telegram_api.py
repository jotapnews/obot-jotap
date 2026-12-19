"""Cliente Telegram completo do obot.jotap (texto, foto, áudio, voz, download de PDF/áudio e menu fixo no rodapé)."""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any

import requests

logger = logging.getLogger(__name__)


def split_text(text: str, max_len: int = 3900) -> list[str]:
    if len(text) <= max_len:
        return [text]
    parts: list[str] = []
    cur = ""
    for line in text.split("\n"):
        while len(line) > max_len - 100:
            if cur:
                parts.append(cur)
                cur = ""
            parts.append(line[: max_len - 100])
            line = line[max_len - 100 :]
        if len(cur) + len(line) + 1 > max_len:
            parts.append(cur)
            cur = line
        else:
            cur = f"{cur}\n{line}" if cur else line
    if cur.strip():
        parts.append(cur)
    return parts or [text[:max_len]]


class TelegramBot:
    def __init__(self, token: str):
        self.token = token.strip()
        self.base = f"https://api.telegram.org/bot{self.token}"
        self.file_base = f"https://api.telegram.org/file/bot{self.token}"
        self.menu_ids: dict[str, int] = {}
        self._touched: set[str] = set()

    def _call(self, method: str, payload: dict[str, Any] | None = None, files: dict | None = None, timeout: int = 30) -> dict[str, Any]:
        url = f"{self.base}/{method}"
        for attempt in range(1, 4):
            try:
                if files:
                    r = requests.post(url, data=payload or {}, files=files, timeout=timeout)
                else:
                    r = requests.post(url, json=payload or {}, timeout=timeout)
                data = r.json() if r.content else {"ok": False}
                if r.status_code == 429:
                    wait = int((data.get("parameters") or {}).get("retry_after", 3))
                    time.sleep(min(wait, 10))
                    continue
                if r.status_code == 400 and payload and payload.get("parse_mode") and not files:
                    p2 = dict(payload)
                    p2.pop("parse_mode", None)
                    return self._call(method, p2, timeout=timeout)
                return data
            except requests.RequestException as exc:
                logger.warning("Telegram %s tentativa %d falhou: %s", method, attempt, exc)
                if attempt < 3:
                    time.sleep(1.5 * attempt)
        return {"ok": False}

    def get_updates(self, offset: int | None = None, timeout: int = 20) -> list[dict[str, Any]]:
        payload: dict[str, Any] = {
            "limit": 100,
            "timeout": timeout,
            "allowed_updates": ["message", "callback_query"],
        }
        if offset:
            payload["offset"] = offset
        res = self._call("getUpdates", payload, timeout=timeout + 15)
        return res.get("result", []) if res.get("ok") else []

    def send_message(
        self,
        chat_id: str | int,
        text: str,
        reply_markup: dict[str, Any] | None = None,
        parse_mode: str | None = "HTML",
        disable_preview: bool = True,
        thread_id: int | None = None,
        silent: bool = False,
        touch_menu: bool = True,
    ) -> dict[str, Any]:
        cid = str(chat_id)
        if touch_menu:
            self._touched.add(cid)
        parts = split_text(text)
        res: dict[str, Any] = {"ok": False}
        for i, part in enumerate(parts):
            last = i == len(parts) - 1
            payload: dict[str, Any] = {
                "chat_id": cid,
                "text": part if i == 0 else f"<i>(continuação {i + 1}/{len(parts)})</i>\n{part}",
                "disable_web_page_preview": disable_preview,
                "disable_notification": silent,
            }
            if parse_mode:
                payload["parse_mode"] = parse_mode
            if reply_markup and last:
                payload["reply_markup"] = reply_markup
            if thread_id:
                payload["message_thread_id"] = thread_id
            res = self._call("sendMessage", payload)
            time.sleep(0.4)
        return res

    def send_voice(self, chat_id: str | int, audio_path: Path, caption: str = "", thread_id: int | None = None) -> dict[str, Any]:
        cid = str(chat_id)
        self._touched.add(cid)
        data: dict[str, Any] = {"chat_id": cid}
        if caption:
            data["caption"] = caption[:1000]
            data["parse_mode"] = "HTML"
        if thread_id:
            data["message_thread_id"] = thread_id
        with open(audio_path, "rb") as fh:
            return self._call("sendVoice", data, files={"voice": (audio_path.name, fh, "audio/mpeg")}, timeout=60)

    def send_audio(
        self,
        chat_id: str | int,
        audio_path: Path,
        title: str = "",
        performer: str = "obot.jotap",
        caption: str = "",
        thread_id: int | None = None,
    ) -> dict[str, Any]:
        cid = str(chat_id)
        self._touched.add(cid)
        data: dict[str, Any] = {"chat_id": cid}
        if title:
            data["title"] = title[:120]
        if performer:
            data["performer"] = performer[:80]
        if caption:
            data["caption"] = caption[:1000]
            data["parse_mode"] = "HTML"
        if thread_id:
            data["message_thread_id"] = thread_id
        mime = "audio/mp4" if audio_path.suffix.lower() == ".m4a" else "audio/mpeg"
        with open(audio_path, "rb") as fh:
            return self._call("sendAudio", data, files={"audio": (audio_path.name, fh, mime)}, timeout=180)

    def send_video(self, chat_id: str | int, video_path: Path, caption: str = "", thread_id: int | None = None) -> dict[str, Any]:
        cid = str(chat_id)
        self._touched.add(cid)
        data: dict[str, Any] = {"chat_id": cid, "supports_streaming": "true"}
        if caption:
            data["caption"] = caption[:1000]
            data["parse_mode"] = "HTML"
        if thread_id:
            data["message_thread_id"] = thread_id
        with open(video_path, "rb") as fh:
            return self._call("sendVideo", data, files={"video": (video_path.name, fh, "video/mp4")}, timeout=240)

    def send_document(self, chat_id: str | int, doc_path: Path, caption: str = "", thread_id: int | None = None) -> dict[str, Any]:
        cid = str(chat_id)
        self._touched.add(cid)
        data: dict[str, Any] = {"chat_id": cid}
        if caption:
            data["caption"] = caption[:1000]
            data["parse_mode"] = "HTML"
        if thread_id:
            data["message_thread_id"] = thread_id
        with open(doc_path, "rb") as fh:
            return self._call("sendDocument", data, files={"document": (doc_path.name, fh)}, timeout=120)

    def send_photo_url(
        self,
        chat_id: str | int,
        photo_url: str,
        caption: str = "",
        reply_markup: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        cid = str(chat_id)
        self._touched.add(cid)
        payload: dict[str, Any] = {
            "chat_id": cid,
            "photo": photo_url,
            "caption": caption[:1000],
            "parse_mode": "HTML",
        }
        if reply_markup:
            payload["reply_markup"] = reply_markup
        return self._call("sendPhoto", payload, timeout=45)

    def send_photo_bytes(
        self,
        chat_id: str | int,
        img_bytes: bytes,
        filename: str = "capa.jpg",
        caption: str = "",
        reply_markup: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        import json
        cid = str(chat_id)
        self._touched.add(cid)
        data: dict[str, Any] = {
            "chat_id": cid,
            "caption": caption[:1000],
            "parse_mode": "HTML",
        }
        if reply_markup:
            data["reply_markup"] = json.dumps(reply_markup, ensure_ascii=False)
        return self._call("sendPhoto", data, files={"photo": (filename, img_bytes, "image/jpeg")}, timeout=60)

    def answer_callback(self, cb_id: str, text: str = "") -> dict[str, Any]:
        return self._call("answerCallbackQuery", {"callback_query_id": cb_id, "text": (text or "")[:190]})

    def delete_message(self, chat_id: str | int, message_id: int) -> dict[str, Any]:
        return self._call("deleteMessage", {"chat_id": str(chat_id), "message_id": int(message_id)})

    def edit_message(
        self,
        chat_id: str | int,
        message_id: int,
        text: str,
        reply_markup: dict[str, Any] | None = None,
        parse_mode: str | None = "HTML",
        disable_preview: bool = True,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "chat_id": str(chat_id),
            "message_id": int(message_id),
            "text": text[:3950],
            "disable_web_page_preview": disable_preview,
        }
        if parse_mode:
            payload["parse_mode"] = parse_mode
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        return self._call("editMessageText", payload)

    def edit_reply_markup(
        self,
        chat_id: str | int,
        message_id: int,
        reply_markup: dict[str, Any],
    ) -> dict[str, Any]:
        return self._call(
            "editMessageReplyMarkup",
            {"chat_id": str(chat_id), "message_id": int(message_id), "reply_markup": reply_markup},
        )

    def download_file(self, file_id: str, dest: Path) -> Path | None:
        info = self._call("getFile", {"file_id": file_id})
        fpath = (info.get("result") or {}).get("file_path")
        if not fpath:
            return None
        dest.parent.mkdir(parents=True, exist_ok=True)
        r = requests.get(f"{self.file_base}/{fpath}", timeout=60)
        if r.status_code == 200:
            dest.write_bytes(r.content)
            return dest
        return None

    def flush_menus(self, menu_builder) -> None:
        """Apaga o menu anterior e envia o menu dinâmico sempre por último em cada chat tocado."""
        for cid in list(self._touched):
            old_id = self.menu_ids.get(cid)
            if old_id:
                self.delete_message(cid, old_id)
            kb = menu_builder(cid)
            if not kb:
                continue
            res = self._call(
                "sendMessage",
                {
                    "chat_id": cid,
                    "text": "📌 <b>Menu · obot.jotap</b>",
                    "parse_mode": "HTML",
                    "disable_notification": True,
                    "reply_markup": kb,
                },
            )
            if res.get("ok"):
                self.menu_ids[cid] = res["result"]["message_id"]
        self._touched.clear()
