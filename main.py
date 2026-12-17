"""Entrypoint principal do obot.jotap (escuta ao vivo + checagens periódicas)."""

from __future__ import annotations

import argparse
import logging
import sys
import time

from obot.config import TELEGRAM_TOKEN, load_state, save_state
from obot.router import build_dynamic_menu, handle_update, run_periodic_checks
from obot.telegram_api import TelegramBot

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("obot.jotap")


def main() -> int:
    ap = argparse.ArgumentParser(description="obot.jotap — Super Bot Modular Open-Source")
    ap.add_argument("--listen", type=int, default=480, help="Segundos de escuta ao vivo (padrão: 480s = 8 min)")
    ap.add_argument("--forever", action="store_true", help="Roda continuamente no PC sem parar")
    ap.add_argument("--once", action="store_true", help="Executa apenas 1 checagem e encerra")
    args = ap.parse_args()

    if not TELEGRAM_TOKEN:
        logger.error("TELEGRAM_TOKEN não configurado. Defina no .env ou GitHub Secrets.")
        return 1

    tg = TelegramBot(TELEGRAM_TOKEN)
    state = load_state()
    tg.menu_ids = {str(k): int(v) for k, v in (state.get("menu_ids") or {}).items()}

    if args.once:
        run_periodic_checks(tg, state)
        tg.flush_menus(lambda cid: build_dynamic_menu(state, cid))
        state["menu_ids"] = dict(tg.menu_ids)
        save_state(state)
        return 0

    fim = None if args.forever else (time.monotonic() + args.listen)
    prox_check = 0.0
    while True:
        restante = 30 if fim is None else int(fim - time.monotonic())
        if fim is not None and restante < 5:
            break
        if time.monotonic() >= prox_check:
            n = run_periodic_checks(tg, state)
            if n:
                logger.info("obot.jotap enviou %d novidade(s)", n)
            save_state(state)
            prox_check = time.monotonic() + 240
        ups = tg.get_updates(offset=(state.get("last_update_id") or 0) + 1 if state.get("last_update_id") else None,
                             timeout=min(20, restante - 2))
        for u in ups:
            state["last_update_id"] = max(int(state.get("last_update_id") or 0), int(u.get("update_id") or 0))
            try:
                handle_update(tg, state, u)
            except Exception as exc:
                logger.exception("Erro ao processar update: %s", exc)
        if tg._touched:
            tg.flush_menus(lambda cid: build_dynamic_menu(state, cid))
            state["menu_ids"] = dict(tg.menu_ids)
            save_state(state)
        elif ups:
            save_state(state)

    tg.flush_menus(lambda cid: build_dynamic_menu(state, cid))
    state["menu_ids"] = dict(tg.menu_ids)
    save_state(state)
    return 0


if __name__ == "__main__":
    sys.exit(main())
