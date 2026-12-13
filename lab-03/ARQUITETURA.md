# Ficha de arquitetura — Luminus / Leiturista (Projeto 4, Lab 3 — Versão Final)

## 1. Decisão apoiada
- **Decisão:** para cada registro de leitura do cliente, emitir a cor **verde / amarelo / vermelho** que orienta a ação do analista sobre a foto:
  - **Verde — regra-alvo:** leitura da foto (4–6 dígitos) compatível com a leitura digitada em campo (`NA`, `L101`, etc.), **ou** ausência de leitura confirmando nota de impedimento/ausência (ex.: `I100` casa fechada, `B100` medidor retirado — módulo `src/leiturista/ocorrencias.py`).
  - **Verde — o que o dashboard implementa hoje:** o OCR achou algum número, com nitidez e confiança acima do limiar, **sem comparar com a leitura de campo**. Por isso o verde ainda não significa "leitura confirmada" (auditoria abaixo).
  - **Amarelo:** divergência parcial, baixa confiança, ou inconsistência entre foto e nota de impedimento — encaminhado para conferência humana.
  - **Vermelho:** foto inválida sem justificativa de impedimento (sem medidor em leitura regular, completamente ilegível, ou nota que exige foto com foto ausente).
- **Unidade:** a foto de um registro operacional (**13.669 registros** nos 4 CSVs `BaseExtracao_*.csv`, **12.340 imagens físicas** em `data/FotosNeoenergia`; volume projetado de 50 a 70 mil fotos/mês).
- **Quem age:** analista de conferência (via CLI, API BentoML `/predict` ou dashboard operacional `app/monitor.py`). **Erro mais caro:** o **falso-verde** (fatura incorreta). Meta operacional: amarelo < 40% do volume.
- **Auditoria da triagem (2026-12-13, 50 fotos do C3):** a implementação do dashboard ainda **não compara a leitura com a de campo** no bucket verde: 9/50 falsos-verdes e apenas 1/23 verdes com leitura confirmada. O verde precisa incorporar a checagem R4 (4–6 dígitos + leitura compatível com a de campo) antes de auto-aprovar; ver `docs/2026-12-13_triagem_amostra_humana.md`. **Resultado frente às metas:** falso-verde **9/50 (18,0%; IC95 9,8–30,8%)** e amarelo **23/50 (46%)**, ou seja, a meta de amarelo < 40% **não foi atingida** e o falso-verde, o erro mais caro, ainda é alto. Amostra pequena, sem nenhuma nota de impedimento.
- **Onde roda (Versão Final):** execução local com aceleração por GPU via **DirectML** (`DmlExecutionProvider` no ONNX Runtime para AMD Radeon Graphics / GPUs Windows sem CUDA e `resolve_device()` em `src/leiturista/models.py`) com fallback automático para CPU. Serviço HTTP em BentoML (`leiturista.service:LeituristaService`) e monitoramento Streamlit (`app/monitor.py`, `app/mlops_app.py`).

## 2. Sub-tarefas
| Sub-tarefa | Aprendida ou regra? | Tipo | Saída | Ativação | Perda | Rótulo |
|---|---|---|---|---|---|---|
| Há medidor na foto? | aprendida | classificação binária | 1 logit | sigmoid | BCE ponderada | fraco (LLM, 3.247) + humano (3.063) |
| O display é legível? | aprendida | classificação binária | 1 logit | sigmoid | BCE ponderada | fraco (LLM) → humano (`medidorseparados_labels.csv`) |
| Onde está o visor? (`DET` + `DET2` união) | aprendida | segmentação (mapa DBNet) | mapa 1×H×W | sigmoid | BCE (hard negatives) + dice | quads do visor (`boxes_v2` + união) |
| Qual caixa é o visor? (`visor_cls.pt`) | aprendida | classificação binária | 1 logit | sigmoid | BCE | candidatos por IoU (~27 mil) |
| **Ler os dígitos (leitor principal rápido)** | **aprendida** | **sequência (CTC)** | T×classes | softmax por passo | CTC | PP-OCRv6 tiny ONNX (DirectML) / `CRNNDigitos v2` (`crnn_dist_v2_ft.pt`) |
| Fallback de leitura difícil (`TrOCR-small`) | aprendida | encoder-decoder ViT | tokens | softmax autoregressivo | Cross-Entropy | `trocr-small-finetuned-distribuidora-v2` (greedy `num_beams=1`) |
| Normalização OCR → dígitos (`_ocr_to_digits`) | **regra** | mapeamento de confusões | string numérica | — | — | `B→8`, `O/D→0`, `S/$→5`, `I/l/|→1`, `Z→2`, `A→4`, `b/G→6` |
| Filtro elétrico e leitura × serial | **regra** | regex + geometria espacial | `leitura` (3–6 díg.) vs `serial` (7–14 díg.) | — | — | `ELEC_SPEC_RE`, `SERIAL_PREFIX_RE`, posição `y` |
| Coerência foto × ocorrência (`ocorrencias.py`) | **regra** | catálogo de 62 códigos (`NA` + 61 notas) | cor + tipo + justificativa | — | — | planilha oficial da distribuidora (`CATALOGO_NOTAS`) |
| Drift e latência em produção (`mlops_app.py`) | **estatística** | KS (contínuas) + PSI (categórica) | p-valor / PSI / p50-p99 | — | — | janela de referência (`n=100`) vs produção (`n=100`) |

## 3. Pipeline final ponta a ponta
```
foto ─▶ rotação (0/90/180/270) ─▶ DET padrão + DET2 visor-ft (união, DirectML) ─▶ filtro ELEC_SPEC_RE
                                                                                         │
        ┌────────────────────────────────────────────────────────────────────────────────┘
        ▼
  visor_cls.pt + prioridade espacial/numérica (3-6 dígitos, terço superior)
        │
        ├──▶ Leitor primário: PP-OCRv6 tiny (ONNX DirectML) ──(vazio)──▶ Fallback: TrOCR (greedy num_beams=1)
        │       (e CRNNDigitos v2 em avaliação/lote)
        ▼
  _ocr_to_digits + separação leitura (3-6 díg.) vs serial (7-14 díg.)
        │
        ▼
  avaliar_coerencia(pred, nota, leitura_registrada) [ocorrencias.py] ─▶ Verde / Amarelo / Vermelho + motivo
```

Alterações arquiteturais decisivas após o Lab 2:
1. **Inversão da ordem de reconhecimento (`inference.py`):** antes `TrOCR or PP-OCRv6` (TrOCR rodava em todos os recortes na CPU); agora `PP-OCRv6 (GPU DirectML) or TrOCR (greedy num_beams=1)`.
2. **Ativação padrão de `DET2_ONNX` e `VISOR_CLS`:** carregados automaticamente quando presentes em `models/`, com `pad` aumentado (`8 -> 12` px) e `DET_UNCLIP` (`1.5 -> 1.6`).
3. **Resolução do roubo de leitura pelo serial:** classificação estrita de 7–14 dígitos como `serial` e 3–6 dígitos como `leitura`, bloqueando especificações elétricas (`220V`, `60Hz`, `15(100)A`) antes da seleção.
4. **Coerência semântica com ocorrências de campo (`ocorrencias.py`):** notas de impedimento (`I100`, `B100`, `D100`, etc.) sem leitura passam a **Verde (Evidência Consistente)** em vez de falso erro.

## 4. Contrato de entrada (por modelo)
| Modelo | Tamanho | Proporção | Normalização | Canais | Execução |
|---|---|---|---|---|---|
| `PP-OCRv5_mobile_det` + `DET2` (`visor-ft`) | lado maior ≤ 960, múltiplo de 32 | preservada | ImageNet | RGB | ONNX DirectML / CPU |
| Cena (`scene_medidor.pt`, `scene_legivel.pt`) | 320×240 | foto em pé 3:4 | ImageNet | RGB | PyTorch (DirectML / CPU) |
| Classificador de visor (`visor_cls.pt`) | 64×192 | recorte ~3:1 | ImageNet | RGB | PyTorch (DirectML / CPU) |
| `PP-OCRv6_tiny_rec` | 48×W | preservada (altura 48) | `[-1, 1]` | RGB | ONNX DirectML / CPU |
| `CRNNDigitos v2` (`crnn_dist_v2_ft.pt`) | **32×128** | squash (~5:1) | `[0, 1]` | cinza | PyTorch (DirectML / CPU) |
| `TrOCR-small` v2 (fallback) | 384×384 | ViT patches | ViT `mean=0.5, std=0.5` | RGB | PyTorch CPU/DML (`num_beams=1`) |

## 5. Espinha dorsal e escolhas de implementação
- **Leitor ONNX primário em produção (`PP-OCRv6 tiny`, 1,1 M):** escolhido como leitor primário de fluxo online por rodar nativamente via `DmlExecutionProvider` (DirectML), eliminando o gargalo de 93% de latência do TrOCR em CPU. **Custo medido (teste `n=376` recortes):** *exact match* **27,1%** (102/376) e *digit-acc* **88,9%**, contra 52,1% e 81,9% do `CRNNDigitos v2`. A escolha foi por latência, não por acerto da sequência inteira, e o `CRNNDigitos v2` só roda em avaliação/lote. Na foto inteira o pipeline acertou a leitura em 1 de 15 fotos transcritas por dois humanos (§5.1 do `README.md`). Integrar o CRNN ao fluxo online, ou calibrar o verde por confiança, é o próximo passo.
- **Leitor profundo próprio (`CRNNDigitos v2`, `0,44 M` parâmetros, `crnn_dist_v2_ft.pt`):** CNN de 4 blocos + GRU bidirecional com `CTCLoss(blank=0)`. Retreinado na v2 (`neoenergia_amr_v2`, 1.479 recortes + âncora UFPR-AMR), alcançou **0,521** de *exact match* e **0,819** de *digit-acc* no lote de teste inédito (`n=376`), mantendo **0,500** no UFPR-AMR.
- **Fallback autoregressivo (`TrOCR-small`, 62 M):** mantido apenas como fallback quando o PP-OCRv6 retorna vazio e reduzido de `num_beams=4` para `num_beams=1`, cortando o custo residual em até 4×.
- **Detectores (`PP-OCRv5 mobile`, 1,2 M + `DET2` fine-tunado):** arquitetura DBNet em ONNX (Apache-2.0); YOLO/Ultralytics descartado por licença **AGPL-3.0**.

## 6. Cabeças e desbalanceamento
- **CRNNDigitos:** `Linear(256 → 11)` por passo (`T = 32`), `CTCLoss(blank=0)`. Necessidade do branco comprovada por dígitos repetidos sequenciais na base real (`99`, `55`, etc.).
- **Classificadores binários (`scene_medidor`, `scene_legivel`, `visor_cls`):** saída 1 logit com `BCEWithLogitsLoss` e `pos_weight` para compensar desbalanceamento (8% sem medidor; 38% ilegível; 10,8% candidatos positivos de visor).
- **Aumento de dados e currículo:** inversão de polaridade (`p=0,4`, pois 41,7% dos recortes reais têm fundo/dígito invertidos), *crop jitter* `±7%`, brilho/contraste e currículo com `--aug-start 6` (evita colapso CTC em brancos nas épocas iniciais).

## 7. Partição temporal sem vazamento (`neoenergia_amr_v2`)
- **Treino:** lotes iniciais (`200526_0352` e `210526_0335`) → **745** recortes.
- **Validação:** lote `220526_0408` → **358** recortes.
- **Teste (inédito):** lote `030726_0121` → **376** recortes.
- **Total:** **1.479** recortes aceitos (ganho de **+36%** sobre os 1.087 da v1), com **0** interseção de medidores ou fotos entre `train`, `valid` e `test` (validado em `lab03.ipynb`). Nota: o filtro de aceitação do `import-distribuidora` exige `best.match >= 0,5` contra a leitura digitada em campo (`src/leiturista/distribuidora.py`).

## 8. Implantação, Observabilidade e MLOps
- **Serviço e Endpoint:** `bentoml serve leiturista.service:LeituristaService --port 3000` expondo `/predict`.
- **Benchmark medido em `/predict` (`scripts/benchmark_endpoint.py`, `n=100`, execução consolidada em `MLOps_av2`):** latência `min = 634,3 ms`, **`p50 = 3.386,1 ms`**, `média = 7.428,3 ms`, `p90 = 18.668,4 ms`, `p95 = 20.736,0 ms`, `max = 38.901,1 ms`, **0 erros**.
- **Monitoramento de Drift (`scripts/drift_monitoring.py` + `app/mlops_app.py`, maio = referência `n=100` vs julho = produção `n=100`):**
  - *Data Drift (Entrada):* Brilho médio `KS = 0,120` (`p = 0,4695`); Contraste/Desvio `KS = 0,110` (`p = 0,5830`) — **sem evidência estatística de drift** (para $n=100 \times 100$, o KS crítico a $\alpha=0,05$ é $\approx 0,192$; o limiar `0,10` no script é apenas um alerta heurístico de painel).
  - *Model Drift (Saída):* Confiança do OCR `KS = 0,050` (`p = 0,9997`, sem significância); Distribuição da função predita `PSI = 0,0041` (população estável: `leitura_normal` 50%→52%, `leitura_incerta` 11%→12%, `sem_leitura_detectada` 39%→36%).
- **Dashboard Operacional (`app/monitor.py`):** triagem visual em lote com breakdown de latência por etapa, barra semáforo, inspeção individual com caixas anotadas, filtro de ocorrências e exportação CSV.

## 9. O que decidimos não fazer na versão final
- **Manter TrOCR como leitor principal:** causava overfitting em `float32` no dataset v2 (`exact_match` caiu de 0,148 para 0,131 mesmo com `eval_loss` caindo) e consumia >90% do tempo de CPU.
- **Treinar novo detector sem rótulos manuais de caixas (`display` vs `serial`):** o pipeline foi estabilizado via união `DET + DET2` + heurística determinística de separação leitura/serial até que exista base anotada de caixas dedicada.
- **Usar YOLO/Ultralytics:** descartado por restrição de licença comercial (AGPL-3.0).
