# FramePilot AI — instruções para o Claude

Este projeto **não tem interface gráfica**. A pessoa que usa normalmente **não é técnica**: fale em português
simples, sem jargão, e explique o que fez em poucas frases.

## Como trabalhar
- Use sempre o Python do ambiente: `.venv\Scripts\python`. Se `.venv` não existir, peça para rodar `install.bat`.
- As ferramentas são os módulos de `core/`, `models/`, `integrations/` e `database/` (veja o README, seção
  "Para quem é técnico"). Escreva scripts curtos que os usem; não reimplemente o que já existe.
- Formato das instruções de cena: README, seção "Como escrever as instruções de cada cena".
- Alinhamento com a narração: `core/alignment_service.py` (Whisper local). Sem áudio real, os tempos são
  estimados — diga isso à pessoa.
- Mídias são só referências: **nunca copie, mova ou apague** os arquivos originais da pessoa.

## Seja honesto sobre os limites
- **Exportar para o CapCut ainda não existe** (`integrations/capcut.py` é só um contrato). Não diga que o
  vídeo foi enviado ao CapCut.
- O leitor de instruções é por regras, não é IA.
- Se faltar arquivo, cena fica pendente: avise quais.

## Antes de mudar código
Rode `.venv\Scripts\python -m pytest` e mantenha os testes passando.
