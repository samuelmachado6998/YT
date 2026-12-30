# Curi Shorts

Sistema automático que transforma uma pergunta de curiosidade num YouTube Short animado em 3D, em inglês, com narração, legendas, música e efeitos.
Corre no GitHub Actions, sem o teu computador ligado. Para o instalar, segue [docs/INSTALACAO.md](docs/INSTALACAO.md).

## O que acontece todos os dias

1. **Planear** (1 máquina)
   - Escolhe o tema: primeiro os teus, de `data/topics.txt`, depois um novo de uma categoria que não saiu há pouco tempo.
   - Rejeita temas parecidos com os que já estão no registo.
   - Procura as fontes na Wikipédia. Cada facto do guião tem de trazer uma citação copiada da fonte, e o código confirma que ela existe mesmo.
   - Um segundo pedido ao modelo faz de verificador de factos e pode obrigar a reescrever.
   - Escreve título, guião e storyboard: personagens, ações, câmara, luz, cenário, efeitos e transições de cada cena.
   - Cria a narração, acerta as animações pelas palavras e faz imagens de teste para o modelo rever e corrigir.
2. **Renderizar** (16 máquinas em paralelo): cada uma faz a sua parte dos fotogramas no Blender.
3. **Terminar** (1 máquina): transições, legendas, música, efeitos, exportação, controlo de qualidade, envio para o YouTube e registo.

Se algo falhar, `recover.yml` repete duas vezes só as partes que falharam. À terceira, liberta o tema e abre um *issue*, que o GitHub te envia por e-mail conforme as tuas notificações.

## Pastas

| Pasta ou ficheiro | O que tem |
|---|---|
| `engine/` | Motor 3D: pessoas, anatomia, poses, objetos, cenários, câmara e render |
| `pipeline/` | Tema, pesquisa, guião, storyboard, voz, som, montagem, qualidade, YouTube e registo |
| `pipeline/director_guide.md` | Instruções que o modelo segue para dirigir as cenas |
| `boards/demo_heart.json` | Storyboard completo da demonstração (resumo legível em `docs/DEMO.md`) |
| `config/config.yaml` | Tudo o que podes querer ajustar |
| `data/topics.txt` | A tua lista de temas |
| `data/curi.sqlite` | Registo dos vídeos, criado na primeira execução |
| `.github/workflows/` | Produção diária e recuperação de falhas |
| `scripts/` | Instalação dos modelos e gravação do registo |
| `tests/` | Testes automáticos, sem ligação a serviços externos |

## Ferramentas

| Função | Ferramenta | Custo e licença |
|---|---|---|
| 3D e render | Blender 5.3 (Cycles) | Grátis, GPL. Os vídeos são teus |
| Pessoas | MPFB2 / MakeHuman | Grátis, código GPLv3, modelos CC0 |
| Anatomia, objetos, cenários | Código deste projeto | Original |
| Voz | Kokoro v1.0 | Grátis, Apache 2.0, corre na própria máquina |
| Música e efeitos | Sintetizados por este projeto | Sem amostras nem direitos de terceiros |
| Guião | Gemini API, nível gratuito | Grátis dentro dos limites da Google |
| Mapa da Terra | Natural Earth | Domínio público |
| Letras das legendas | Luckiest Guy | Grátis, ver `assets/fonts/` |

## Custos e limites reais (verificados em dezembro de 2026)

- **GitHub Actions**: grátis em repositórios públicos, com máquinas de 4 processadores. Num repositório privado, a conta gratuita inclui 12 dólares por mês de processamento, em máquinas de 2 processadores. Isso não chega para um vídeo por dia com esta qualidade.
- **Tempo por vídeo**: cerca de 20 a 40 minutos (estimativa a partir dos tempos medidos noutra máquina de 4 processadores).
- **Três vídeos por dia**: cabe no mesmo modelo gratuito, desde que o repositório seja público. O limite mais apertado passa a ser o Gemini.
- **Gemini**: a Google já não publica os limites do nível gratuito; vês os teus no AI Studio. Os textos enviados podem ser usados para melhorar os produtos deles. São só temas e guiões.
- **YouTube**: até 100 envios por dia e por projeto. Um envio por dia fica muito longe do limite.
- **Alternativa paga mais barata**: gerar os clipes com vídeo por IA, como o Gemini Omni Flash, custa cerca de 0,10 dólares por segundo a 720p, ou seja 4 a 5 dólares por vídeo. Fica mais realista, mas a anatomia e as personagens são menos controláveis e este projeto não o inclui.

## O que convém saber

- **Qualidade visual**: é animação 3D feita por código, com personagens reais em 3D. Não tem o acabamento de um estúdio nem de vídeo por IA pago.
- **Temas**: funcionam melhor os que se mostram com pessoas, órgãos, planetas e os objetos e cenários do motor. Um tema impossível de mostrar é rejeitado.
- **Factos**: a verificação reduz muito os erros, mas não os elimina. Os vídeos são publicados sem revisão humana, por isso um erro pode chegar ao público. Para rever antes, usa `privacy: private` em `config/config.yaml`.
- **Monetização**: o YouTube não monetiza conteúdo repetitivo ou feito em série a partir de um modelo. O sistema varia vozes, cores, personagens, cenários e estrutura, mas rever e dar um toque pessoal é a melhor proteção. Nada garante a aprovação.
- **Identificação de IA**: o YouTube pede-a para cenas realistas alteradas ou sintéticas. Animação claramente irreal não precisa. Por isso está desligada; muda-se em `synthetic_media_label`.
- **Saúde**: os vídeos explicam curiosidades e nunca dão conselhos médicos.

## Usar no computador (opcional)

Precisas de Linux, Python 3.13 e FFmpeg.

```bash
python3.13 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
bash scripts/setup.sh
python -m unittest discover tests
python -m pipeline.main local --board boards/demo_heart.json   # várias horas num computador normal
```

O resultado fica em `work/video.mp4`.
