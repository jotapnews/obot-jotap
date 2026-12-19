"""Testes unitários completos do obot.jotap."""

from __future__ import annotations

import unittest

from obot.config import em_silencio, get_chat_cfg
from obot.mod_biblico import gerar_devocional
from obot.mod_checar import extrair_palavras
from obot.mod_sherlock import consultar_dossie, ha_dias, pente_fino_texto
from obot.mod_vigia import _bate_filtro, hash_conteudo, separar_filtro
from obot.mod_youtube import extrair_video_id
from obot.router import _result_btns, build_dynamic_menu, handle_update


class FakeTG:
    def __init__(self):
        self.msgs = []
        self.edits = []
        self.cbs = []

    def send_message(self, cid, txt, **kw):
        self.msgs.append((str(cid), txt, kw))
        return {"ok": True, "result": {"message_id": len(self.msgs)}}

    def edit_message(self, cid, mid, txt, **kw):
        self.edits.append((str(cid), mid, txt, kw))
        return {"ok": True}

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

    def test_filtro_vigia(self) -> None:
        alvo, flt = separar_filtro("https://intro-hd.net/ | Premiere Pro")
        self.assertEqual(alvo, "https://intro-hd.net/")
        self.assertEqual(flt, "Premiere Pro")
        self.assertTrue(_bate_filtro("Novo pack de títulos para Premiere Pro 2026", flt))
        self.assertFalse(_bate_filtro("Novo pack de After Effects", flt))

    def test_inplace_edit_and_vigiar_btn(self) -> None:
        tg = FakeTG()
        st: dict = {"chats": {}, "dossie": {}}
        handle_update(
            tg,
            st,
            {"message": {"chat": {"id": -100999, "type": "supergroup", "title": "Grupo"}, "from": {"id": 551453458}, "text": "/ativar"}},
        )
        # Toggle com message_id deve editar in-place
        handle_update(
            tg,
            st,
            {
                "callback_query": {
                    "id": "cb_ed",
                    "from": {"id": 551453458},
                    "message": {"message_id": 42, "chat": {"id": -100999, "title": "Grupo"}},
                    "data": "cfg:mod:biblico",
                }
            },
        )
        self.assertEqual(len(tg.edits), 1)
        self.assertEqual(tg.edits[0][1], 42)
        # Botão Vigiar isso aparece junto do Ouvir em áudio
        ch = st["chats"]["-100999"]
        kb = _result_btns(ch, "abc12345", alvo_vigiar="https://exemplo.com/noticia")
        botoes = [b["text"] for b in kb["inline_keyboard"][0]]
        self.assertIn("🎧 Ouvir em áudio", botoes)
        self.assertIn("👀 Vigiar isso", botoes)
        # Rádio sem novidades responde amigavelmente
        handle_update(
            tg,
            st,
            {
                "callback_query": {
                    "id": "cb_rad",
                    "from": {"id": 551453458},
                    "message": {"message_id": 43, "chat": {"id": -100999, "title": "Grupo"}},
                    "data": "act:radio",
                }
            },
        )
        self.assertIn("Rádio obot.jotap", tg.msgs[-1][1])

    def test_cerebro_favoritos_regras_e_tom(self) -> None:
        from obot.mod_cerebro import adicionar_regra, consultar_cerebro, listar_favoritos, memorizar_item, salvar_favorito
        ch = get_chat_cfg({"chats": {}}, "77")
        self.assertTrue(salvar_favorito(ch, "Pack Premiere Grátis", "https://intro-hd.net/pack"))
        self.assertIn("Pack Premiere", listar_favoritos(ch, "premiere"))
        memorizar_item(ch, "pdf", "Contrato Zumba", "Valor 16322 por ano", "https://prefeitura.sp.gov.br/do.pdf")
        res_c = consultar_cerebro(ch, "zumba")
        self.assertIn("Segundo Cérebro", res_c)
        res_r = adicionar_regra(ch, "se sair Premiere gratis gera resumo e post")
        self.assertIn("Regra autônoma criada", res_r)
        self.assertEqual(len(ch["regras"]), 1)


if __name__ == "__main__":
    unittest.main()
