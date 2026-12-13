"""Matriz verde/amarelo/vermelho nas 50 fotos da dupla rotulagem humana (C3).

Roda o pipeline de produção (`MeterOCR`) nas 50 fotos de
`lab-03/rotulos/rotulos_concordancia.csv`, aplica a regra operacional do dashboard
(`app/monitor.py`: nota de ocorrência + leitura + legibilidade + nitidez + confiança)
e cruza o bucket automático com o bucket que a mesma regra produziria a partir da
evidência humana (classe/leitura de `mikael` e `colega`).

Fotos sem linha nos `BaseExtracao_*.csv` usam o mesmo default do dashboard
(`nota = "NA"`, leitura de campo vazia) e são sinalizadas como `meta_ausente`.

Saídas:
  data/analise/triagem_amostra_humana.csv   por foto (dado do cliente, gitignored)
  reports/triagem_amostra_humana.json       agregado, sem nomes de arquivo

Uso:
    .venv/bin/python scripts/matriz_triagem_humana.py --meta-only
    .venv/bin/python scripts/matriz_triagem_humana.py
    .venv/bin/python scripts/matriz_triagem_humana.py --limit 5
"""

from __future__ import annotations

import argparse
import csv
import json
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from PIL import Image

from leiturista.ocorrencias import (
    NOTAS_IMPEDIMENTO_AUSENCIA,
    NOTAS_LEITURA_REGULAR,
    avaliar_coerencia,
    normalizar_nota,
)

ROOT = Path(__file__).resolve().parent.parent
FOTOS = ROOT / "data" / "FotosNeoenergia"
CONC = ROOT / "lab-03" / "rotulos" / "rotulos_concordancia.csv"
PER_PHOTO = ROOT / "data" / "analise" / "triagem_amostra_humana.csv"
OUT_JSON = ROOT / "reports" / "triagem_amostra_humana.json"

CLASSES = ["legivel", "ilegivel", "sem_medidor"]
BUCKETS = ["verde", "amarelo", "vermelho"]
LAPLACIAN_LEGIBLE = 25.0  # mesmo limiar de src/leiturista/inference.py
CONF_VERDE = 0.80         # default do dashboard (app/monitor.py)

FIELDS = [
    "nome_arquivo", "lote", "nota", "meta_ausente", "categoria_nota", "leitura_sistema",
    "classe_mikael", "leitura_mikael", "classe_colega", "leitura_colega",
    "classe_consenso", "leitura_consenso",
    "bucket_humano", "bucket_humano_mikael", "bucket_humano_colega",
    "bucket_auto_ocorrencias", "bucket_auto_operacional",
    "ocr_leitura", "ocr_serial", "ocr_legivel", "ocr_nitidez", "ocr_confianca",
    "ocr_n_caixas", "leitura_humana_norm", "ocr_leitura_norm", "leitura_exata",
    "flags", "latencia_ms",
]


def digits(s: str | None) -> str:
    """Normaliza para comparação: só dígitos, sem zeros à esquerda."""
    return "".join(c for c in (s or "") if c.isdigit()).lstrip("0")


def load_meta() -> dict[tuple[str, str], dict]:
    """Indexa nota e leitura digitada em campo a partir dos BaseExtracao_*.csv."""
    meta: dict[tuple[str, str], dict] = {}
    for lote_dir in sorted(p for p in FOTOS.iterdir() if p.is_dir()):
        for csv_path in lote_dir.glob("BaseExtracao_*.csv"):
            with open(csv_path, encoding="latin1", newline="") as f:
                for row in csv.DictReader(f, delimiter=";"):
                    foto = (row.get("Foto do medidor") or "").strip()
                    if not foto or foto.lower() in ("nan", "none"):
                        continue
                    meta[(lote_dir.name, foto)] = {
                        "nota": normalizar_nota(row.get("Nota de Leitura Atual")),
                        "leitura_sistema": (row.get("Posicao do medidor lida") or "").strip(),
                        "medidor_sistema": (row.get("Numero do medidor") or "").strip(),
                        "meta_ausente": 0,
                    }
    return meta


def rater(row: dict, nome: str) -> tuple[str, str]:
    if row["rotulador_1"] == nome:
        return row["classe_1"], row["leitura_1"]
    if row["rotulador_2"] == nome:
        return row["classe_2"], row["leitura_2"]
    raise ValueError(f"rotulador {nome!r} ausente em {row['nome_arquivo']}")


def leitura_efetiva(classe: str, leitura: str, outra: str) -> str:
    """Leitura do rotulador; se ele marcou legível sem transcrever, herda a do outro.

    Isso acontece em 1 par legado do lote `valid` (rótulo antigo sem dígitos), em que
    o outro rotulador transcreveu a mesma leitura.
    """
    if classe != "legivel":
        return ""
    return (leitura or "").strip() or (outra or "").strip()


def pred_humano(classe: str, leitura: str) -> SimpleNamespace:
    reading = (leitura or "").strip() or None
    return SimpleNamespace(
        reading=reading if classe == "legivel" else None,
        legible=classe == "legivel",
        sharpness=None,
    )


def buckets(pred, nota: str, leitura_sistema: str) -> tuple[str, str, float]:
    """Retorna (bucket de ocorrencias.py, bucket operacional do monitor, confiança)."""
    res = avaliar_coerencia(pred, nota, leitura_sistema)
    leitura_boxes = [b for b in getattr(pred, "boxes", []) if getattr(b, "field", "") == "leitura"]
    conf = max((b.conf for b in leitura_boxes), default=0.0) if pred.reading else 0.0

    if nota in NOTAS_IMPEDIMENTO_AUSENCIA:
        op = "verde" if pred.reading is None else "amarelo"
    elif nota in NOTAS_LEITURA_REGULAR or nota == "NA":
        nitidez_ok = pred.sharpness is not None and pred.sharpness >= LAPLACIAN_LEGIBLE
        if pred.reading and pred.legible and nitidez_ok and conf >= CONF_VERDE:
            op = "verde"
        elif pred.reading is None:
            op = "vermelho"
        else:
            op = "amarelo"
    else:
        op = "verde" if (pred.reading and pred.legible) else "amarelo"
    return res.bucket, op, round(float(conf), 3)


def matrix(rows: list[dict], row_key: str, col_key: str,
           row_values: list[str], col_values: list[str]) -> dict:
    vals = [[0 for _ in col_values] for _ in row_values]
    for r in rows:
        rv, cv = r[row_key], r[col_key]
        if rv in row_values and cv in col_values:
            vals[row_values.index(rv)][col_values.index(cv)] += 1
    return {"linhas": row_values, "colunas": col_values, "valores": vals}


def acertos_vs(rows: list[dict], coluna_humana: str) -> dict:
    acertos = sum(r[coluna_humana] == r["bucket_auto_operacional"] for r in rows)
    return {"n": len(rows), "acertos": acertos,
            "taxa": round(acertos / len(rows), 4) if rows else None}


def wilson(k: int, n: int, z: float = 1.96) -> list[float] | None:
    """IC 95% de Wilson para uma proporção (mesmo método de baseline_triagem.py)."""
    if n == 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5)
    return [round((c - h) / d, 4), round((c + h) / d, 4)]


def aggregate(rows: list[dict]) -> dict:
    auto = [r["bucket_auto_operacional"] for r in rows]
    acertos = sum(a == b for a, b in zip([r["bucket_humano"] for r in rows], auto))

    com_leitura = [r for r in rows if r["leitura_humana_norm"]]
    comparaveis = [r for r in com_leitura if r["ocr_leitura_norm"]]
    exatos = [r for r in comparaveis if int(r["leitura_exata"]) == 1]
    detectou = [r for r in rows if r["ocr_leitura_norm"]]
    auto_verde = [r for r in rows if r["bucket_auto_operacional"] == "verde"]
    auto_verde_com_leitura = [r for r in auto_verde if r["leitura_humana_norm"]]
    auto_verde_correto = [r for r in auto_verde if int(r["leitura_exata"]) == 1]

    classes = {
        "mikael": dict(Counter(r["classe_mikael"] for r in rows)),
        "colega": dict(Counter(r["classe_colega"] for r in rows)),
        "consenso": dict(Counter(r["classe_consenso"] for r in rows)),
    }
    discordancias_humanas = sum(
        1 for r in rows if r["classe_mikael"] != r["classe_colega"]
    )
    consenso_estrito = [r for r in rows if r["classe_consenso"] != "discordante"]

    falsos_verdes = [r for r in rows
                     if r["bucket_auto_operacional"] == "verde" and r["bucket_humano"] != "verde"]
    verdes_perdidos = [r for r in rows
                       if r["bucket_humano"] == "verde" and r["bucket_auto_operacional"] != "verde"]
    falsos_vermelhos = [r for r in rows
                        if r["bucket_auto_operacional"] == "vermelho" and r["bucket_humano"] != "vermelho"]
    vermelhos_perdidos = [r for r in rows
                          if r["bucket_humano"] == "vermelho" and r["bucket_auto_operacional"] != "vermelho"]

    def _sem_arquivo(r: dict) -> dict:
        return {k: v for k, v in r.items() if k not in ("nome_arquivo", "lote")}

    return {
        "gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "n": len(rows),
        "n_sem_meta": sum(int(r["meta_ausente"]) for r in rows),
        "n_por_lote": dict(Counter(r["lote"] for r in rows)),
        "n_por_categoria_nota": dict(Counter(r["categoria_nota"] for r in rows)),
        "n_por_nota": dict(Counter(r["nota"] for r in rows)),
        "rotuladores": {
            "classes": classes,
            "discordancias_humanas": discordancias_humanas,
            "concordancia_humana_bruta": round(1 - discordancias_humanas / len(rows), 4),
        },
        "matriz_esperado_x_auto": matrix(rows, "bucket_humano", "bucket_auto_operacional",
                                         BUCKETS, BUCKETS),
        "matriz_classe_consenso_x_auto": matrix(rows, "classe_consenso", "bucket_auto_operacional",
                                                CLASSES + ["discordante"], BUCKETS),
        "auto_vs_esperado": {
            "acertos": acertos,
            "taxa": round(acertos / len(rows), 4),
            "falsos_verdes": len(falsos_verdes),
            "verdes_perdidos": len(verdes_perdidos),
            "falsos_vermelhos": len(falsos_vermelhos),
            "vermelhos_perdidos": len(vermelhos_perdidos),
        },
        "sensibilidade_rotulador": {
            "mikael": acertos_vs(rows, "bucket_humano_mikael"),
            "colega": acertos_vs(rows, "bucket_humano_colega"),
        },
        "consenso_estrito": {
            **acertos_vs(consenso_estrito, "bucket_humano"),
            "matriz_esperado_x_auto": matrix(consenso_estrito, "bucket_humano",
                                             "bucket_auto_operacional", BUCKETS, BUCKETS),
            "falsos_verdes": sum(
                1 for r in consenso_estrito
                if r["bucket_auto_operacional"] == "verde" and r["bucket_humano"] != "verde"
            ),
        },
        "leitura": {
            "n_com_leitura_humana": len(com_leitura),
            "n_ocr_detectou": len(detectou),
            "n_comparaveis": len(comparaveis),
            "exatos": len(exatos),
            "taxa_deteccao": round(len(detectou) / len(rows), 4),
            "taxa_exato_entre_com_leitura": round(len(exatos) / len(com_leitura), 4) if com_leitura else None,
            "taxa_exato_entre_comparaveis": round(len(exatos) / len(comparaveis), 4) if comparaveis else None,
        },
        "auto_verde": {
            "n": len(auto_verde),
            "com_leitura_humana": len(auto_verde_com_leitura),
            "com_leitura_humana_correta": len(auto_verde_correto),
            "com_leitura_humana_incorreta": len(auto_verde_com_leitura) - len(auto_verde_correto),
            "sem_leitura_humana": len(auto_verde) - len(auto_verde_com_leitura),
            "taxa_confirmada": round(len(auto_verde_correto) / len(auto_verde), 4) if auto_verde else None,
        },
        "intervalos_95": {
            "falso_verde": wilson(len(falsos_verdes), len(rows)),
            "falso_vermelho": wilson(len(falsos_vermelhos), len(rows)),
            "verde_confirmado": wilson(len(auto_verde_correto), len(auto_verde)),
            "exato_comparaveis": wilson(len(exatos), len(comparaveis)),
            "acerto_esperado": wilson(acertos, len(rows)),
        },
        "divergencias": [_sem_arquivo(r) for r in rows
                         if r["bucket_humano"] != r["bucket_auto_operacional"]],
        "falsos_verdes": [_sem_arquivo(r) for r in falsos_verdes],
        "verdes_perdidos": [_sem_arquivo(r) for r in verdes_perdidos],
    }


def print_report(rel: dict) -> None:
    def _print_matriz(m: dict) -> None:
        print("  " + " " * 12 + " | ".join(f"{c:>8}" for c in m["colunas"]))
        for nome, linha in zip(m["linhas"], m["valores"]):
            print(f"  {nome:<12}" + " | ".join(f"{v:>8}" for v in linha))

    print("\nMatriz bucket esperado (humano) x bucket automático:")
    _print_matriz(rel["matriz_esperado_x_auto"])
    print("\nAuto x esperado:", rel["auto_vs_esperado"])
    print("Consenso estrito:", rel["consenso_estrito"])
    print("Sensibilidade:", rel["sensibilidade_rotulador"])
    print("Leitura:", rel["leitura"])
    print("Auto verde:", rel["auto_verde"])
    print("IC95%:", rel["intervalos_95"])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--meta-only", action="store_true", help="só checa notas/leituras, sem OCR")
    ap.add_argument("--from-csv", action="store_true", help="recalcula o agregado do CSV por foto já existente")
    ap.add_argument("--limit", type=int, default=0, help="processa só as N primeiras fotos")
    args = ap.parse_args()

    rows = list(csv.DictReader(open(CONC, encoding="utf-8")))
    meta = load_meta()
    if args.limit:
        rows = rows[: args.limit]

    def get_meta(lote: str, foto: str) -> dict:
        # Default idêntico ao dashboard quando a foto não tem linha no BaseExtracao.
        return meta.get((lote, foto), {
            "nota": "NA", "leitura_sistema": "", "medidor_sistema": "", "meta_ausente": 1,
        })

    por_nota = Counter(get_meta(r["lote"], r["nome_arquivo"])["nota"] for r in rows)
    por_cat = Counter(avaliar_coerencia(
        SimpleNamespace(reading=None, legible=False),
        get_meta(r["lote"], r["nome_arquivo"])["nota"], "",
    ).categoria_nota for r in rows)
    sem_meta = [r["nome_arquivo"] for r in rows if get_meta(r["lote"], r["nome_arquivo"])["meta_ausente"]]
    print(f"fotos: {len(rows)} | notas: {dict(por_nota)} | categorias: {dict(por_cat)}")
    print(f"sem metadados de campo (default NA): {len(sem_meta)} {sem_meta}")
    if args.meta_only:
        for r in rows:
            m = get_meta(r["lote"], r["nome_arquivo"])
            print(f"  {r['nome_arquivo']} nota={m['nota']} "
                  f"leitura_sistema={m['leitura_sistema']!r} meta_ausente={m['meta_ausente']}")
        return

    if args.from_csv:
        out_rows = list(csv.DictReader(open(PER_PHOTO, encoding="utf-8")))
        rel = aggregate(out_rows)
        OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
        OUT_JSON.write_text(json.dumps(rel, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print_report(rel)
        print(f"\nPer-photo: {PER_PHOTO}")
        print(f"Agregado:  {OUT_JSON}")
        return

    from leiturista.inference import MeterOCR  # import tardio: carrega modelos pesados

    ocr = MeterOCR()
    out_rows: list[dict] = []
    t0 = time.time()
    for i, r in enumerate(rows, 1):
        lote, foto = r["lote"], r["nome_arquivo"]
        m = get_meta(lote, foto)
        classe_m, leitura_m = rater(r, "mikael")
        classe_c, leitura_c = rater(r, "colega")
        leitura_m_ef = leitura_efetiva(classe_m, leitura_m, leitura_c)
        leitura_c_ef = leitura_efetiva(classe_c, leitura_c, leitura_m)
        # Referência primária: classe do mikael; leitura transcrita por qualquer um dos dois.
        leitura_ref = leitura_m_ef or leitura_c_ef
        bucket_h = buckets(pred_humano(classe_m, leitura_ref), m["nota"], m["leitura_sistema"])[0]
        bucket_hm = buckets(pred_humano(classe_m, leitura_m_ef), m["nota"], m["leitura_sistema"])[0]
        bucket_hc = buckets(pred_humano(classe_c, leitura_c_ef), m["nota"], m["leitura_sistema"])[0]

        t1 = time.time()
        try:
            pred = ocr.predict_image(Image.open(FOTOS / lote / foto).convert("RGB"))
            bucket_oc, bucket_op, conf = buckets(pred, m["nota"], m["leitura_sistema"])
            row = {
                "nome_arquivo": foto, "lote": lote, "nota": m["nota"],
                "meta_ausente": m["meta_ausente"],
                "categoria_nota": avaliar_coerencia(pred, m["nota"], m["leitura_sistema"]).categoria_nota,
                "leitura_sistema": m["leitura_sistema"],
                "classe_mikael": classe_m, "leitura_mikael": leitura_m,
                "classe_colega": classe_c, "leitura_colega": leitura_c,
                "classe_consenso": classe_m if classe_m == classe_c else "discordante",
                "leitura_consenso": leitura_ref,
                "bucket_humano": bucket_h,
                "bucket_humano_mikael": bucket_hm, "bucket_humano_colega": bucket_hc,
                "bucket_auto_ocorrencias": bucket_oc,
                "bucket_auto_operacional": bucket_op,
                "ocr_leitura": pred.reading or "", "ocr_serial": pred.serial or "",
                "ocr_legivel": pred.legible,
                "ocr_nitidez": "" if pred.sharpness is None else round(float(pred.sharpness), 2),
                "ocr_confianca": conf, "ocr_n_caixas": len(pred.boxes),
                "leitura_humana_norm": digits(leitura_ref),
                "ocr_leitura_norm": digits(pred.reading),
                "leitura_exata": int(bool(digits(leitura_ref)) and digits(leitura_ref) == digits(pred.reading)),
                "flags": ", ".join(pred.flags), "latencia_ms": round((time.time() - t1) * 1000),
            }
        except Exception as exc:  # mesma decisão do dashboard: erro -> vermelho
            row = {
                "nome_arquivo": foto, "lote": lote, "nota": m["nota"],
                "meta_ausente": m["meta_ausente"], "categoria_nota": "erro",
                "leitura_sistema": m["leitura_sistema"],
                "classe_mikael": classe_m, "leitura_mikael": leitura_m,
                "classe_colega": classe_c, "leitura_colega": leitura_c,
                "classe_consenso": classe_m if classe_m == classe_c else "discordante",
                "leitura_consenso": leitura_ref,
                "bucket_humano": bucket_h,
                "bucket_humano_mikael": bucket_hm, "bucket_humano_colega": bucket_hc,
                "bucket_auto_ocorrencias": "vermelho", "bucket_auto_operacional": "vermelho",
                "ocr_leitura": "", "ocr_serial": "", "ocr_legivel": False,
                "ocr_nitidez": "", "ocr_confianca": 0.0, "ocr_n_caixas": 0,
                "leitura_humana_norm": digits(leitura_ref), "ocr_leitura_norm": "",
                "leitura_exata": 0, "flags": f"ERRO: {exc}",
                "latencia_ms": round((time.time() - t1) * 1000),
            }
        out_rows.append(row)
        if i % 5 == 0 or i == len(rows):
            print(f"{i}/{len(rows)}  {time.time() - t0:.0f}s  {foto}", flush=True)

    PER_PHOTO.parent.mkdir(parents=True, exist_ok=True)
    with open(PER_PHOTO, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(out_rows)

    rel = aggregate(out_rows)
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(rel, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print_report(rel)
    print(f"\nPer-photo: {PER_PHOTO}")
    print(f"Agregado:  {OUT_JSON}")


if __name__ == "__main__":
    main()
