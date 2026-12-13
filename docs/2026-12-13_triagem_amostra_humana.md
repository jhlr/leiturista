# Triagem verde/amarelo/vermelho nas 50 fotos com leitura humana conferida

**Data:** 2026-12-13
**Pergunta:** como a triagem semáforo do dashboard (`app/monitor.py`) se comporta nas 50 fotos
da dupla rotulagem humana do C3, e o bucket **verde** pode ser auto-aprovado com segurança?
**Resposta curta:** a regra de ocorrência está segura do lado do vermelho (**0 falso-vermelho**),
mas o verde é permissivo: **9/50** verdes automáticos não deveriam ser auto-aprovados e, dos
**23** verdes, apenas **1** tem leitura igual à transcrita pelo humano. O gargalo é o verde não
comparar a leitura detectada com a leitura esperada (e aceitar leituras de 1–3 dígitos).

## 1. Amostra e referência

As 50 fotos são exatamente as do C3 (`lab-03/rotulos/rotulos_concordancia.csv`), sorteadas nos
4 lotes. A composição de notas é:

| Nota | Fotos | Categoria da regra |
|---|---:|---|
| `NA` | 32 | leitura regular |
| `T181` | 10 | outra (exige foto; não é leitura regular) |
| `P111` | 4 | leitura regular |
| `T111` | 2 | outra |
| `L101` | 1 | leitura regular |
| `T151` | 1 | outra |
| **Total** | **50** | **37 leitura / 13 outra / 0 impedimento** |

Não há nenhuma nota de impedimento/ausência (`I100`, `B100`, etc.) nesta amostra; o ramo
"impedimento sem leitura = verde" não foi exercitado.

Duas fotos não têm linha nos `BaseExtracao_*.csv`
(`..._030726_0121_20000000019953007426_001.jpg` e `..._220526_0408_20000000019402969933_000.jpg`).
Para elas foi usado o mesmo default do dashboard: `nota = "NA"` e leitura de campo vazia.

Referência humana:

- **Primária:** classe do `mikael` e leitura transcrita por qualquer um dos dois rotuladores.
  Nos 9 pares em que a classe diverge, vale a do `mikael`.
- **Sensibilidade:** refazer com a classe do `colega` e restringir ao **consenso estrito**
  (41 fotos em que os dois concordam na classe).
- **Leitura de referência:** a transcrita pelo humano. A coluna `Posicao do medidor lida` do
  `BaseExtracao` **não foi conferida na foto** e só é usada como contraponto.

Classes humanas (50 fotos): `mikael` 18 `legivel` / 30 `ilegivel` / 2 `sem_medidor`;
`colega` 23 / 25 / 2; consenso estrito 16 `legivel` / 23 `ilegivel` / 2 `sem_medidor` / 9
discordantes.

## 2. Método

1. `MeterOCR.predict_image` em cada uma das 50 fotos (`src/leiturista/inference.py`).
2. **Bucket automático:** regra operacional do dashboard (`app/monitor.py`, default
   `conf_verde = 0,80`), que combina nota, leitura detectada, `legible`, nitidez
   (`Laplaciano ≥ 25`) e confiança:
   - impedimento: sem leitura → verde; com leitura → amarelo;
   - leitura regular: leitura + legível + nítido + confiança ≥ 0,80 → verde; sem leitura →
     vermelho; resto → amarelo;
   - outra nota: leitura + legível → verde; resto → amarelo.
3. **Bucket esperado (humano):** a mesma função `avaliar_coerencia`, alimentada com a
   classe/leitura humana no lugar da predição do OCR. Ou seja, é a cor que a regra produziria
   se a evidência humana fosse a entrada.
4. **Leitura:** comparação dos dígitos normalizados (sem zeros à esquerda) entre OCR e humano.
   O subconjunto mais limpo são as **15 leituras transcritas e concordes pelos dois humanos**.

O script replica a regra do dashboard de propósito (o app não expõe a função); qualquer mudança
em `app/monitor.py` precisa ser refletida em `scripts/matriz_triagem_humana.py` antes de repetir.

## 3. Matriz principal

Linhas = bucket esperado a partir do humano; colunas = bucket automático:

| esperado (humano) \ automático | 🟢 verde | 🟡 amarelo | 🔴 vermelho |
|---|---:|---:|---:|
| 🟢 verde | **14** | 4 | 0 |
| 🟡 amarelo | 4 | **4** | 0 |
| 🔴 vermelho | 5 | 15 | **4** |

Distribuições: esperado **18 verde / 8 amarelo / 24 vermelho**; automático
**23 verde / 23 amarelo / 4 vermelho**.

- **Concordância de bucket:** 22/50 (44%). Este número **não** é a métrica principal: o amarelo
  é a fila de revisão humana, não um erro.
- **Falso-verde:** **9/50 (18,0%; IC95 9,8–30,8%)** — o automático auto-aprova o que o humano
  não auto-aprovaria.
- **Falso-vermelho:** **0/50 (0%; IC95 0–7,1%)** — nenhuma foto considerada válida pelo humano
  foi rejeitada automaticamente.
- **Verde perdido (seguro):** 4/50 — o humano considerava legível, mas o automático mandou para
  revisão.
- Dos 4 vermelhos automáticos, **todos** eram esperado vermelho (2 `sem_medidor` + 2 `ilegivel`);
  não houve rejeição automática indevida.

### Consenso estrito (41 fotos em que os dois humanos concordam na classe)

| esperado \ automático | 🟢 verde | 🟡 amarelo | 🔴 vermelho |
|---|---:|---:|---:|
| 🟢 verde | 13 | 3 | 0 |
| 🟡 amarelo | 3 | 4 | 0 |
| 🔴 vermelho | 3 | 11 | 4 |

Concordância 21/41 (51,2%); falso-verde **6/41 (14,6%)**; falso-vermelho **0**. A conclusão não
muda com o rotulador: falso-verde 9/50 com `mikael` e 7/50 com `colega`.

## 4. O verde não confirma a leitura

O verde operacional só exige **alguma** leitura com confiança/nitidez; ele não compara com a
leitura esperada. Resultado:

| Métrica | Valor |
|---|---:|
| Fotos com leitura humana transcrita | 25 |
| Leituras transcritas e concordes pelos dois humanos | 15 |
| OCR retornou alguma leitura | 29/50 (58%) |
| OCR exato nas 15 leituras duplamente conferidas | **1/15 (6,7%; IC95 1,2–29,8%)** |
| OCR exato nas 19 fotos com leitura dos dois lados | 1/19 (5,3%; IC95 0,9–24,6%) |
| OCR exato contando as 25 leituras humanas (inclui "não detectou") | 1/25 (4,0%; IC95 0,7–19,5%) |
| Leitura de campo = leitura humana | 20/25 (80%) |

Dos **23 verdes automáticos**: 17 têm leitura humana, **16 divergem** e só **1** coincide; 6 não
têm leitura humana (falso-verde por definição). Ou seja, **1/23 verdes (4,3%; IC95 0,8–21,0%)
tem leitura confirmada**.

Exemplos de divergência (humano → OCR):

| Humano | Campo | OCR | Diagnóstico |
|---|---|---|---|
| `118656` | `118656` | `11855` | truncou o último dígito |
| `211851` | `211851` | `21185` | truncou o último dígito |
| `033142` | `39236` | `0372` | truncou e o campo também divergia |
| `043969` | — | `6953` | leu outro número/segmento |
| `02931` | `2931` | `02931` | **exato** |

Os 9 falsos-verdes se dividem em:

- **5** são `NA`: 3 com os dois humanos em `ilegivel` e OCR de **1–3 dígitos** (`3`, `107`, `003`);
  2 com o `colega` em `legivel` e o `mikael` em `ilegivel`, mas com OCR de outro número
  (`6953` para `043969`, `802` para `48011`);
- **4** são `T181`/`T151` (ramo "outra"), que ignora confiança e nitidez e aceita qualquer
  leitura + `legible`.

Isso **não contradiz** o exact match de **52,1%** do `neoenergia_amr_v2` (§3 do README): aquele
número é condicional ao recorte em que o detector já localizou o visor (`match >= 0,5` contra a
leitura de campo). Aqui a avaliação é ponta a ponta na foto inteira, sem esse filtro — e a foto
de campo frequentemente tem recibo, placa e outros textos que o OCR também lê.

## 5. Leitura e recomendação

O que está funcionando:

- A semântica da ocorrência está correta no lado conservador: **0 falso-vermelho**, os 2
  `sem_medidor` caíram em vermelho e a maior parte das fotos inválidas foi para o amarelo
  (revisão), não para o verde.
- O amarelo está absorvendo a incerteza como projetado; não é um erro mandar para revisão.

O que precisa de guarda antes de auto-aprovar:

1. **Exigir 4–6 dígitos** para uma leitura de display (hoje o `VISOR_CLS` pode devolver uma caixa
   de 1–3 dígitos e o verde aceita).
2. **Comparar com a leitura de campo** antes do verde (regra R4 de
   `scripts/baseline_triagem.py`): leitura igual ou sufixo/prefixo compatível, além de confiança
   e nitidez. Se o campo estiver errado, o pior caso é mandar para revisão — que é o
   comportamento seguro.
3. **Aplicar a mesma guarda ao ramo "outra"**, que hoje ignora confiança e nitidez.

Sem essa guarda, o verde é apenas "o OCR achou algum número", não "a leitura foi confirmada".
A correção é pequena e mensurável: reprocessar estas 50 fotos com a regra R4 e comparar o
falso-verde antes/depois.

## 6. Limitações

- **n = 50**, com apenas 15 leituras duplamente conferidas e 19 comparações OCR × humano; os
  intervalos de confiança são largos e não há estimativa estável para produção.
- **Nenhuma nota de impedimento** na amostra; o ramo verde-por-impedimento não foi testado.
- **2 fotos sem metadados** de campo; usaram o default `NA` do dashboard.
- A leitura de campo **não foi conferida na foto**; a referência de leitura é o humano.
- A matriz usa o pipeline de produção atual; não compara CRNN, DET2 nem variações de threshold.
- O `colega` ainda é um placeholder de nome; isso não afeta as fotos nem a atribuição.

## 7. Reprodução e arquivos

```powershell
# 1. checagem das notas/leituras de campo (sem OCR)
.venv\Scripts\python.exe scripts\matriz_triagem_humana.py --meta-only

# 2. roda o pipeline nas 50 fotos (grava o CSV por foto e o JSON agregado)
.venv\Scripts\python.exe scripts\matriz_triagem_humana.py

# 3. só recalcula o agregado a partir do CSV já gravado
.venv\Scripts\python.exe scripts\matriz_triagem_humana.py --from-csv
```

- `scripts/matriz_triagem_humana.py` — script da análise.
- `data/analise/triagem_amostra_humana.csv` — uma linha por foto (dado do cliente, **gitignored**).
- `reports/triagem_amostra_humana.json` — agregado sem nomes de arquivo (commitável).
- `lab-03/README.md` §5.1 — resumo na entrega.
- `lab-03/lab03.py` / `lab03.ipynb` — leitura do JSON e impressão da matriz.
