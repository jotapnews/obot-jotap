"""Checador de boatos e busca natural de notícias em múltiplos portais (sem precisar decorar comandos)."""

from __future__ import annotations

import re
import urllib.parse

from obot.mod_vigia import _parse_feed, esc, fetch_text, norm

STOP = set("""a o as os um uma uns umas de do da dos das em no na nos nas por para pra com sem sobre ao aos que e eh ou
se foi vai vao ser ter tem teve tera esta estao era sao mais muito tambem isso isto esse essa esses essas verdade
mentira certeza real sera ha havera quando onde como qual quais quem entao ja nao sim quero saber alguma algum coisa
coisas hoje ontem agora recente recentes ultimo ultima ultimos ultimas verifica verificar procura procurar busca buscar
olha olhar mostra mostrar fala falar diz dizer aconteceu acontecendo saiu saindo existe estou voce vc bot vigia favor
aqui ali la tudo nada site link noticia noticias novo nova novos novas me manda mandar ve ver pesquisa pesquisar""".split())


def extrair_palavras(frase: str) -> list[str]:
    return [w for w in norm(frase).split() if len(w) >= 3 and w not in STOP]


def checar_assunto(frase: str, dias: int = 7) -> str:
    pal = extrair_palavras(frase)
    if not pal:
        return "🛡️ Escreva uma frase ou assunto para eu checar nas fontes de notícias (ex.: <i>concurso Dracena</i>)."
    q = urllib.parse.quote_plus(f"{' '.join(pal[:6])} when:{dias}d")
    url = f"https://news.google.com/rss/search?q={q}&hl=pt-BR&gl=BR&ceid=BR:pt-419"
    try:
        itens = _parse_feed(fetch_text(url, timeout=20))
    except Exception as exc:
        return f"🛡️ Não consegui consultar as notícias agora ({esc(str(exc)[:80])})."

    if not itens:
        return (
            f"🛡️ <b>Checagem ({dias} dias):</b> <i>{esc(' '.join(pal[:6]))}</i>\n\n"
            "❌ Nenhuma notícia confirmada encontrada nos portais nesse período.\n"
            "<i>Isso não prova que é mentira, mas ainda não há confirmação pública na imprensa.</i>"
        )

    linhas = [f"🛡️ <b>Checagem ({dias} dias):</b> <i>{esc(' '.join(pal[:6]))}</i> — <b>{len(itens)} resultado(s)</b>\n"]
    for it in itens[:6]:
        linhas.append(
            f'📰 <a href="{esc(it["link"])}"><b>{esc(it["titulo"])}</b></a>'
            + (f"\n🕒 {esc(it['data'])}" if it.get("data") else "")
        )
    return "\n\n".join(linhas)
