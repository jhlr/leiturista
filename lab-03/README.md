# Lab 3 — Luminus / Leiturista: Versão Final, Pós-Processamento, GPU DirectML e MLOps

Este diretório consolida **tudo o que foi desenvolvido e validado após a finalização do Lab 2** até o fechamento do ciclo do projeto **Leiturista**. Todo o código e as dependências (`src/leiturista/`, `data/`, `models/` e `reports/`) acompanham o repositório Git completo da entrega.

- Ficha de arquitetura final: [`ARQUITETURA.md`](ARQUITETURA.md)
- Código executado do zero com saídas visíveis: [`lab03.ipynb`](lab03.ipynb) (e script equivalente [`lab03.py`](lab03.py))
- Rótulos, esquema e concordância (kappa de Cohen): [`rotulos/`](rotulos/)
- Declaração obrigatória de uso de IA generativa: [`USO-DE-IA.md`](USO-DE-IA.md)

---

## 1. Evolução pós-Lab 2 (O que mudou até a versão final)

No Lab 2, o gargalo principal identificado era a localização do display em campo (< 21% com o detector genérico) e a latência do pipeline dominada pelo `TrOCR-small` em CPU (93% do tempo, p90 = 11,2 s), além de confusões entre número de série e leitura do visor. Após o Lab 2, o projeto avançou em cinco frentes principais:

1. **Reimportação `neoenergia_amr_v2` com `DET2` (`pp_ocr_v5_mobile_det_visor_onnx`) e correções no Windows (`0070bfe`, `b5f37e2`):**
   - União do detector padrão PP-OCRv5 com o detector fine-tunado de visor (`DET2`, limiar `0.2/0.2`), plugado no `import-distribuidora`.
   - Correção de 5 bugs que impediam o treino local no Windows (`src/leiturista/train.py` e `src/leiturista/artifacts.py`).
2. **Fine-tune v2 dos reconhecedores (`CRNNDigitos` vs `TrOCR-small`):**
   - Retreino de `crnn_dist_v2_ft.pt` sobre o dataset expandido `neoenergia_amr_v2` + âncora UFPR-AMR (`--aug-start 6`), comparado contra `trocr-small-finetuned-distribuidora-v2`.
3. **Aceleração por GPU via DirectML e inversão de leitor (`17d1ee4`):**
   - Ativação de `DmlExecutionProvider` no ONNX Runtime (`PP-OCRv5` e `PP-OCRv6_tiny`) para GPU integrada AMD Radeon no Windows e `resolve_device()` dinâmico em `src/leiturista/models.py`.
   - Inversão da prioridade de leitura para `PP-OCRv6 (GPU DirectML) -> TrOCR fallback (greedy num_beams=1)` e ativação automática de `DET2_ONNX` e `VISOR_CLS` quando presentes em `models/`.
4. **Heurística de leitura × serial e coerência de ocorrências (`17d1ee4`, `533702c`):**
   - Normalização de confusões OCR (`_ocr_to_digits`: `B→8`, `O/D→0`, `S/$→5`, `I/l/|→1`, `Z→2`, `A→4`, `b/G→6`), filtro de especificações elétricas (`ELEC_SPEC_RE`), separação estrita `leitura` (3–6 dígitos, terço superior) vs `serial` (7–14 dígitos numéricos, região da placa).
   - Módulo `src/leiturista/ocorrencias.py` com o catálogo oficial de **62 códigos (`NA` + 61 notas)**, evitando falsos erros em fotos de impedimento (`I100`, `B100`, `D100`, etc.).
5. **Dashboard operacional (`app/monitor.py`) e Observabilidade MLOps (`app/mlops_app.py`):**
   - Dashboard Streamlit operacional para triagem em lote, breakdown de latência, galeria por bucket, inspeção de caixas e exportação CSV.
   - Aplicação separada para MLOps (`app/mlops_app.py`) com benchmark de latência do endpoint BentoML `/predict` e monitoramento de Data/Model Drift via **KS** e **PSI**.

---

## 2. Dataset `neoenergia_amr_v2` e Partição Temporal Sem Vazamento

Reimportação das 7.264 fotos `NA` de `data/FotosNeoenergia` (`docs/2026-10-19_reimport_neoenergia_det2_uniao.md`):

| Configuração | Recortes aceitos | Taxa de localização | Sem crop | `match >= 0,8` |
|---|---:|---:|---:|---:|
| Baseline (`PP-OCRv5` padrão) — v1 | 1.087 | 14,9% | 6.172 | 838 |
| **União (`DET` + `DET2 visor-ft`, `0.2/0.2`) — v2** | **1.479** | **20,4%** | **5.773** (+ 12 borrados) | **1.112** |
| **Ganho líquido** | **+392 (+36,0%)** | **+5,5 p.p.** | **-399 sem crop** | **+274** |

Partição cronológica estrita por lote (`LOTE_SPLIT` em `src/leiturista/distribuidora.py`, verificado em `lab03.ipynb` com **interseção 0** de fotos entre pares):
- `train`: **745** recortes (lotes `200526_0352` e `210526_0335`)
- `valid`: **358** recortes (lote `220526_0408`)
- `test` (inédito): **376** recortes (lote `030726_0121`)

> **Viés de seleção do conjunto de teste:** em `src/leiturista/distribuidora.py` (linha 139), o `import-distribuidora` só aceita um recorte quando `best.match >= 0,5` contra a leitura digitada em campo (`Posicao do medidor lida`, que **não foi conferida na foto**) e nitidez `>= 10,0` (o corte `0,8` da tabela acima é apenas uma faixa de resumo). Logo, as acurácias medidas nos **376 recortes de teste** valem **condicionalmente para o subconjunto onde o detector já localizou o visor** (~20,4% das fotos `NA`), não para o universo bruto sem detecção prévia.

> **Contagem da base bruta:** os 4 CSVs `BaseExtracao_*.csv` somam **13.669 registros** (`3.479 + 3.518 + 3.412 + 3.260`) e **12.340 imagens físicas** em `data/FotosNeoenergia` (números como `11.474`/`11.475` em docs anteriores referiam-se a recortes/registros filtrados em planilhas intermediárias).

---

## 3. Benchmarks de Reconhecimento (v1 vs v2 vs UFPR-AMR)

Avaliação no lote de teste inédito de campo (`neoenergia_amr_v2`, `n = 376` recortes) e âncora controlada (`UFPR-AMR`, `n = 300`):

| Modelo | Exact Match (Campo v2) | Digit Accuracy (Campo v2) | Diagnóstico |
|---|---:|---:|---|
| `CRNNDigitos` v1 (`crnn_lote_ft.pt`) | 39,9% | `n/d` | Treinado na v1 (1.087 recortes). |
| **`CRNNDigitos` v2 (`crnn_dist_v2_ft.pt`)** | **52,1%** | **81,9%** | Ganho significativo vs v1 no McNemar pareado ($n=376$, **$b = 59$** só v2 acertou, **$c = 13$** só v1 acertou, **$p < 0,001$**); preserva **50,0%** *exact* na âncora UFPR-AMR (86,2% *digit-acc*). |
| **`PP-OCRv6_tiny_rec` (produção ONNX)** | **27,1%** *(102/376)* | **88,9%** | Leitor primário em produção (`MeterOCR._rec_recognize`, apenas dígitos). Com `_ocr_to_digits` cai para 25,0% / 86,7% porque letras residuais no recorte viram dígitos extras. |
| `TrOCR-small` fine-tunado (3 épocas) | 16,8% | `n/d` | Overfitting parcial (62M params em 745 amostras: `eval_loss` 2,00→1,76, mas *exact match* caiu 0,148→0,131). |

**Leitura dos resultados:** sob escassez de dados supervisionados de campo, a arquitetura compacta baseada em **CTC** (`CRNNDigitos`, 441.931 parâmetros; e `PP-OCRv6_tiny`, 1,1M parâmetros em ONNX DirectML) superou amplamente o modelo autoregressivo (`TrOCR-small`, 62M), mantendo o `TrOCR` apenas como fallback pontual com `num_beams=1`.

**Ressalva:** o leitor de produção (`PP-OCRv6_tiny_rec`) tem *exact match* de 27,1%, cerca de metade do `CRNNDigitos v2` (52,1%), com *digit-acc* maior (88,9% contra 81,9%). Ele foi escolhido por latência, não por acerto da sequência inteira (ver `ARQUITETURA.md` §5).

### 3.1 Classificadores auxiliares (`scene_medidor`, `scene_legivel`, `visor_cls`)

Métricas medidas nos conjuntos de validação e teste (`docs/2026-10-08_cena_det_e_retest_amarelo.md`):

| Modelo | Tarefa | Métrica Valid | Métrica Test | Observação |
|---|---|---|---|---|
| `scene_medidor.pt` | "Tem medidor?" | AUROC `0,982` / F1 `0,792` | F1 `0,458` (P `0,550`, R `0,393`) | Classe `sem_medidor` rara (`n=28` no test), rótulo fraco. |
| `scene_legivel.pt` | "Display legível?" | F1 `0,855` (P `0,880`, R `0,831`) | F1 `0,790` (P `0,821`, R `0,762`) | Classe `ilegivel` (`n=327` no test), rótulo fraco. |
| `visor_cls.pt` | "Qual caixa é o visor?" | Top-1 `0,991` (`n=109`) | **Top-1 `0,982`** (`n=110`) | Regra antiga ("mais dígitos"): `0,550` (valid) / `0,455` (test). |

---

## 4. Rótulos e Concordância (`rotulos/` — Kappa de Cohen)

O diretório [`rotulos/`](rotulos/) contém o esquema atualizado ([`rotulos/esquema.md`](rotulos/esquema.md)), o plano estratificado ([`rotulos/plano.csv`](rotulos/plano.csv)) e **5.622 fotos rotuladas** ([`rotulos/rotulos.csv`](rotulos/rotulos.csv)), além da consolidação de cena em `data/medidorseparados_labels.csv` (**3.063 fotos**: `medidor` 610, `medidoruim` 2.187, `ntem` 266).

### 4.1 Dupla humana às cegas (C3 do enunciado — executada em 2026-12-13)

Os dois rotuladores humanos (`mikael` e `colega`) rotularam, sem ver o rótulo do outro, **50 fotos em dupla** sorteadas no `plano.csv` (300 fotos estratificadas nos 4 lotes; cada pessoa recebeu 174/176 fotos, com 50 em comum). Cálculo por `leiturista rotulos-kappa`; saída em [`reports/kappa_humano_humano.json`](../reports/kappa_humano_humano.json) e pares em [`rotulos/rotulos_concordancia.csv`](rotulos/rotulos_concordancia.csv):

| Escopo | Concordância bruta | Kappa de Cohen |
|---|---:|---:|
| **Geral (3 classes, n = 50 pares)** | **0,820** (41/50) | **0,660** |
| `legivel` (um contra todos) | — | 0,629 |
| `ilegivel` (um contra todos) | — | 0,638 |
| `sem_medidor` (um contra todos) | — | 1,000 |

**Matriz de confusão (linha = `rotulador_1`, coluna = `rotulador_2`):**

| | `legivel` | `ilegivel` | `sem_medidor` |
|---|---:|---:|---:|
| `legivel` | **16** | 3 | 0 |
| `ilegivel` | 6 | **23** | 0 |
| `sem_medidor` | 0 | 0 | **2** |

- **Discordâncias:** 9/50 (18%). Em **7** delas o `colega` marcou `legivel` e o `mikael` marcou `ilegivel`; nas outras **2** o inverso. A discordância é concentrada (um rotulador mais leniente), não aleatória; 5 caem no lote `220526_0408`, 3 no `200526_0352` e 1 no `030726_0121`.
- **Leitura:** 16 pares tiveram os dois como `legivel`; em **15** os dois transcreveram e **as 15 leituras coincidem**. O par restante é o rótulo antigo do lote `valid`, sem dígitos transcritos.
- **Independência dos rótulos:** em **12 dos 50 pares** o rótulo do `mikael` vem da triagem antiga em pastas (`observacao = pasta=...`), anterior às regras 5 e 6 do esquema, e não de uma rotulagem nova às cegas. Esses 12 pares concentram **5 das 9 discordâncias**. O kappa de 0,660 mistura, portanto, rótulos às cegas com rótulos legados; para uma medida limpa, esses 12 pares precisam ser re-rotulados com o esquema atual.
- **Sensibilidade sem os 12 pares legados** (`scripts/kappa_sem_legados.py`, saída em `reports/kappa_sem_legados.json`): n = **38**, concordância **0,895**, kappa geral **0,810** (IC 95% [0,61; 0,95]), `legivel` 0,789 ([0,58; 0,95]) e `ilegivel` 0,792 ([0,59; 0,95]). Isto **não substitui** o resultado de 50 pares: 5 das 9 discordâncias estavam nos pares legados, então excluí-los favorece o número, e 38 pares ficam abaixo dos 50 exigidos. **Os 12 pares não foram re-rotulados por falta de tempo**; está declarado como limitação (§7).
- **Decisão:** no valor pontual todas as classes ficaram **≥ 0,6** (as duas críticas por pouco: `legivel` 0,629 e `ilegivel` 0,638), mas com 50 pares o intervalo é largo: IC 95% por bootstrap do kappa geral **[0,44; 0,85]**, `legivel` **[0,39; 0,83]** e `ilegivel` **[0,41; 0,84]** (`bootstrap_kappa_ic`, 5.000 reamostragens, semente 0). O limite inferior fica abaixo de 0,6, então **a amostra não prova que o esquema está estável**; ela apenas não o reprova. Mantivemos as regras 5 e 6 e registramos que dispensar nova revisão exige mais pares. O kappa humano × humano (0,660) é maior que o humano × LLM (0,324), em amostras diferentes; é compatível com a leitura de que o desacordo do Lab 2 vinha em boa parte da leniência do modelo.

### 4.2 Humano × LLM (medição do Lab 2, mantida como diagnóstico)

Em **688 fotos em comum** rotuladas às cegas por **humano (Mikael)** e **modelo local (Llama-3.2-Vision 11B)**:

| Escopo | Concordância bruta | Kappa de Cohen |
|---|---:|---:|
| **Geral (3 classes)** | **0,562** | **0,324** |
| `legivel` (um contra todos) | — | 0,285 |
| `ilegivel` (um contra todos) | — | 0,239 |
| `sem_medidor` (um contra todos) | — | **0,778** |

**Leitura:** o kappa < 0,6 em `legivel`/`ilegivel` no Lab 2 evidenciou leniência do LLM (276 discordâncias em que o modelo marcou `legivel` e o humano marcou `ilegivel`) e originou as regras 5 e 6 do `esquema.md`. A dupla humana executada em 2026-12-13 (§4.1) mostrou que, entre humanos, a concordância é bem maior. O comando `leiturista rotulos-kappa` foi corrigido em 2026-12-13 (antes quebrava em `rotulos_uniao.csv` e sobrescreveria o `rotulos.csv` da entrega) e agora grava `rotulos_consolidado.csv` e `rotulos_concordancia.csv` sem destruir os arquivos existentes; procedimento em `docs/2026-12-13_rotulagem_dupla_humano_kappa.md`.

---

## 5. Validação da Heurística Serial/Leitura e Coerência de Ocorrências

Comparação qualitativa validada em `docs/2026-11-17_monitor_gpu_e_otimizacao_heuristica_serial.md` (e testada unitariamente em `lab03.ipynb`):

| Amostra | Leitura anterior | Leitura final | Serial anterior | Serial final |
|---|---|---|---|---|
| `exemplo_01.png` | `0178655` (serial roubava leitura) | `017355` | `None` | `4138190` |
| `exemplo_02.png` | `201821` | `204927` | `None` | `None` *(sem gabarito humano salvo para `exemplo_02.png`)* |
| `exemplo_03.png` | `None` | `00234` | `5N21668732` (sujo) | `21668732` |
| `exemplo_04.png` | `88012` (perdia `'B'→'8'`) | `883012` | `None` | `70744075` |

Com `src/leiturista/ocorrencias.py` (**62 códigos**), fotos de impedimento (como `I100` — local fechado ou `B100` — medidor retirado) sem leitura detectada passam a ser classificadas como **Verde (`impedimento_confirmado`)**, reduzindo falsos alertas na triagem.

### 5.1 Triagem semáforo nas 50 fotos da dupla rotulagem (auditoria de 2026-12-13)

O pipeline de produção (`MeterOCR`) foi rodado nas **50 fotos do C3** e a triagem operacional do
dashboard (nota + leitura + legibilidade + nitidez ≥ 25 + confiança ≥ 0,80) foi comparada com a
triagem que a mesma regra produziria a partir da evidência humana (`scripts/matriz_triagem_humana.py`;
procedimento e ressalvas em [`docs/2026-12-13_triagem_amostra_humana.md`](../docs/2026-12-13_triagem_amostra_humana.md)):

| esperado (humano) \ automático | 🟢 verde | 🟡 amarelo | 🔴 vermelho |
|---|---:|---:|---:|
| 🟢 verde | **14** | 4 | 0 |
| 🟡 amarelo | 4 | **4** | 0 |
| 🔴 vermelho | 5 | 15 | **4** |

- **Falso-verde: 9/50 (18,0%; IC95 9,8–30,8%)**; **falso-vermelho: 0/50 (0%; IC95 0–7,1%)**. O
  amarelo é a fila de revisão, então a concordância de bucket (22/50) não é a métrica principal.
- Dos **23 verdes automáticos**, só **1** tem leitura igual à transcrita pelo humano; 16 divergem
  (quase sempre truncada, ex.: `118656 → 11855`) e 6 não têm leitura humana. Nas **15 leituras
  transcritas e concordes pelos dois humanos**, o OCR acertou **1/15** (6,7%).
- O padrão dos falsos-verdes: 5 são `NA` (3 com os dois humanos em `ilegivel` e OCR de 1–3
  dígitos; 2 com leitura do `colega` mas OCR de outro número); 4 são `T181`/`T151`, cujo ramo
  "outra" ignora confiança e nitidez.
- **Leitura:** a semântica de ocorrência está segura no vermelho (0 falso-vermelho, 2/2
  `sem_medidor` em vermelho), mas o verde hoje significa "o OCR achou algum número", não "a
  leitura foi confirmada". A recomendação é exigir 4–6 dígitos e comparar com a leitura de campo
  (R4 de `baseline_triagem.py`) antes do verde, inclusive no ramo "outra".
- **Ressalvas:** amostra de 50 fotos (15 leituras duplamente conferidas), **nenhuma nota de
  impedimento** na amostra, 2 fotos sem metadados de campo (default `NA`) e exact match de 52,1%
  do `neoenergia_amr_v2` medido em recortes — não é comparável ao ponta a ponta da foto inteira.

---

## 6. Observabilidade MLOps: Benchmark `/predict` e Monitoramento de Drift

### 6.1 Benchmark de Latência em Serviço BentoML (`reports/benchmark_latencia.json`, `n = 100` — consolidado em `MLOps_av2`)

| Métrica | Valor (ms) | Interpretação |
|---|---:|---|
| Mínimo (`min_ms`) | 634,3 ms | Fotos nítidas resolvidas direto pelo `PP-OCRv6`. |
| **Mediana (`p50_ms`)** | **3.386,1 ms** | Metade das requisições abaixo de 3,4 s via HTTP em `/predict`. |
| Média (`mean_ms`) | 7.428,3 ms | Puxada pela cauda nos casos que acionam o fallback `TrOCR`. |
| **Percentil 90 (`p90_ms`)** | **18.668,4 ms** | Medido via HTTP em `/predict` com `n=100` no servidor local (`MLOps_av2`); **não é diretamente comparável** aos `11,2 s` do Lab 2 (medidos direto em CPU via `latencia_por_estagio.py` em 60 fotos). |
| Percentil 95 (`p95_ms`) / Máximo | 20.736,0 ms / 38.901,1 ms | **0 erros** em 100 requisições HTTP em `/predict`. |

### 6.2 Monitoramento de Drift (`reports/drift_resultados.json`, maio `n_ref = 100` vs julho `n_prod = 100`)

| Dimensão | Variável | Teste | Estatística | Resultado |
|---|---|---|---|---|
| **Data Drift (Entrada)** | Brilho médio (0–255) | KS | `KS = 0,120` (`p = 0,4695`) | Sem evidência estatística de drift (`significativo = False`; `0,10` é apenas limiar heurístico do painel) |
| **Data Drift (Entrada)** | Contraste / Desvio pixel | KS | `KS = 0,110` (`p = 0,5830`) | Sem evidência estatística de drift (KS crítico para $n=100 \times 100$ é $\approx 0,192$) |
| **Model Drift (Saída)** | Confiança do OCR (0–1) | KS | `KS = 0,050` (`p = 0,9997`) | **Sem evidência estatística de drift** (`significativo = False`) |
| **Model Drift (Saída)** | Função predita (3 classes) | PSI | **`PSI = 0,0041`** | **População Estável** (`leitura_normal`: 50%→52%; `leitura_incerta`: 11%→12%; `sem_leitura_detectada`: 39%→36%) |

**Leitura operacional:** comparando a referência de maio (lotes de treino/validação) com a produção de julho (`030726_0121`), mesmo com pequenas variações de luminosidade e contraste na entrada, a confiança do OCR e a distribuição das classes de saída permaneceram estáveis (`PSI = 0,0041 << 0,10`), não indicando degradação estatística do modelo em produção.

---

## 7. Limitações honestas finais

1. **Dupla rotulagem humano × humano (concluída em 2026-12-13):** 50 pares rotulados às cegas; kappa geral **0,660** (`legivel` 0,629, `ilegivel` 0,638, `sem_medidor` 1,000). Limitações restantes: a amostra de 50 pares é pequena (IC 95% do kappa geral [0,44; 0,85]), 12 dos pares usam rótulo legado do `mikael` e **não foram re-rotulados por falta de tempo** (§4.1; sem eles, n = 38, kappa 0,810, IC 95% [0,61; 0,95]) e o segundo rotulador está registrado com o placeholder `colega`; o número deve ser lido como evidência de que a definição é operacionalizável, não como estimativa precisa.
2. **Cauda de latência (`p90 = 18,67 s`) no `/predict`:** embora `p50` fique em **3,39 s** no benchmark `n=100` (`MLOps_av2`), casos que acionam fallback do `TrOCR` em CPU ainda elevam o `p90` bem acima da meta de 2 s.
3. **Treinamento dedicado do detector para `display` vs `serial`:** ainda depende de futura base anotada de caixas (~300–500 imagens) para substituir a heurística espacial em casos extremos.
