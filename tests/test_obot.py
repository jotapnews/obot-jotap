"""Testes unitários completos do obot.jotap."""

from __future__ import annotations

import unittest

from obot.config import em_silencio, get_chat_cfg
from obot.mod_biblico import gerar_devocional
from obot.mod_checar import extrair_palavras
from obot.mod_sherlock import consultar_dossie, ha_dias, pente_fino_texto
from obot.mod_vigia import hash_conteudo
from obot.mod_youtube import extrair_video_id
from obot.router import build_dynamic_menu, handle_update


class FakeTG:
    def __init__(self):
        self.msgs = []
        self.cbs = []

    def send_message(self, cid, txt, **kw):
        self.msgs.append((str(cid), txt, kw))
        return {"ok": True, "result": {"message_id": len(self.msgs)}}

    def answer_callback(self, cb_id, txt=""):
        self.cbs.append((cb_id, txt))
        return {"ok": True}


class TestObotJotap(unittest.TestCase):
    def test_natural_language_keywords(self) -> None:
        self.assertEqual(
            extrair_palavras("quero saber se saiu alguma coisa nova sobre concurso em Dracena hoje"),
            ["concurso", "dracena"],
        )

    def test_youtube_id(self) -> None:
        self.assertEqual(extrair_video_id("https://youtu.be/dQw4w9WgXcQ"), "dQw4w9WgXcQ")
        self.assertEqual(extrair_video_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ"), "dQw4w9WgXcQ")

    def test_sherlock_and_dossie(self) -> None:
        st: dict = {"chats": {}, "dossie": {}}
        txt = (
            "Pregão Eletrônico nº 011/2026 Contrato nº 158/2026 "
            "Assinado em 14/12/2026. Valor total R$ 103.181,55. ======================================== "
            "Prorrogação de contrato de materiais escolares."
        )
        res = pente_fino_texto(txt, "prefeitura.sp.gov.br", st, link="https://prefeitura.sp.gov.br/doc")
        self.assertIn("SHERLOCK", res)
        self.assertIn("R$ 103.181,55", res)
        self.assertNotIn("====", res)
        dos = consultar_dossie(st, "prefeitura")
        self.assertIn("Dossiê", dos)

    def test_prof_biblico_offline(self) -> None:
        txt = gerar_devocional(perfil="jeff", tema="Davi", try_live=False)
        self.assertIn("Prof. Bíblico", txt)
        self.assertIn("Davi", txt)

    def test_dedup_hash(self) -> None:
        self.assertEqual(
            hash_conteudo("Edição nº 1703!", "Termo Aditivo 222"),
            hash_conteudo("EDICAO Nº 1703", "termo aditivo 222."),
        )

    def test_onboarding_and_module_toggle(self) -> None:
        tg = FakeTG()
        st: dict = {"chats": {}, "dossie": {}}
        handle_update(
            tg,
            st,
            {"message": {"chat": {"id": -100123, "type": "supergroup", "title": "Teste"}, "from": {"id": 551453458}, "text": "/ativar"}},
        )
        self.assertTrue(st["chats"]["-100123"]["autorizado"])
        kb = build_dynamic_menu(st, "-100123")
        self.assertTrue(kb["inline_keyboard"])
        # Toggle módulo biblico
        handle_update(
            tg,
            st,
            {
                "callback_query": {
                    "id": "cb1",
                    "from": {"id": 551453458},
                    "message": {"chat": {"id": -100123, "title": "Teste"}},
                    "data": "cfg:mod:biblico",
                }
            },
        )
        self.assertIn("biblico", st["chats"]["-100123"]["modules"])

    def test_ha_dias_and_silencio(self) -> None:
        self.assertIn("14/12/2026", ha_dias("14/12/2026"))
        ch = get_chat_cfg({"chats": {}}, "1")
        ch["silencio"] = {"ativo": False, "inicio": 22, "fim": 7}
        self.assertFalse(em_silencio(ch))


if __name__ == "__main__":
    unittest.main()
