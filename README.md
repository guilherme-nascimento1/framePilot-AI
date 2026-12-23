# FramePilot AI — MVP 0.1

Editor de vídeo com IA + CapCut. **Não tem tela**: você conversa com o **Claude** em português, e ele usa as
ferramentas desta pasta para ler o seu roteiro, ouvir a narração e montar a linha do tempo do vídeo.

Serve para dois tipos de trabalho:

- **Vídeos** (longos, com narração e muitas cenas): o Claude lê as instruções de cada cena, encontra o
  instante exato de cada frase na narração (Whisper) e monta a timeline.
- **Reels, cortes e vídeos curtos**: o mesmo caminho, com narração curta, poucas cenas e formato vertical
  (1080×1920).

---

## O que você precisa ter

| Item | Para quê | Custo |
|---|---|---|
| Computador com **Windows 10 ou 11** | rodar tudo | — |
| Conta no **Claude** com plano pago (Pro ou Max) | é com ele que você conversa | pago |
| **Claude Code** | o Claude conseguir mexer nesta pasta | grátis (usa sua conta) |
| **Python 3.12** | as ferramentas são feitas nele | grátis |
| **FFmpeg** | ler duração e formato de vídeos e áudios | grátis |
| **CapCut** (versão para computador) | abrir e finalizar o vídeo | grátis |
| Placa de vídeo NVIDIA (opcional) | deixa a transcrição bem mais rápida | — |

## Instalação, passo a passo

**1. Baixar este projeto.** Nesta página do GitHub, clique no botão verde **Code → Download ZIP**.
Extraia o ZIP em uma pasta fácil, por exemplo `C:\FramePilot`.

**2. Instalar o Python.** Entre em python.org/downloads, baixe o **Python 3.12** e execute o instalador.
⚠️ Na primeira tela, marque a caixinha **"Add python.exe to PATH"** antes de clicar em *Install Now*.

**3. Instalar o CapCut.** Baixe a versão para computador em capcut.com e instale normalmente. Abra uma vez
e entre na sua conta.

**4. Instalar o Claude Code.** Abra o menu Iniciar, procure **PowerShell**, abra e cole:

```
irm https://claude.ai/install.ps1 | iex
```

Feche e abra o PowerShell de novo. Se algo der errado, siga o guia oficial em
docs.claude.com (procure por "Claude Code").

**5. Instalar o FramePilot.** Dentro da pasta extraída, dê dois cliques em **`install.bat`**. Ele cria o
ambiente, instala o que falta e, se não houver FFmpeg, instala também. Espere aparecer
"Instalação concluída". Na primeira vez pode demorar alguns minutos.

**6. Abrir o Claude na pasta.** Abra a pasta no Explorador de Arquivos, clique na barra de endereço, digite
`powershell` e tecle Enter. Na janela que abrir, digite:

```
claude
```

Faça o login com a sua conta Claude quando ele pedir. Pronto: agora é só conversar.

## Como usar (exemplos do que pedir)

Fale normalmente, como com uma pessoa. Alguns exemplos:

- *"Crie um projeto chamado Meu Vídeo e importe todas as mídias da pasta D:\Videos\MeuVideo."*
- *"Leia este roteiro, ouça a narração narracao_01.mp3 e monte a timeline com os tempos reais."*
- *"Quais cenas ficaram com baixa confiança? Mostre o trecho que o Whisper ouviu."*
- *"Faça um projeto vertical 1080×1920 com 6 cenas de 2 segundos."*

## Como escrever as instruções de cada cena

Uma cena por número: a frase que será falada, uma seta e o arquivo que aparece. O resto é opcional.

```
Áudio 1 · narracao_01.mp3
Música: trilha_ambiente bem baixinha desde o primeiro segundo.

1. "Primeira frase da narração..." → imagem_abertura.jpg.
   Texto: TÍTULO DA CENA.
   Efeito: zoom lento.
2. "Segunda frase da narração..." → video_cena_02.mp4.
   Transição: fade preto.
```

Entende: arquivo de áudio, frase narrada, arquivo visual, texto na tela, música (volume e remoção), efeito
sonoro, movimento (`zoom lento`, `zoom out`, `pan`, `parado`) e transição (`fade preto`, `dissolve`, `corte`).
Você pode omitir a extensão dos arquivos. Se um arquivo não for encontrado, a cena é criada como
**pendente** e o Claude avisa.

## O que já funciona e o que ainda não

| Recurso | Estado |
|---|---|
| Criar, abrir, salvar e fazer backup de projetos | Funciona |
| Biblioteca de mídias (importa por referência: nada é copiado, movido ou apagado) | Funciona (FFmpeg necessário para duração e formato) |
| Ler as instruções de cena | Funciona, por regras (não é IA) |
| Alinhar a narração com o roteiro (Whisper, local) | Funciona; cada cena entra no instante real da fala, com nota de confiança |
| Montar a timeline | Funciona. Sem a narração, os tempos são **estimados** pela contagem de palavras |
| **Exportar para o CapCut** | **Ainda não.** Só existe o ponto de ligação em `integrations/capcut.py` |
| DaVinci Resolve, Premiere | Planejado, não implementado |
| Tela / interface gráfica | Não há: o uso é pelo Claude |

Ou seja: nesta versão o resultado é a **timeline calculada** (cenas, tempos, textos, efeitos). Passar isso
para o CapCut é o próximo passo do projeto.

## Dúvidas comuns

- **"python não é reconhecido"**: o Python foi instalado sem a caixinha *Add to PATH*. Desinstale e instale de novo marcando-a.
- **O Whisper baixa um arquivo grande na primeira vez**: é normal (são os modelos de transcrição). Depois fica guardado.
- **Sem placa NVIDIA**: funciona, só é mais lento.

---

## Para quem é técnico

```
core/           regras sem interface: project_manager, asset_manager, media_analyzer,
                prompt_parser, timeline_engine, aligner, alignment_service
models/         dataclasses: project, media, clip, track, timeline
integrations/   ffmpeg e whisper (reais); capcut, llm (pontos de extensão)
database/       SQLite (configurações e projetos recentes)
tests/          pytest
```

Testes: `.venv\Scripts\python -m pytest`. Os que dependem de Whisper/voz do Windows são pulados se faltar o
modelo. Os dados ficam em `%APPDATA%\FramePilotAI\framepilot.db` (ou em `FRAMEPILOT_HOME`) e cada projeto em
`<pasta>\<nome>\project.json`.
