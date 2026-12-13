"""Rotulagem do Lab 2 (item C): plano de amostragem, atribuição e kappa de Cohen.

Esquema (lab-02/rotulos/esquema.md): por foto, `classe` ∈ {legivel, ilegivel, sem_medidor} e, quando legível,
`leitura` = os dígitos que o rotulador lê no display. Amostra: `n` fotos estratificadas pelos 4 lotes,
`n_dupla` delas rotuladas por DOIS rotuladores, às cegas (cada um salva a própria planilha).

Uso:
    leiturista rotulos-plano --raters ana,bruno,carla,diego,eva   # rotulos/plano.csv (+ recortes sugeridos)
    streamlit run app/rotular.py                                  # cada integrante rotula o seu bloco
    leiturista rotulos-kappa                                      # une as planilhas + kappa por classe
As fotos NÃO vão para o repositório (dado do cliente): o app lê de LEITURISTA_FOTOS_DIR.

`merge_and_kappa` é NÃO DESTRUTIVO: escreve `rotulos_consolidado.csv` e `rotulos_concordancia.csv` e nunca
sobrescreve o `rotulos.csv` da entrega (união humano × LLM, 5.622 fotos).
"""

from __future__ import annotations

import csv
import random
from collections import Counter
from pathlib import Path

from . import paths
from .distribuidora import LOTE_SPLIT

ROTULOS_DIR = paths.ROOT / "lab-02" / "rotulos"
PLANO = ROTULOS_DIR / "plano.csv"
CLASSES = ("legivel", "ilegivel", "sem_medidor")
CONSOLIDADO = "rotulos_consolidado.csv"
CONCORDANCIA = "rotulos_concordancia.csv"


def make_plan(raters: list[str], fotos_root: Path, n: int = 300, n_dupla: int = 50, seed: int = 42) -> list[dict[str, str]]:
    """Amostra estratificada por lote (n/4 por lote) e atribuição: cada foto a 1 rotulador (round-robin),
    `n_dupla` fotos (distribuídas igualmente entre os lotes) a 2 rotuladores distintos."""
    rng = random.Random(seed)
    lotes = sorted(LOTE_SPLIT)
    per = n // len(lotes)
    chosen: list[tuple[str, str]] = []
    for lote in lotes:
        fotos = sorted(p.name for p in (fotos_root / lote).glob("*.jpg"))
        chosen += [(lote, f) for f in rng.sample(fotos, per)]
    rng.shuffle(chosen)
    dup_per = {lote: n_dupla // len(lotes) + (i < n_dupla % len(lotes)) for i, lote in enumerate(lotes)}
    seen: Counter[str] = Counter()
    rows: list[dict[str, str]] = []
    k = 0
    for lote, foto in chosen:
        dupla = seen[lote] < dup_per[lote]
        seen[lote] += dupla
        r1 = raters[k % len(raters)]
        k += 1
        r2 = raters[(k + len(raters) // 2) % len(raters)] if dupla else ""
        if dupla and r2 == r1:
            r2 = raters[(raters.index(r1) + 1) % len(raters)]
        rows.append({"nome_arquivo": foto, "lote": lote, "split": LOTE_SPLIT[lote], "rotulador_1": r1,
                     "rotulador_2": r2, "dupla": str(int(dupla))})
    return rows


def write_plan(rows: list[dict[str, str]], path: Path = PLANO) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def cohen_kappa(a: list[str], b: list[str]) -> float:
    """Kappa de Cohen entre dois rotuladores (rótulos categóricos)."""
    n = len(a)
    if n == 0:
        return float("nan")
    po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[c] * cb[c] for c in set(a) | set(b)) / n**2
    return float("nan") if pe == 1 else (po - pe) / (1 - pe)


def bootstrap_kappa_ic(a: list[str], b: list[str], n_boot: int = 5000, alpha: float = 0.05,
                       seed: int = 0) -> tuple[float, float]:
    """Intervalo de confiança (percentil) do kappa de Cohen por bootstrap dos pares.

    Com poucos pares (ex.: 50) o kappa pontual é impreciso; o IC mostra se "kappa >= 0,6" se sustenta."""
    n = len(a)
    if n == 0:
        return float("nan"), float("nan")
    rng = random.Random(seed)
    ks: list[float] = []
    for _ in range(n_boot):
        idx = [rng.randrange(n) for _ in range(n)]
        k = cohen_kappa([a[i] for i in idx], [b[i] for i in idx])
        if k == k:  # descarta NaN (amostra em que os dois rotuladores só usam uma classe)
            ks.append(k)
    if not ks:
        return float("nan"), float("nan")
    ks.sort()
    lo = ks[int(alpha / 2 * len(ks))]
    hi = ks[min(int((1 - alpha / 2) * len(ks)), len(ks) - 1)]
    return lo, hi


def _write_csv(path: Path, rows: list[dict[str, object]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def _load_rater(path: Path, plan_files: set[str]) -> dict[str, dict[str, str]]:
    """Lê `rotulos_<rotulador>.csv` guardando só as fotos do plano (o arquivo pode ter milhares de rótulos de
    outras amostras, como `rotulos_mikael.csv`). Rótulo repetido: vale o último."""
    if not path.exists():
        return {}
    out: dict[str, dict[str, str]] = {}
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r.get("nome_arquivo") in plan_files:
                out[r["nome_arquivo"]] = r
    return out


def merge_and_kappa(dir_: Path = ROTULOS_DIR, out_dir: Path | None = None) -> dict[str, object]:
    """Une as planilhas `rotulos_<rotulador>.csv` do plano e calcula o kappa de Cohen.

    NÃO sobrescreve `rotulos.csv` (entrega humano × LLM). Grava, em `out_dir` (default `dir_`):
      - `rotulos_consolidado.csv`: um rótulo por foto do plano, o do `rotulador_1`;
      - `rotulos_concordancia.csv`: uma linha por foto em dupla com os dois rótulos e `concordam`.

    Devolve contagens por rotulador, concordância bruta, kappa geral, kappa por classe (um-contra-todos),
    matriz de confusão e a lista de discordâncias (para auditoria pós-revisão)."""
    dir_ = Path(dir_)
    out_dir = Path(out_dir) if out_dir is not None else dir_
    with open(dir_ / "plano.csv", encoding="utf-8") as f:
        plan = {r["nome_arquivo"]: r for r in csv.DictReader(f)}
    plan_files = set(plan)
    raters = list(dict.fromkeys(
        [r.get("rotulador_1", "") for r in plan.values()] + [r.get("rotulador_2", "") for r in plan.values()]
    ))
    raters = [r for r in raters if r]
    labels = {r: _load_rater(dir_ / f"rotulos_{r}.csv", plan_files) for r in raters}
    # só conta o rótulo se a pessoa foi escalada para aquela foto (o arquivo pode ter milhares de outros rótulos)
    atribuicoes: dict[str, set[str]] = {r: set() for r in raters}
    for nome, p in plan.items():
        if p.get("rotulador_1"):
            atribuicoes[p["rotulador_1"]].add(nome)
        if str(p.get("dupla", "0")) == "1" and p.get("rotulador_2"):
            atribuicoes[p["rotulador_2"]].add(nome)

    final: list[dict[str, object]] = []
    pairs: list[dict[str, object]] = []
    for nome, p in plan.items():
        r1_name, r2_name = p.get("rotulador_1", ""), p.get("rotulador_2", "")
        r1 = labels.get(r1_name, {}).get(nome)
        r2 = labels.get(r2_name, {}).get(nome) if r2_name else None
        if r1 is not None:
            final.append({"nome_arquivo": nome, "lote": p.get("lote", ""), "split": p.get("split", ""),
                          "rotulador": r1_name, "classe": r1.get("classe", ""), "leitura": r1.get("leitura", ""),
                          "observacao": r1.get("observacao", "")})
        if str(p.get("dupla", "0")) == "1":
            if r1 is not None and r2 is not None:
                pairs.append({
                    "nome_arquivo": nome, "lote": p.get("lote", ""), "split": p.get("split", ""),
                    "rotulador_1": r1_name, "classe_1": r1.get("classe", ""), "leitura_1": r1.get("leitura", ""),
                    "rotulador_2": r2_name, "classe_2": r2.get("classe", ""), "leitura_2": r2.get("leitura", ""),
                    "concordam": str(int(r1.get("classe", "") == r2.get("classe", ""))),
                    "leitura_igual": (str(int(r1.get("leitura", "") == r2.get("leitura", "")))
                                      if r1.get("classe") == r2.get("classe") == "legivel" else ""),
                })

    cons_path = out_dir / CONSOLIDADO
    conc_path = out_dir / CONCORDANCIA
    _write_csv(cons_path, final, ["nome_arquivo", "lote", "split", "rotulador", "classe", "leitura", "observacao"])
    _write_csv(conc_path, pairs, ["nome_arquivo", "lote", "split", "rotulador_1", "classe_1", "leitura_1",
                                  "rotulador_2", "classe_2", "leitura_2", "concordam", "leitura_igual"])

    a = [str(x["classe_1"]) for x in pairs]
    b = [str(x["classe_2"]) for x in pairs]
    feitas = {r: len(atribuicoes[r] & set(labels[r])) for r in raters}
    algum = set().union(*(atribuicoes[r] & set(labels[r]) for r in raters)) if raters else set()
    rep: dict[str, object] = {
        "plano": len(plan),
        "plano_dupla": sum(str(r.get("dupla", "0")) == "1" for r in plan.values()),
        "rotuladores": raters,
        "rotuladas_por_rotulador": feitas,
        "faltando_por_rotulador": {r: len(atribuicoes[r] - set(labels[r])) for r in raters},
        "fotos_com_algum_rotulo": len(algum),
        "rotuladas": len(final),
        "pares": len(pairs),
        "concordancia": (sum(x == y for x, y in zip(a, b)) / len(a)) if a else 0.0,
        "kappa_classe": cohen_kappa(a, b),
    }
    rep["kappa_por_classe"] = {c: cohen_kappa([str(x == c) for x in a], [str(y == c) for y in b]) for c in CLASSES}
    leg = [(str(x["leitura_1"]), str(x["leitura_2"])) for x in pairs
           if x["classe_1"] == x["classe_2"] == "legivel"]
    leg_pre = [(p, q) for p, q in leg if p and q]
    rep["leitura_igual_na_dupla"] = (sum(p == q for p, q in leg) / len(leg)) if leg else float("nan")
    rep["leitura_pares"] = len(leg)
    rep["leitura_iguais"] = sum(p == q for p, q in leg)
    rep["leitura_pares_preenchidos"] = len(leg_pre)
    rep["leitura_iguais_preenchidos"] = sum(p == q for p, q in leg_pre)
    rep["leitura_igual_preenchida"] = (rep["leitura_iguais_preenchidos"] / len(leg_pre)) if leg_pre else float("nan")
    rep["matriz_confusao"] = {c1: {c2: sum(x == c1 and y == c2 for x, y in zip(a, b)) for c2 in CLASSES} for c1 in CLASSES}
    rep["discordancias"] = [
        {"nome_arquivo": x["nome_arquivo"], "lote": x["lote"], "rotulador_1": x["rotulador_1"],
         "classe_1": x["classe_1"], "leitura_1": x["leitura_1"], "rotulador_2": x["rotulador_2"],
         "classe_2": x["classe_2"], "leitura_2": x["leitura_2"]}
        for x in pairs if x["concordam"] == "0"
    ]
    rep["saidas"] = {CONSOLIDADO: str(cons_path), CONCORDANCIA: str(conc_path)}
    return rep
