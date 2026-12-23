# FramePilot AI — MVP 0.1

Editor de vídeo com IA + CapCut (desktop, Windows 10, PySide6). Esta versão entrega a
**interface funcional**, o gerenciamento de projetos, a biblioteca de mídias, o editor de instruções
com parser básico e a timeline multipista. **Ainda não há IA**: a análise de instruções é feita por
regras (ver "O que é real e o que não é").

## Qual fluxo usar

**Se você vai fazer vídeos (longos, com narração e muitas cenas)**
1. Importe a narração, imagens, vídeos e músicas na **Biblioteca**.
2. No **AI Editor**, escreva uma instrução por cena (frase narrada → arquivo visual, texto, efeito, transição).
3. Marque *Alinhar com Whisper*: cada cena entra no instante real da fala.
4. Ajuste na **Timeline** multipista e confira no preview.

**Se você vai fazer reels, cortes e vídeos curtos**
1. Em **Configurações**, escolha a resolução **1080×1920 (vertical)** e o FPS.
2. Use o mesmo fluxo, com uma narração curta e poucas cenas (instruções mais enxutas, cenas de 1–3 s).
3. Refine na **Timeline**: dividir, redimensionar e o encaixe magnético servem para ritmo de corte.

> Hoje os dois usam o mesmo motor: o que muda é a resolução e a quantidade de cenas. A exportação para o
> CapCut ainda é só um gancho em `integrations/` (veja a tabela abaixo).

## Como executar

1. `install.bat` (uma vez): cria `.venv` e instala PySide6, Pillow e pytest.
2. `run.bat`: abre o aplicativo.
3. FFmpeg (recomendado): `winget install Gyan.FFmpeg`. Sem ele o app abre, mas não lê duração/resolução de
   vídeo e áudio nem gera miniaturas/quadros de vídeo. O app procura o `ffmpeg.exe` na configuração, no PATH
   e no pacote do WinGet. Há um aviso na barra superior e na Biblioteca quando ele não é encontrado.

Testes: `.venv\Scripts\python -m pytest` (103 testes: interface offscreen, mídias reais geradas pelo FFmpeg e Whisper real sobre narração sintetizada com a voz pt-BR do Windows; os testes de Whisper são pulados se faltar modelo/voz).

## Fluxo de uso

1. **Dashboard → Novo projeto**.
2. **Biblioteca → Importar arquivos/pasta**: só referências aos caminhos originais (nada é copiado, movido ou apagado).
3. **AI Editor**: escreva/importe as instruções → *Analisar instruções* → *Gerar timeline* (com "Alinhar com Whisper" marcado). Cenas de baixa confiança ganham um ponto amarelo/vermelho na timeline e o Inspetor mostra o trecho ouvido.
4. **Timeline**: ajuste os clipes; o preview mostra o quadro no playhead.
5. `Ctrl+S` salva. Há salvamento automático (padrão: 60 s) e backup em `backups/` antes de ações importantes
   (renomear, substituir a timeline).

Cada projeto fica em `<pasta de projetos>\<nome>\project.json` (padrão: `Documentos\FramePilot AI\Projetos`).
Configurações e lista de recentes ficam em SQLite (`%APPDATA%\FramePilotAI\framepilot.db`).

## Formato de instruções reconhecido

```
Áudio 1 · N01_introducao.mp3
Música: musica_misterio bem baixinha desde o primeiro segundo.

1. "Brasil. Domingo, trinta e um de maio..." → mapa_rio_galeao.mp4.
   Texto: BRASIL · 31/05/2009.
   Efeito: som_maquina_escrever.
2. "Esse é um Airbus A trezentos e trinta..." → foto_aviao_real.jpg.
   Efeito: zoom lento.
   Transição: fade preto.
```

Reconhece: arquivo de áudio, frase narrada, arquivo visual, texto de tela, música (volume e remoção), efeito
sonoro, movimento (`zoom lento`, `zoom out`, `pan`, `parado`) e transição (`fade preto`, `dissolve`, `corte`).
`Efeito:` com um movimento ou transição conhecidos é tratado como tal; o resto é efeito sonoro. Referências a
arquivos podem omitir a extensão. Arquivos não encontrados na biblioteca geram **aviso**, e o clipe é criado
como **pendente** (tracejado) em vez de ser escondido.

## O que é real e o que não é

| Recurso | Estado |
|---|---|
| Projetos (criar/abrir/salvar/salvar como/renomear/recentes/backup/autosave) | Implementado e testado |
| Biblioteca (importação recursiva por referência, categorias, busca, miniaturas, metadados, ausentes/relink) | Implementado e testado (metadados de vídeo/áudio exigem FFmpeg) |
| Parser de instruções | Por regras. **Não é IA** |
| Alinhamento com Whisper | Implementado e testado com GPU (faster-whisper local): cada cena entra no instante real da fala; confiança por cena (ok / amarela / vermelha / estimada); cache por hash do áudio |
| Geração da timeline | Com "Alinhar com Whisper": tempos reais. Sem ele (ou sem áudio real no disco): **ESTIMADOS por contagem de palavras**, marcados "est." |
| Timeline (mover, redimensionar, sobrepor, dividir, remover, zoom, playhead, encaixe magnético) | Implementado e testado |
| Preview | Compõe imagem/quadro de vídeo (FFmpeg)/texto/zoom/fade no playhead. **Sem áudio e sem renderização final** |
| LLM, CapCut, DaVinci, Premiere | Apenas interfaces/ganchos em `integrations/`; mostram "não implementado" em Configurações |
| Tema claro, outros idiomas | Não implementados (opções desabilitadas) |


## Estrutura

```
app/            janela principal, sidebar, tema, ícones, contexto (estado compartilhado)
ui/             páginas (dashboard, projects, media_library, prompt_editor, timeline_editor,
                preview_player, settings) e components/
core/           regras sem interface: project_manager, asset_manager, media_analyzer,
                prompt_parser, timeline_engine, autosave
models/         dataclasses puras: project, media, clip, track, timeline
integrations/   ffmpeg (real); capcut, whisper, llm (pontos de extensão)
database/       SQLite (configurações, recentes)
tests/          pytest
```

A timeline é uma estrutura de dados independente da interface (`models/timeline.py`); o widget só
desenha e chama os métodos do modelo.

## Atalhos

`Ctrl+N` novo · `Ctrl+O` abrir · `Ctrl+S` salvar · `Ctrl+Shift+S` salvar como · `F2` renomear ·
Timeline: `Delete` remove · `Ctrl+clique` multisseleção · `Ctrl+A` seleciona tudo · `Ctrl+roda` zoom ·
`←/→` ajuste fino (0,1 s; `Shift` = 1 s) · `Esc` cancela arraste.
