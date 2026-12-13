# Rotulagem em dupla humano × humano e kappa de Cohen (C3 do Lab 2, fechamento no Lab 3)

**Data:** 2026-12-13
**Contexto:** o Lab 2 fechou com o item C3 medido como **humano × LLM** (Mikael × Llama-3.2-Vision,
688 fotos, kappa geral 0,324). O enunciado pede **dois integrantes humanos, às cegas, em 50 fotos**.
O plano de 300 fotos (50 em dupla) sempre esteve em `lab-02/rotulos/plano.csv`; ele foi **executado em 2026-12-13**.
Este documento registra (a) a correção do comando de kappa, que estava quebrado e era destrutivo,
(b) o procedimento para executar a dupla e atualizar a entrega do Lab 3 e (c) o resultado final.

## 1. Bug corrigido em `leiturista rotulos-kappa`

O comando documentado não funcionava:

1. `merge_and_kappa` fazia `glob("rotulos_*.csv")`, o que incluía `rotulos_uniao.csv` (sem a coluna
   `rotulador`) → **`KeyError: 'rotulador'`**.
2. A função gravava em `rotulos.csv`. Ou seja, se não quebrasse, **sobrescreveria as 5.622 fotos da
   entrega** (`rotulos.csv`, união humano × LLM) com apenas as fotos do plano.

Correção em `src/leiturista/rotulos.py`:

- Lê **somente** `rotulos_<rotulador>.csv` para os nomes de rotulador que aparecem no `plano.csv`.
  Arquivos agregados (`rotulos.csv`, `rotulos_uniao.csv`) e rótulos fora do plano são ignorados.
- Escreve dois arquivos novos, **sem tocar em `rotulos.csv`**:
  - `rotulos_consolidado.csv` — um rótulo por foto do plano (o do `rotulador_1`);
  - `rotulos_concordancia.csv` — uma linha por foto em dupla, com os dois rótulos e a coluna `concordam`.
- Aceita `--dir`, `--out-dir` e `--json-out` (permite calcular em `lab-02/rotulos/` e gravar as saídas
  em `lab-03/rotulos/`, sem duplicar planilhas de rótulo).
- Relatório inclui: fotos por rotulador, quantas faltam, concordância bruta, kappa geral, kappa por
  classe (um-contra-todos), **matriz de confusão 3×3**, concordância de `leitura` nos pares legíveis e a
  **lista de discordâncias** para auditoria pós-revisão.

Testes: `tests/test_rotulos.py` (stdlib `unittest`), incluindo um caso com `rotulos_uniao.csv` e um
`rotulos.csv` "sentinela" que não pode ser modificado.

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## 2. Plano para dois rotuladores

O plano antigo tinha `rotulador_1 ∈ {R1..R5}` (60 fotos cada, 50 em dupla) e nunca foi executado.
Em **2026-12-13** ele foi regerado para duas pessoas (mantendo as mesmas 300 fotos sorteadas, só muda
a atribuição), com `colega` como placeholder até o nome real da dupla ser definido:

```powershell
.venv\Scripts\python.exe -m leiturista.cli rotulos-plano --raters mikael,colega --fotos-dir data\FotosNeoenergia
Copy-Item lab-02\rotulos\plano.csv lab-03\rotulos\plano.csv -Force
```

Com 2 rotuladores, `make_plan` produz:

| Item | Valor |
|---|---:|
| Fotos no plano | 300 (75 por lote) |
| Fotos em dupla às cegas | 50 |
| Fotos atribuídas por pessoa | `mikael` 174 / `colega` 176 (150 como `rotulador_1` cada + ~25 como `rotulador_2`) |
| Fotos compartilhadas | 50 |
| Fotos simples (1 rotulador) | 250 |

Observações importantes:

- **Reaproveitamento:** `rotulos_mikael.csv` já tem as 3.063 fotos do lote `220526_0408` (o `valid`).
  O plano sorteia 75 fotos desse lote, mas **só 45 caem na atribuição do Mikael** (as outras 30 foram
  sorteadas como rotulador único do colega). O app conta as 45 e ele precisa rotular **129 novas**.
  Dessas 45, **12 são do bloco de dupla** e vieram da triagem por pastas, **sem transcrição de dígitos**;
  o kappa de classe continua válido, mas a concordância de `leitura` fica calculada nos pares em que os
  dois transcreveram. No resultado final, 16 pares tiveram os dois como `legivel` e 15 tinham leitura dos
  dois; **as 15 coincidem**.
- **Não** use o nome literal `dupla` como rotulador: é o nome do arquivo de pares (`rotulos_dupla.csv`)
  e não identifica uma pessoa. Use o nome real do colega (o placeholder atual é `colega`).
- O plano é o mesmo arquivo em `lab-02/rotulos/plano.csv`; copie para `lab-03/rotulos/plano.csv` após
  gerar (a entrega do Lab 3 é um espelho).

## 3. Execução da rotulagem (às cegas)

Cada pessoa roda o app no seu computador (ou em dois terminais, combinando quem usa qual nome):

```powershell
$env:LEITURISTA_FOTOS_DIR = "data\FotosNeoenergia"
.venv\Scripts\streamlit.exe run app\rotular.py
```

No app: escolher **o próprio nome** na barra lateral; a cada foto, marcar `legivel` (e **digitar os
dígitos**), `ilegivel` ou `sem_medidor`; clicar em **Salvar e próxima**. O arquivo é
`lab-02/rotulos/rotulos_<nome>.csv` e a retomada é automática.

Regras de ouro para a validade do kappa:

1. Ninguém abre a planilha do outro antes de terminar as 50 fotos em dupla.
2. O app só mostra o bloco da pessoa; **não** rode com dois nomes no mesmo arquivo.
3. Use as regras 5 e 6 do `rotulos/esquema.md` (obstáculo sobre o display → `ilegivel`; humano é
   referência de avaliação).
4. O colega envia apenas o `rotulos_<nome>.csv`; não é preciso enviar fotos.

## 4. Cálculo do kappa (não destrutivo)

Com os dois arquivos em `lab-02/rotulos/`:

```powershell
.venv\Scripts\python.exe -m leiturista.cli rotulos-kappa `
  --dir lab-02\rotulos `
  --out-dir lab-03\rotulos `
  --json-out reports\kappa_humano_humano.json
```

Saída real (campos principais; a lista completa das 9 discordâncias está em `rotulos_concordancia.csv`):

```jsonc
{
  "plano": 300,
  "plano_dupla": 50,
  "rotuladores": ["mikael", "colega"],
  "rotuladas_por_rotulador": {"mikael": 174, "colega": 176},
  "faltando_por_rotulador": {"mikael": 0, "colega": 0},
  "fotos_com_algum_rotulo": 300,
  "rotuladas": 300,
  "pares": 50,
  "concordancia": 0.82,
  "kappa_classe": 0.66012084592145,
  "kappa_por_classe": {"legivel": 0.629324546952224, "ilegivel": 0.6376811594202898, "sem_medidor": 1.0},
  "leitura_igual_na_dupla": 0.9375,
  "leitura_pares": 16,
  "leitura_iguais": 15,
  "leitura_pares_preenchidos": 15,
  "leitura_iguais_preenchidos": 15,
  "leitura_igual_preenchida": 1.0,
  "matriz_confusao": {
    "legivel":     {"legivel": 16, "ilegivel": 3,  "sem_medidor": 0},
    "ilegivel":    {"legivel": 6,  "ilegivel": 23, "sem_medidor": 0},
    "sem_medidor": {"legivel": 0,  "ilegivel": 0,  "sem_medidor": 2}
  },
  "discordancias": ["... 9 registros ..."]
}
```

**Resultado:** 50 pares, concordância bruta **0,820** (41/50), kappa geral **0,660**; por classe:
`legivel` **0,629**, `ilegivel` **0,638**, `sem_medidor` **1,000**. Matriz de confusão (linha =
`rotulador_1`, coluna = `rotulador_2`): 16 legível/legível, 3 legível/ilegível, 6 ilegível/legível,
23 ilegível/ilegível, 2 sem/sem. Das 9 discordâncias, **7** são `colega` = `legivel` / `mikael` =
`ilegivel` e **2** o inverso. Nos 16 pares `legivel`/`legivel`, **15/15** leituras transcritas pelos
dois coincidem (o par restante é o rótulo antigo do lote `valid`, sem dígitos).

**Leitura:** todas as classes ficaram **≥ 0,6** (as duas críticas por pouco), então **não foi necessário
revisar o esquema**; as regras 5 e 6 permanecem. O kappa humano × humano é cerca do dobro do humano × LLM
(0,324), em amostras diferentes, o que sustenta que o desacordo do Lab 2 era majoritariamente leniência do
modelo, não ambiguidade da definição. `kappa_classe` é o kappa geral de 3 classes; `kappa_por_classe` é
um-contra-todos; `concordancia` é bruta (proporção de pares iguais).

## 5. Atualização da entrega do Lab 3

Execução concluída em 2026-12-13:

1. ✅ `plano.csv`, `rotulos_mikael.csv` e `rotulos_colega.csv` copiados para `lab-03/rotulos/`
   (os CSVs de rótulo são necessários para reproduzir o cálculo; as fotos continuam fora do repositório).
2. ✅ Comando da seção 4 rodado com `--json-out reports/kappa_humano_humano.json`.
3. ✅ `lab-03/README.md` (§4.1) e `lab-03/lab03.py` / `lab03.ipynb` atualizados com a tabela, a matriz,
   as discordâncias e o texto de estado final; `lab-03/rotulos/esquema.md` e `lab-02/` receberam a nota
   de atualização.
4. ✅ Notebook reexecutado e artefatos commitados.

**Resultado final:** 50 pares completos; concordância **0,820**; kappa geral **0,660**; `legivel` 0,629,
`ilegivel` 0,638, `sem_medidor` 1,000. Nenhuma classe abaixo de 0,6, portanto o esquema foi mantido.
Discordâncias (9): 7 com `colega` = `legivel` / `mikael` = `ilegivel` e 2 no sentido oposto; leitura
15/15 nos pares em que os dois transcreveram.
