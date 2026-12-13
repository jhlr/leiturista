"""Testes do fluxo de rotulagem em dupla (`leiturista.rotulos`), sem tocar nas fotos nem nos CSVs da entrega.

Rodar: `.venv\\Scripts\\python.exe -m unittest discover -s tests -v`
"""

from __future__ import annotations

import csv
import tempfile
import unittest
from pathlib import Path

from leiturista.rotulos import CONCORDANCIA, CONSOLIDADO, bootstrap_kappa_ic, cohen_kappa, merge_and_kappa

PLANO = [
    {"nome_arquivo": "a.jpg", "lote": "L", "split": "train", "rotulador_1": "mikael", "rotulador_2": "", "dupla": "0"},
    {"nome_arquivo": "b.jpg", "lote": "L", "split": "train", "rotulador_1": "dupla", "rotulador_2": "", "dupla": "0"},
    {"nome_arquivo": "c.jpg", "lote": "L", "split": "test", "rotulador_1": "mikael", "rotulador_2": "dupla", "dupla": "1"},
    {"nome_arquivo": "d.jpg", "lote": "L", "split": "test", "rotulador_1": "dupla", "rotulador_2": "mikael", "dupla": "1"},
]
FIELDS = ["nome_arquivo", "lote", "rotulador", "classe", "leitura", "observacao"]


def _write(path: Path, rows: list[dict], fields: list[str]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def _rotulo(nome: str, rotulador: str, classe: str, leitura: str = "") -> dict:
    return {"nome_arquivo": nome, "lote": "L", "rotulador": rotulador, "classe": classe,
            "leitura": leitura, "observacao": ""}


class MergeKappaTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        _write(self.dir / "plano.csv", PLANO,
               ["nome_arquivo", "lote", "split", "rotulador_1", "rotulador_2", "dupla"])
        # mikael tem rótulo fora do plano (3.063 no arquivo real): não pode entrar na conta
        _write(self.dir / "rotulos_mikael.csv", [
            _rotulo("a.jpg", "mikael", "legivel", "123"),
            _rotulo("c.jpg", "mikael", "legivel", "456"),
            _rotulo("d.jpg", "mikael", "ilegivel"),
            _rotulo("fora_do_plano.jpg", "mikael", "sem_medidor"),
        ], FIELDS)
        _write(self.dir / "rotulos_dupla.csv", [
            _rotulo("b.jpg", "dupla", "ilegivel"),
            _rotulo("c.jpg", "dupla", "legivel", "456"),
            _rotulo("d.jpg", "dupla", "legivel", "999"),
        ], FIELDS)
        # arquivos agregados antigos, com colunas diferentes: antes causavam KeyError 'rotulador'
        _write(self.dir / "rotulos.csv", [{"nome_arquivo": "a.jpg", "classe_humano": "legivel"}],
               ["nome_arquivo", "classe_humano"])
        _write(self.dir / "rotulos_uniao.csv", [{"nome_arquivo": "a.jpg", "classe_uniao": "legivel"}],
               ["nome_arquivo", "classe_uniao"])
        # sentinela: rotulos.csv da entrega não pode ser sobrescrito
        self.rotulos_csv_antes = (self.dir / "rotulos.csv").read_text(encoding="utf-8")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_conta_so_fotos_do_plano_e_nao_quebra_com_agregados(self) -> None:
        rep = merge_and_kappa(self.dir)
        self.assertEqual(rep["plano"], 4)
        self.assertEqual(rep["plano_dupla"], 2)
        self.assertEqual(rep["rotuladas"], 4)
        self.assertEqual(rep["pares"], 2)
        self.assertEqual(rep["rotuladas_por_rotulador"], {"mikael": 3, "dupla": 3})
        self.assertEqual(rep["faltando_por_rotulador"], {"mikael": 0, "dupla": 0})
        self.assertEqual(rep["fotos_com_algum_rotulo"], 4)
        self.assertEqual(rep["concordancia"], 0.5)
        self.assertAlmostEqual(rep["kappa_classe"], 0.0)
        self.assertEqual(rep["matriz_confusao"]["legivel"]["legivel"], 1)
        self.assertEqual(rep["matriz_confusao"]["legivel"]["ilegivel"], 1)
        self.assertEqual(rep["leitura_igual_na_dupla"], 1.0)
        self.assertEqual(len(rep["discordancias"]), 1)
        self.assertEqual(rep["discordancias"][0]["nome_arquivo"], "d.jpg")
        # rotulos.csv da entrega intacto; saídas novas existem
        self.assertEqual((self.dir / "rotulos.csv").read_text(encoding="utf-8"), self.rotulos_csv_antes)
        self.assertTrue((self.dir / CONSOLIDADO).exists())
        self.assertTrue((self.dir / CONCORDANCIA).exists())

    def test_plano_sem_rotulos_nao_quebra(self) -> None:
        vazio = self.dir / "vazio"
        vazio.mkdir()
        _write(vazio / "plano.csv", [dict(PLANO[0], rotulador_1="R1", rotulador_2="R2", dupla="1")],
               ["nome_arquivo", "lote", "split", "rotulador_1", "rotulador_2", "dupla"])
        rep = merge_and_kappa(vazio)
        self.assertEqual(rep["rotuladas"], 0)
        self.assertEqual(rep["pares"], 0)
        self.assertEqual(rep["concordancia"], 0.0)
        self.assertTrue((vazio / CONSOLIDADO).exists())

    def test_out_dir_separado(self) -> None:
        saida = self.dir / "lab-03"
        rep = merge_and_kappa(self.dir, out_dir=saida)
        self.assertEqual(Path(rep["saidas"][CONCORDANCIA]), saida / CONCORDANCIA)
        self.assertTrue((saida / CONCORDANCIA).exists())
        self.assertFalse((self.dir / CONCORDANCIA).exists())


class BootstrapKappaTest(unittest.TestCase):
    A = ["legivel"] * 16 + ["ilegivel"] * 6 + ["ilegivel"] * 23 + ["legivel"] * 3 + ["sem_medidor"] * 2
    B = ["legivel"] * 16 + ["legivel"] * 6 + ["ilegivel"] * 23 + ["ilegivel"] * 3 + ["sem_medidor"] * 2

    def test_ic_contem_o_kappa_pontual_e_e_reprodutivel(self) -> None:
        k = cohen_kappa(self.A, self.B)
        lo, hi = bootstrap_kappa_ic(self.A, self.B, seed=0)
        self.assertLess(lo, k)
        self.assertGreater(hi, k)
        self.assertEqual((lo, hi), bootstrap_kappa_ic(self.A, self.B, seed=0))

    def test_ic_largo_com_50_pares(self) -> None:
        lo, hi = bootstrap_kappa_ic(self.A, self.B, seed=0)
        self.assertGreater(hi - lo, 0.25)

    def test_entrada_vazia(self) -> None:
        lo, hi = bootstrap_kappa_ic([], [])
        self.assertTrue(lo != lo and hi != hi)  # NaN


if __name__ == "__main__":
    unittest.main()
