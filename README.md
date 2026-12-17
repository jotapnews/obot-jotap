# 🤖 obot.jotap — Super Bot Modular Open-Source (100% Gratuito)

Um único bot no Telegram que entra em **qualquer grupo** e deixa você ligar só os módulos que precisa (`/ativar`).

## Módulos incluídos
- **🌍 Vigia Global Multilíngue:** monitora qualquer site, feed RSS/Atom ou Google Notícias, traduz automaticamente para português, deduplica por link + conteúdo e suporta **alertas de queda de preço** (`/preco <url> <valor>`).
- **🕵️ Sherlock Universal:** pente fino em qualquer site ou **PDF encaminhado** no Telegram (1 ficha compacta com `O que aconteceu`, datas `há X dias`, valores, Termômetro PNCP e `/dossie <nome>`).
- **🎥 YouTube & 🎙️ Áudios:** cole qualquer link do YouTube para receber resumo com minutagem, ou encaminhe áudios longos para resumo em 3 tópicos.
- **🛡️ Checador de Boatos:** escreva naturalmente como numa conversa para checar notícias em múltiplos portais.
- **📖 Bíblico & Prof. Bíblico:** acervo completo (28 temas, 45 personagens, 150 diários, 302 histórias) + Bíblia ARA ao vivo sem precisar de chave de IA.
- **🎧 Áudio em tudo (`edge-tts`)**, **👍/👎 aprendizado por grupo**, **🌙 modo silêncio 22h–07h**, **menu dinâmico sempre no rodapé** e **`/painel`** central no privado do dono.

## Como colocar no ar (3 passos)
1. Crie um novo bot no `@BotFather` e copie o token.
2. Suba esta pasta para um repositório no GitHub e adicione o Secret `TELEGRAM_TOKEN` (e opcionalmente `GEMINI_API_KEY` / `GROQ_API_KEY`).
3. Adicione o bot como **Administrador** no grupo desejado e mande `/ativar`.
