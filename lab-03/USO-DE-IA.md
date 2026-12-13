# Uso de IA generativa neste laboratório (Lab 3 — Versão Final)

Grupo Luminus (Projeto 4). Ferramentas utilizadas na etapa pós-Lab 2 até o encerramento do projeto: **Claude Code** e **Antigravity (Google Deepmind)** em sessão local no repositório `p4`, com leitura/escrita de arquivos e execução verificada de scripts e notebooks no ambiente `.venv`. Método adotado: **desenvolvimento orientado por especificação e evidência reproduzível** — nenhuma métrica, tabela ou comportamento entra no relatório sem saída observada em arquivo JSON/log ou execução direta.

## 1. Registro por tarefa pós-Lab 2

### 1.1 Reimportação `neoenergia_amr_v2` e correção de treino no Windows
- **Especificação:** incorporar o detector fine-tunado (`DET2`, `pp_ocr_v5_mobile_det_visor_onnx` em união com o detector padrão, limiar `0.2/0.2`) no `import-distribuidora`, corrigir bloqueios de treino no Windows e gerar a base v2 particionada cronologicamente por lote.
- **Aceito:** 5 correções em `src/leiturista/train.py` e `src/leiturista/artifacts.py`, script `scripts/run_import_v2.ps1`, expansão da base de 1.087 para **1.479** recortes aceitos (`745 / 358 / 376`), e registro completo em `docs/2026-10-19_reimport_neoenergia_det2_uniao.md`.
- **Descartado / corrigido:** execução síncrona simples no terminal caía no meio do lote (237 crops); substituída por execução desacoplada com log persistente e validação visual em mosaicos `_qa/`.

### 1.2 Fine-tune v2 (`CRNNDigitos` vs `TrOCR-small`)
- **Especificação:** treinar `crnn_dist_v2_ft.pt` (receita do Lab 2 com âncora UFPR-AMR e currículo `--aug-start 6`) e comparar contra `trocr-small-finetuned-distribuidora-v2` na mesma partição de teste (`n=376`).
- **Aceito:** `crnn_dist_v2_ft.pt` com **0,521** *exact match* / **0,819** *digit-acc* no teste v2 (ganho estatisticamente significativo sobre `crnn_lote_ft.pt` com 0,399, McNemar $p < 0,001$); registro do overfitting parcial do TrOCR (16,8% / queda de 0,148 para 0,131).
- **Descartado:** promover o TrOCR fine-tunado para leitor principal de produção.

### 1.3 Aceleração GPU DirectML e otimização de latência (`inference.py` / `models.py`)
- **Especificação:** habilitar GPU integrada AMD Radeon no Windows sem CUDA usando DirectML (`DmlExecutionProvider` no ONNX Runtime e `torch-directml` com fallback seguro em Python 3.14) e eliminar o gargalo do TrOCR em cada recorte.
- **Aceito:** inversão da prioridade de leitura para `PP-OCRv6 (DirectML) -> TrOCR fallback (greedy num_beams=1)`, ativação padrão de `DET2_ONNX` e `VISOR_CLS` quando presentes em `models/`, e criação de `resolve_device()` em `src/leiturista/models.py`.
- **Verificação:** o registro em `docs/2026-11-17_monitor_gpu_e_otimizacao_heuristica_serial.md` mostra ~1,5–2,0 s por foto em lote local. O benchmark HTTP em `/predict` (`n=100`, `reports/benchmark_latencia.json`) deu `p50` = 3,4 s e `p90` = 18,7 s; são medições diferentes e a segunda é a que vale para o serviço.

### 1.4 Heurística de leitura vs serial e coerência de ocorrências
- **Especificação:** impedir que números de série numéricos (7–14 dígitos) fossem eleitos como leitura de consumo (3–6 dígitos), filtrar especificações elétricas (`220V`, `60Hz`), normalizar confusões de OCR (`B->8`, `O->0`, etc.) e integrar as 61 notas de ocorrência do catálogo da distribuidora.
- **Aceito:** `_ocr_to_digits`, `ELEC_SPEC_RE`, `SERIAL_PREFIX_RE`, `_classify` e prioridade espacial em `src/leiturista/inference.py`, além do módulo `src/leiturista/ocorrencias.py` (`CATALOGO_NOTAS` + `avaliar_coerencia`).
- **Descartado:** lógica antiga de `_classify` que exigia letra alfabética para considerar um candidato como `serial` e desempate que escolhia sempre o candidato numérico mais longo.

### 1.5 Dashboards operacionais e observabilidade MLOps (`monitor.py` e `mlops_app.py`)
- **Especificação:** construir dashboard de triagem operacional em Streamlit (`app/monitor.py`), separar a página de benchmark/drift MLOps em aplicação independente (`app/mlops_app.py`) com linguagem clara, gráficos boxplot legíveis, benchmark do `/predict` (`n=100`) e monitoramento KS + PSI (`n=100` vs `n=100`).
- **Aceito:** separação limpa entre `app/monitor.py` (triagem operacional) e `app/mlops_app.py` (observabilidade MLOps), publicação do módulo MLOps no repositório dedicado (`MLOps_av2`) e fechamento do ciclo principal no repositório `leiturista`.
- **Descartado / corrigido:** unificação prematura das duas interfaces em páginas misturadas no mesmo Streamlit; cálculo de PSI com chave ausente (`KeyError: 'contrib'`); texto excessivamente técnico nos cards de KS/PSI.

### 1.6 Consolidação do Lab 3 (`lab-03/`)
- **Especificação:** consolidar `ARQUITETURA.md`, `lab03.py` / `lab03.ipynb` executados do zero com saídas visíveis, `rotulos/` com esquema atualizado e kappa reportado, `README.md` e `USO-DE-IA.md`.
- **Aceito:** execução verificada de `lab03.py` e geração de `lab03.ipynb` com saídas reais do ambiente `.venv`, sem fabricação de métricas ou rótulos.
- **Verificação:** toda métrica citada no `README.md` e na `ARQUITETURA.md` corresponde exatamente às saídas executadas de `lab03.py`, `data/neoenergia_amr_v2/labels.csv`, `lab-03/rotulos/rotulos.csv`, `reports/benchmark_latencia.json`, `reports/drift_resultados.json`, `reports/kappa_humano_humano.json` e `reports/triagem_amostra_humana.json`.

### 1.7 Rotulagem dupla humano × humano e correção do kappa (C3)
- **Especificação:** executar a dupla humana às cegas em 50 fotos do plano de 300, corrigir o comando `rotulos-kappa` (que quebrava em `rotulos_uniao.csv` e sobrescreveria `rotulos.csv`) e fechar o C3 no Lab 3.
- **Aceito:** `merge_and_kappa` não destrutivo (`rotulos_consolidado.csv` + `rotulos_concordancia.csv`), testes em `tests/test_rotulos.py`, 50 pares rotulados por `mikael` e `colega` e kappa geral **0,660** (`legivel` 0,629, `ilegivel` 0,638, `sem_medidor` 1,000). A IA apoiou código e documentação; **os rótulos humanos foram feitos pelas duas pessoas**, sem geração automática.
- **Descartado:** usar o LLM como segundo rotulador para o C3 (mantido apenas como diagnóstico do Lab 2); preencher rótulos ou kappa de forma sintética.

### 1.8 Auditoria da triagem semáforo nas 50 fotos do C3
- **Especificação:** rodar o pipeline de produção (`MeterOCR`) nas 50 fotos com leitura humana conferida, aplicar a regra operacional do dashboard e cruzar o bucket automático com o bucket esperado a partir da evidência humana.
- **Aceito:** `scripts/matriz_triagem_humana.py`, CSV por foto em `data/analise/` (gitignored) e agregado em `reports/triagem_amostra_humana.json`, com método e ressalvas em `docs/2026-12-13_triagem_amostra_humana.md`. Resultado: **0 falso-vermelho**; **9/50 falsos-verdes**; **1/23** verdes com leitura confirmada; **1/15** leituras duplas exatas.
- **Descartado:** alterar a regra de produção ou o esquema de rótulos nesta rodada; o achado ficou como recomendação (exigir 4–6 dígitos e comparar com a leitura de campo, R4) para reprocessamento.
- **Verificação:** números conferidos contra o CSV por foto e o JSON agregado; o notebook `lab03.ipynb` lê o JSON e imprime a mesma matriz.

## 2. Limites impostos pelo grupo ao uso de IA

1. **Nenhuma foto do cliente enviada a APIs externas:** toda triagem, captioning local (Llama-3.2-Vision 11B) e inferência rodaram localmente. Arquivos de imagem da distribuidora permanecem fora do controle de versão (`.gitignore`).
2. **Transparência sobre dados e limitações:** pendências não concluídas são declaradas explicitamente, sem preenchimento artificial. A segunda rotulagem humana, antes pendente, foi concluída em 2026-12-13 (50 pares; kappa 0,660) e está reportada em `lab-03/README.md` §4.1; os rótulos humanos **não** foram gerados por IA.
3. **Reprodutibilidade obrigatória:** nenhum código ou resultado entra na entrega final sem execução real no repositório (`lab03.py` / `lab03.ipynb` executados do zero).

## 3. Registro individual (Etapa Pós-Lab 2 / Lab 3)

| Integrante | Ferramentas | O que pediu | O que aceitou | O que descartou e por quê |
|---|---|---|---|---|
| João Rietra (`jhlr`) *(base Lab 2 herdada)* | Claude Code | Ficha, tabela de formas, D1-D3, E1-E2, L1-L4, plano de treino, conversão de rótulos, revisão do esquema | Estrutura da ficha, correção do esqueleto, calibração só no valid, conversão das fontes de rótulo | Congelar CNN no ajuste fino; comparação ingênua de perda inicial; hipóteses refutadas de desacordo |
| João Rietra (`jhlr`) — Lab 3 | Claude Code | Revisão da entrega do Lab 3 contra o enunciado; correção do prefixo de serial em `_ocr_to_digits`; intervalo de confiança (bootstrap) do kappa; rótulos de drift coerentes com o teste estatístico; ajustes de texto em `README.md` e `USO-DE-IA.md` | Correção do serial com teste que falhava antes (5 falhas) e passa depois; `bootstrap_kappa_ic` com 3 testes; nota sobre 12 pares com rótulo legado; texto de drift e de limitações; ajuste da ficha e do `README.md` ao que foi medido; `scripts/kappa_sem_legados.py` | Editar à mão as saídas do `lab03.ipynb` (foi reexecutado); re-rotular os 12 pares legados (falta de tempo, declarado como limitação no `README.md` §4.1 e §7) |
| Mikael Mulatinho (`mam2`) | Antigravity / Claude Code | Reimport `v2` com `DET2`, aceleração DirectML, correção serial vs leitura, módulo de ocorrências, dashboards `monitor.py` e `mlops_app.py`, entrega consolidada `lab-03/` | Correções de treino Windows, `DET2` + `VISOR_CLS` padrão, inversão `PP-OCRv6 -> TrOCR`, `_ocr_to_digits`, `ocorrencias.py` (62 códigos), `mlops_app.py` separado, `lab03.py`/`lab03.ipynb` executados do zero | `TrOCR` como leitor principal (gargalo >90% e overfitting no v2); exigência de letra no `serial` (roubava leitura do display); mistura de UI MLOps no monitor operacional |

## Declaração

Declaramos que os artefatos entregues em `lab-03/` refletem fielmente o trabalho técnico desenvolvido e verificado pelo grupo após o Lab 2, com apoio de ferramentas de IA generativa sob revisão, execução e responsabilidade integral dos integrantes.
