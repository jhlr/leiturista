# Esquema de rótulos — Luminus / Leiturista (Versão Final, Lab 3)

Unidade: **uma foto inteira**. Cada foto recebe uma `classe` e, quando legível, a `leitura`.
Planilha por rotulador: `nome_arquivo, lote, rotulador, classe, leitura, observacao`. Arquivo final da entrega:
[`rotulos.csv`](rotulos.csv) (colunas na seção "Fontes e arquivo final").
As fotos não ficam no repositório (dado do cliente); os exemplos abaixo são só nomes de arquivo.

## Classes

| Classe | Definição operacional | `leitura` |
|---|---|---|
| `legivel` | Existe um display (LCD, ou tambor/contador mecânico) em que **é possível transcrever a sequência de dígitos** sem adivinhar nenhum dígito. | os dígitos lidos, sem separador, sem o prefixo de item do display (ex.: o "03" à esquerda no Cronos), sem zeros inventados |
| `ilegivel` | Existe medidor na foto, mas **não se transcreve a leitura**: display borrado, apagado, com reflexo ou brilho cobrindo os dígitos, escuro demais, distante demais, coberto por grade/sujeira, ou mostrador analógico de ponteiros. | vazio |
| `sem_medidor` | **Nenhum medidor** identificável na foto (fachada, muro, portão, caixa vazia, objeto qualquer). | vazio |

Regras de desempate (valem para os dois rotuladores):

1. Um dígito duvidoso torna a foto `ilegivel`; não se completa dígito "pelo contexto".
2. Se dá para ver que existe uma caixa/medidor mas o display não aparece (reflexo, sombra, ângulo), é `ilegivel`, não `sem_medidor`.
3. Contador mecânico com todos os dígitos nítidos é `legivel`; dígito intermediário entre dois números (tambor em transição) é `ilegivel`.
4. Foto com vários medidores: rotule o que ocupa mais área; se empatar, o mais nítido.
5. Obstáculo sobre o display (grade, vidro trincado, reflexo cobrindo parte dos dígitos) ou display minúsculo na foto: `ilegivel`, ainda que o resto da foto seja nítido.
6. Divergência entre fontes: referência de avaliação = humano; treino/triagem = união.

## Exemplos-limite (2 por classe)

| Classe | Quase é | Quase não é |
|---|---|---|
| `legivel` | `PSP_EXTRATLEITIMPL_220526_0408_20000000017302980975_000.jpg`: medidor atrás de vidro com reflexo, contador "ELO 2106 D" ainda transcrevível | `PSP_EXTRATLEITIMPL_210526_0335_20000000008052964749_000.jpg`: LCD visível mas o reflexo cobre parte do display; só vale `legivel` se todos os dígitos aparecerem |
| `ilegivel` | `PSP_EXTRATLEITIMPL_030726_0121_20000000016002990371_000.jpg`: display visível, mas pequeno e sem contraste; dígitos não se transcrevem sem chute | `PSP_EXTRATLEITIMPL_030726_0121_20000000004903012106_000.jpg`: barra e reflexo cobrem o display; há medidor, então não é `sem_medidor` |
| `sem_medidor` | `PSP_EXTRATLEITIMPL_220526_0408_20000000018602990282_000.jpg`: caixa de medição com o reflexo do fotógrafo; se o medidor não aparece sob o reflexo, `sem_medidor`, se aparece o contorno, `ilegivel` | `PSP_EXTRATLEITIMPL_030726_0121_20000000000502987344_000.jpg`: grades e medidores muito ao fundo, sem display visível; decidir pela regra 2 |

## Como rotular e calcular concordância

`LEITURISTA_FOTOS_DIR=<pasta das fotos> streamlit run app/rotular.py` (cada integrante vê só o seu bloco;
os 50 pares em dupla são sorteados em `lab-03/rotulos/plano.csv`, com rotuladores diferentes e sem ver o rótulo do outro).
Depois: `leiturista rotulos-kappa` une as planilhas e calcula o kappa de Cohen por classe. Ele grava
`rotulos_consolidado.csv` e `rotulos_concordancia.csv` (pares + discordâncias) e **não sobrescreve** o
`rotulos.csv` da entrega. Kappa < 0,6 em alguma classe obriga a reescrever a definição e registrar a mudança no
`README.md`. Passo a passo em `docs/2026-12-13_rotulagem_dupla_humano_kappa.md`.

## Fontes e arquivo final (`rotulos.csv`)

Duas fontes rotularam a **classe**; a **leitura** vem de uma terceira, o campo.

| Fonte | Quem | Fotos | Observação |
|---|---|---|---|
| `mikael` | humano, triagem em 3 pastas (`medidor`, `medidoruim`, `ntem`) mapeadas para `legivel`, `ilegivel`, `sem_medidor` | 3.063 (lote `220526_0408`) | sem leitura transcrita |
| `llama32v` | Llama-3.2-Vision 11B local, convertido: medidor não visível = `sem_medidor`; visível e display legível = `legivel`; visível e não legível = `ilegivel` | 3.247 (4 lotes) | rótulo fraco, leniente |
| leitura | o leiturista digitou em campo (`Posicao do medidor lida` nos `BaseExtracao_*.csv` de cada lote) | 11.475 | **não foi conferida na foto** |

Colunas de `rotulos.csv`: `nome_arquivo, lote, split, rotulador, classe, classe_humano, classe_llm, leitura, leitura_origem`.

1. `classe` = **união**: `legivel` se pelo menos uma fonte disser `legivel`; senão `ilegivel` se alguma disser `ilegivel`; senão `sem_medidor`. Escolha de recall ("vale tentar ler"), usada para treino e triagem.
2. `classe_humano` e `classe_llm` ficam separadas para trocar a regra sem refazer o arquivo. **Para avaliar um modelo, o rótulo de referência é `classe_humano`** quando existir; a união não é verdade-terreno.
3. `leitura` só é preenchida quando `classe = legivel`, copiada da digitação do leiturista (`leitura_origem = digitada_leiturista`).
4. `split` por lote: treino `200526_0352` e `210526_0335`, valid `220526_0408`, teste `030726_0121`.

## Concordância medida às cegas (kappa de Cohen)

### Dupla humana (C3 do enunciado — executada em 2026-12-13)

Dois rotuladores humanos (`mikael` e `colega`) rotularam, sem ver o rótulo do outro, **50 fotos em dupla** sorteadas no [`plano.csv`](plano.csv) (300 fotos estratificadas nos 4 lotes). Saída em [`rotulos_concordancia.csv`](rotulos_concordancia.csv) e `reports/kappa_humano_humano.json`:

| Escopo | Concordância bruta | Kappa de Cohen |
|---|---:|---:|
| **Geral (3 classes, n = 50)** | **0,820** | **0,660** |
| `legivel` (um contra todos) | — | 0,629 |
| `ilegivel` (um contra todos) | — | 0,638 |
| `sem_medidor` (um contra todos) | — | 1,000 |

Matriz de confusão (linha = `rotulador_1`, coluna = `rotulador_2`):

| | `legivel` | `ilegivel` | `sem_medidor` |
|---|---:|---:|---:|
| `legivel` | 16 | 3 | 0 |
| `ilegivel` | 6 | 23 | 0 |
| `sem_medidor` | 0 | 0 | 2 |

Das 9 discordâncias, **7** são `colega` = `legivel` / `mikael` = `ilegivel` e **2** o inverso. Nos 16 pares em que os dois marcaram `legivel`, 15 tiveram leitura transcrita pelos dois e **as 15 coincidem** (o par restante é o rótulo antigo do lote `valid`, sem dígitos). Todas as classes ficaram **≥ 0,6**, então **o esquema não precisou de nova revisão**; as regras 5 e 6 permanecem.

### Humano × LLM (diagnóstico do Lab 2)

Segunda rotuladora: o Llama-3.2-Vision 11B local, em **688 fotos** em comum com o rotulador humano (Mikael), todas do lote `220526_0408`, ambas as fontes sem ver o rótulo da outra. Concordância bruta: **0,562**.

| Escopo | Kappa de Cohen |
|---|---:|
| Geral (3 classes) | 0,324 |
| `legivel` | 0,285 |
| `ilegivel` | 0,239 |
| `sem_medidor` | 0,778 |

`legivel` e `ilegivel` ficaram abaixo de 0,6, motivando a inclusão das regras 5 e 6 acima. Em 276 das 688 fotos o modelo marcou `legivel` e o humano marcou `ilegivel` (o oposto ocorreu em apenas 1 foto). A dupla humana executada em 2026-12-13 obteve kappa geral 0,660 (todas as classes ≥ 0,6), confirmando que o desacordo era majoritariamente leniência do modelo, não ambiguidade da definição.

## Evolução dos conjuntos pós-Lab 2 (Versão Final)

Após o fechamento do Lab 2, o conjunto de recortes de treino e a base de cena receberam duas expansões no repositório:

1. **Dataset `data/neoenergia_amr_v2` (1.479 recortes aceitos, 2026-10-20):** reimportação das 7.264 fotos `NA` usando a união do detector padrão PP-OCRv5 com o detector fine-tunado de visor (`DET2` — `pp_ocr_v5_mobile_det_visor_onnx`, limiar `0.2/0.2`). Ganho líquido de **+392 recortes (+36%)** em relação à v1 (`1.087 -> 1.479`), com partição cronológica por lote (`train`: 745, `valid`: 358, `test`: 376) e zero vazamento de medidores/fotos entre partições.
2. **Base de cena separada (`data/medidorseparados_labels.csv`):** consolidação das 3.063 imagens triadas em pastas (`medidor`: 610 legíveis, `medidoruim`: 2.187 ilegíveis com medidor, `ntem`: 266 sem medidor) para avaliação dedicada dos classificadores de cena (`scene_medidor.pt` e `scene_legivel.pt`).
