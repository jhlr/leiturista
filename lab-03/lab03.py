# %% [markdown]
# # Lab 3 — Luminus / Leiturista: Arquitetura Final, Pós-Processamento, GPU DirectML e MLOps
#
# Notebook / script executado do zero (`Reiniciar e executar tudo`). Consolida tudo o que foi implementado
# após a finalização do Lab 2 até o encerramento do projeto:
# 1. Reimportação `neoenergia_amr_v2` com `DET2` (`pp_ocr_v5_mobile_det_visor_onnx`) e split temporal sem vazamento.
# 2. Arquitetura final dos modelos (`CRNNDigitos v2`, `DET2`, `visor_cls.pt`, `scene_medidor.pt`, `scene_legivel.pt`) e hardware (`DirectML` + `ONNX Runtime`).
# 3. Verificação dos rótulos (`lab-03/rotulos/rotulos.csv`, `medidorseparados_labels.csv` e kappa de Cohen C3).
# 4. Testes de sanidade da nova heurística de extração (`_ocr_to_digits`, `_classify`, `ELEC_SPEC_RE`) e do módulo de ocorrências (`ocorrencias.py`).
# 5. Triagem semáforo nas 50 fotos da dupla rotulagem humana (falso-verde/falso-vermelho).
# 6. Resultados consolidados de benchmark do endpoint `/predict` e monitoramento de Drift (KS + PSI).

# %%
import csv
import json
import os
from pathlib import Path
from types import SimpleNamespace

import onnxruntime as ort
import pandas as pd
import torch

ROOT = Path.cwd().parent if Path.cwd().name == "lab-03" else Path.cwd()
os.chdir(ROOT)

from leiturista import paths
from leiturista.crnn import CRNNDigitos
from leiturista.inference import (
    DET2_ONNX,
    ELEC_SPEC_RE,
    SERIAL_PREFIX_RE,
    VISOR_CLS,
    MeterOCR,
    _is_mostly_digits_or_numbers,
    _ocr_to_digits,
)
from leiturista.models import resolve_device
from leiturista.ocorrencias import CATALOGO_NOTAS, avaliar_coerencia
from leiturista.rotulos import CLASSES, CONCORDANCIA, bootstrap_kappa_ic, cohen_kappa, merge_and_kappa
from leiturista.sanity import count_params, shape_table

print("ROOT:", ROOT)
print("Device PyTorch resolvido:", resolve_device())
print("ONNX Runtime providers disponíveis:", ort.get_available_providers())
print("DET2_ONNX ativo por padrão:", Path(DET2_ONNX).name if DET2_ONNX else None)
print("VISOR_CLS ativo por padrão:", Path(VISOR_CLS).name if VISOR_CLS else None)

# %% [markdown]
# ## 1. Verificação do Dataset v2 (`neoenergia_amr_v2`) e Partição Temporal Sem Vazamento

# %%
v2_csv = paths.DATA_DIR / "neoenergia_amr_v2" / "labels.csv"
v2_df = pd.read_csv(v2_csv)
print("Total de recortes aceitos (neoenergia_amr_v2):", len(v2_df))
print("Distribuição por split:", v2_df["split"].value_counts().to_dict())

# Extrai identificador da imagem/foto para provar interseção zero entre splits
def _foto_id(img_path: str) -> str:
    return Path(img_path).stem

v2_df["foto"] = v2_df["image"].map(_foto_id)

splits = ["train", "valid", "test"]
for s in splits:
    sub = v2_df[v2_df["split"] == s]
    print(f"  {s:<6} -> recortes: {len(sub):>4} | fotos únicas: {sub['foto'].nunique():>4}")

for i, s1 in enumerate(splits):
    for s2 in splits[i + 1 :]:
        f1 = set(v2_df.loc[v2_df["split"] == s1, "foto"])
        f2 = set(v2_df.loc[v2_df["split"] == s2, "foto"])
        print(f"Interseção {s1} ∩ {s2}: fotos={len(f1 & f2)}")
        assert len(f1 & f2) == 0

# %% [markdown]
# ## 2. Inventário dos Modelos Finais e Sanidade do `CRNNDigitos` (`crnn_dist_v2_ft.pt`)

# %%
modelos_esperados = [
    "pp_ocr_v5_mobile_det_onnx/inference.onnx",
    "pp_ocr_v5_mobile_det_visor_onnx/inference.onnx",
    "pp_ocr_v6_tiny_rec_onnx/inference.onnx",
    "crnn_dist_v2_ft.pt",
    "crnn_lote_ft.pt",
    "crnn_bn128_mix500_cur30.pt",
    "visor_cls.pt",
    "scene_medidor.pt",
    "scene_legivel.pt",
    "trocr-small-finetuned-distribuidora-v2/model.safetensors",
]
for rel in modelos_esperados:
    p = paths.MODELS_DIR / rel
    status = f"OK ({p.stat().st_size / 1e6:.2f} MB)" if p.exists() else "AUSENTE"
    print(f"  {rel:<54} {status}")

x = torch.zeros(1, 1, 32, 128)
m = CRNNDigitos()
tot, tr_ft = count_params(m, False)
_, tr_ext = count_params(m, True)
print(f"\nCRNNDigitos -> parâmetros totais: {tot:,} | ajuste fino: {tr_ft:,} | extração: {tr_ext:,}")
for nome, forma in shape_table(m, x):
    print(f"  {nome:<12} -> {forma}")

# %% [markdown]
# ## 3. Rótulos, Plano de Dupla Rotulagem e Kappa de Cohen (C3)

# %%
rotulos_csv = ROOT / "lab-03" / "rotulos" / "rotulos.csv"
plano_csv = ROOT / "lab-03" / "rotulos" / "plano.csv"
medidor_sep_csv = paths.DATA_DIR / "medidorseparados_labels.csv"

todas = list(csv.DictReader(open(rotulos_csv, encoding="utf-8")))
plano = list(csv.DictReader(open(plano_csv, encoding="utf-8")))
sep_df = pd.read_csv(medidor_sep_csv, sep=";")
rel = merge_and_kappa(ROOT / "lab-03" / "rotulos")

print(f"rotulos.csv: {len(todas)} fotos | por split: "
      f"{ {s: sum(r['split'] == s for r in todas) for s in ('train', 'valid', 'test')} }")
print(f"plano.csv: {len(plano)} fotos ({rel['plano_dupla']} em dupla) | rotuladores: {rel['rotuladores']}")
print(f"medidorseparados_labels.csv: {len(sep_df)} fotos | visível={int(sep_df['llm_meter_visible'].sum())} | legível={int(sep_df['llm_display_readable'].sum())}")

par = [r for r in todas if r["classe_humano"] and r["classe_llm"]]
a, b = [r["classe_humano"] for r in par], [r["classe_llm"] for r in par]
print(f"\nC3a — humano Mikael × Llama-3.2-Vision 11B (rótulos independentes): {len(par)} fotos em comum")
print(f"Concordância bruta: {sum(x == y for x, y in zip(a, b)) / len(par):.3f} | Kappa de Cohen geral: {cohen_kappa(a, b):.3f}")
for c in CLASSES:
    k_c = cohen_kappa([str(x == c) for x in a], [str(y == c) for y in b])
    print(f"  kappa {c:<12}: {k_c:.3f}")

print(f"\nC3b — dupla humana às cegas (Mikael × colega): {rel['pares']} pares")
print(f"Rotuladas: {rel['rotuladas']} fotos | por rotulador: {rel['rotuladas_por_rotulador']} | faltando: {rel['faltando_por_rotulador']}")
print(f"Concordância bruta: {rel['concordancia']:.3f} | Kappa de Cohen geral: {rel['kappa_classe']:.3f}")
for c in CLASSES:
    print(f"  kappa {c:<12}: {rel['kappa_por_classe'][c]:.3f}")
pares_csv = list(csv.DictReader(open(ROOT / "lab-03" / "rotulos" / CONCORDANCIA, encoding="utf-8")))
c1, c2 = [r["classe_1"] for r in pares_csv], [r["classe_2"] for r in pares_csv]
lo, hi = bootstrap_kappa_ic(c1, c2)
print(f"IC 95% (bootstrap de {len(pares_csv)} pares) do kappa geral: [{lo:.3f}, {hi:.3f}]")
for c in ("legivel", "ilegivel"):
    lo_c, hi_c = bootstrap_kappa_ic([str(x == c) for x in c1], [str(y == c) for y in c2])
    print(f"  IC 95% kappa {c:<9}: [{lo_c:.3f}, {hi_c:.3f}]")
print(f"Leitura igual: {rel['leitura_iguais']}/{rel['leitura_pares']} pares legíveis "
      f"({rel['leitura_iguais_preenchidos']}/{rel['leitura_pares_preenchidos']} quando os dois transcreveram)")
print("Matriz de confusão (linha = rotulador_1, coluna = rotulador_2):")
for c1 in CLASSES:
    print(f"  {c1:<12}: " + " | ".join(f"{c2}={rel['matriz_confusao'][c1][c2]:>2}" for c2 in CLASSES))
print(f"Discordâncias ({len(rel['discordancias'])}):")
for d in rel["discordancias"]:
    print(f"  {d['nome_arquivo']} -> {d['rotulador_1']}={d['classe_1']} | {d['rotulador_2']}={d['classe_2']}")

# %% [markdown]
# ## 4. Sanidade da Heurística de Extração (`inference.py`) e Coerência de Ocorrências (`ocorrencias.py`)

# %%
casos_ocr = [
    ("B8012", "Recuperação de 'B' -> '8' em leitura"),
    ("017355", "Visor de 6 dígitos"),
    ("SN:21668732", "Serial com prefixo"),
    ("4138190", "Serial estritamente numérico (7 dígitos)"),
    ("220V 60Hz 15(100)A", "Especificação elétrica (ruído)"),
    ("MEDIDOR BIFASICO", "Texto de carcaça"),
]
print("Testes da heurística de normalização e classificação de caixas:")
for texto, desc in casos_ocr:
    classe = MeterOCR._classify(texto)
    norm = _ocr_to_digits(texto)
    ruido = bool(ELEC_SPEC_RE.search(texto))
    print(f"  {texto:<22} -> class='{classe:<7}' | digits='{norm:<10}' | spec_eletrica={str(ruido):<5} ({desc})")

print(f"\nCatálogo oficial de ocorrências carregado: {len(CATALOGO_NOTAS)} códigos")
cenarios = [
    ("Leitura regular NA confirmada", SimpleNamespace(reading="017355", legible=True), "NA", "017355"),
    ("Leitura regular NA sem leitura (ilegível)", SimpleNamespace(reading=None, legible=False), "NA", "017355"),
    ("Impedimento I100 sem leitura (evidência válida)", SimpleNamespace(reading=None, legible=False), "I100", None),
    ("Impedimento B100 com leitura detectada (revisão)", SimpleNamespace(reading="01234", legible=True), "B100", None),
]
for titulo, pred_mock, nota, reg in cenarios:
    res = avaliar_coerencia(pred_mock, nota, reg)
    print(f"  {titulo:<50} -> bucket={res.bucket:<8} | tipo={res.tipo}")

# %% [markdown]
# ## 5. Triagem Semáforo nas 50 Fotos da Dupla Rotulagem (Falso-Verde / Falso-Vermelho)
#
# O JSON agregado (sem nomes de arquivo) é gerado por `scripts/matriz_triagem_humana.py`; o
# procedimento e as ressalvas estão em `docs/2026-12-13_triagem_amostra_humana.md`.

# %%
triagem_path = ROOT / "reports" / "triagem_amostra_humana.json"
triagem = json.loads(triagem_path.read_text(encoding="utf-8"))
mat = triagem["matriz_esperado_x_auto"]

print(f"Fotos: {triagem['n']} | notas: {triagem['n_por_nota']}")
print(f"Sem metadados de campo (default NA): {triagem['n_sem_meta']} | "
      f"categorias: {triagem['n_por_categoria_nota']}")
print(f"Rotuladores: {triagem['rotuladores']['classes']}")
print("\nMatriz esperado (humano) x automático:")
print("  " + " " * 12 + " | ".join(f"{c:>8}" for c in mat["colunas"]))
for nome, linha in zip(mat["linhas"], mat["valores"]):
    print(f"  {nome:<12}" + " | ".join(f"{v:>8}" for v in linha))

av = triagem["auto_vs_esperado"]
ic = triagem["intervalos_95"]
print(f"\nFalso-verde: {av['falsos_verdes']}/{triagem['n']} (IC95 {ic['falso_verde']}) | "
      f"Falso-vermelho: {av['falsos_vermelhos']}/{triagem['n']} (IC95 {ic['falso_vermelho']}) | "
      f"Verde perdido: {av['verdes_perdidos']}/{triagem['n']}")
print(f"Auto verde: {triagem['auto_verde']}")
print(f"Leitura: {triagem['leitura']}")
cons = triagem["consenso_estrito"]
print(f"Consenso estrito: {cons['acertos']}/{cons['n']} ({cons['taxa']:.1%}) | "
      f"falso-verde {cons['falsos_verdes']}/{cons['n']}")
print("Sensibilidade por rotulador:", triagem["sensibilidade_rotulador"])

# %% [markdown]
# ## 6. Resultados Consolidados Pós-Lab 2 (MLOps Benchmark & Monitoramento de Drift)

# %%
bench_path = ROOT / "reports" / "benchmark_latencia.json"
drift_path = ROOT / "reports" / "drift_resultados.json"

bench = json.loads(bench_path.read_text(encoding="utf-8"))
drift = json.loads(drift_path.read_text(encoding="utf-8"))

print(f"Benchmark /predict (BentoML, n={bench['n']}, erros={bench['erros']}):")
print(f"  min={bench['min_ms']:.1f} ms | p50={bench['p50_ms']:.1f} ms | mean={bench['mean_ms']:.1f} ms | "
      f"p90={bench['p90_ms']:.1f} ms | p95={bench['p95_ms']:.1f} ms | max={bench['max_ms']:.1f} ms")

print(f"\nMonitoramento de Drift (ref={drift['n_referencia']}, prod={drift['n_producao']}):")
for chave in ("ks_brilho", "ks_desvio_pixel", "ks_confianca"):
    item = drift[chave]
    print(f"  {chave:<18} -> KS={item['ks']:.3f} | p-valor={item['p_value']:.4f} | {item['nivel']}")
psi = drift["psi_funcao"]
print(f"  {'psi_funcao':<18} -> PSI={psi['psi']:.4f} | {psi['nivel']}")
for cat, det in psi["detalhes"].items():
    print(f"    {cat:<24}: ref={det['pct_ref']*100:5.1f}% | prod={det['pct_prod']*100:5.1f}% | contrib={det['contrib']:.4f}")
