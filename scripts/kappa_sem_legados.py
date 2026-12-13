"""Sensibilidade do kappa humano x humano sem os pares em que o rotulo do `mikael` vem da triagem antiga por pastas
(`observacao = pasta=...` em `rotulos_mikael.csv`), anterior as regras 5 e 6 do esquema.

Nao substitui o resultado de 50 pares (`reports/kappa_humano_humano.json`): so mostra o quanto os rotulos legados pesam.
Saida: `reports/kappa_sem_legados.json`.

Rodar: `.venv\\Scripts\\python.exe scripts/kappa_sem_legados.py`
"""

from __future__ import annotations

import csv
import json

from leiturista import paths
from leiturista.rotulos import CLASSES, CONCORDANCIA, bootstrap_kappa_ic, cohen_kappa

ROTULOS_DIR = paths.ROOT / "lab-03" / "rotulos"
REPORT = paths.ROOT / "reports" / "kappa_sem_legados.json"


def _resumo(pares: list[dict[str, str]]) -> dict[str, object]:
    a, b = [p["classe_1"] for p in pares], [p["classe_2"] for p in pares]
    out: dict[str, object] = {
        "pares": len(pares),
        "concordancia": sum(x == y for x, y in zip(a, b)) / len(pares),
        "kappa_classe": cohen_kappa(a, b),
        "kappa_ic95": bootstrap_kappa_ic(a, b),
        "kappa_por_classe": {},
        "kappa_por_classe_ic95": {},
    }
    for c in CLASSES:
        ka, kb = [str(x == c) for x in a], [str(y == c) for y in b]
        out["kappa_por_classe"][c] = cohen_kappa(ka, kb)  # type: ignore[index]
        out["kappa_por_classe_ic95"][c] = bootstrap_kappa_ic(ka, kb)  # type: ignore[index]
    return out


def main() -> None:
    with open(ROTULOS_DIR / "rotulos_mikael.csv", encoding="utf-8") as f:
        mikael = {r["nome_arquivo"]: r for r in csv.DictReader(f)}
    with open(ROTULOS_DIR / CONCORDANCIA, encoding="utf-8") as f:
        pares = list(csv.DictReader(f))
    legado = [p for p in pares if (mikael.get(p["nome_arquivo"], {}).get("observacao") or "").startswith("pasta=")]
    limpos = [p for p in pares if p not in legado]
    rel = {
        "todos": _resumo(pares),
        "sem_legados": _resumo(limpos),
        "legados": {"pares": len(legado), "discordancias": sum(p["concordam"] == "0" for p in legado),
                    "discordancias_total": sum(p["concordam"] == "0" for p in pares)},
    }
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(rel, indent=2, ensure_ascii=False), encoding="utf-8")
    for nome in ("todos", "sem_legados"):
        r = rel[nome]
        lo, hi = r["kappa_ic95"]  # type: ignore[index]
        print(f"{nome:<12} n={r['pares']:>2} | concordancia={r['concordancia']:.3f} | kappa={r['kappa_classe']:.3f} "
              f"IC95=[{lo:.3f}, {hi:.3f}]")
        for c in CLASSES:
            lo, hi = r["kappa_por_classe_ic95"][c]  # type: ignore[index]
            print(f"   {c:<12} kappa={r['kappa_por_classe'][c]:.3f} IC95=[{lo:.3f}, {hi:.3f}]")  # type: ignore[index]
    print(f"legados: {rel['legados']}")


if __name__ == "__main__":
    main()
