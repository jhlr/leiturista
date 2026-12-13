"""Normalização OCR -> dígitos (`leiturista.inference`): o prefixo de serial (SN, S/N, Nº...) não vira dígito.

Rodar: `.venv\\Scripts\\python.exe -m unittest discover -s tests -v`
"""

from __future__ import annotations

import unittest

from leiturista.inference import MeterOCR, _ocr_to_digits


class PrefixoSerialTest(unittest.TestCase):
    def test_sn_nao_vira_5(self) -> None:
        # Antes: 'S' -> '5' fabricava um dígito inicial ("521668732").
        self.assertEqual(_ocr_to_digits("SN:21668732"), "21668732")

    def test_prefixos_comuns(self) -> None:
        for texto in ("S/N 21668732", "Nº 21668732", "SERIAL: 21668732", "MED. 21668732"):
            with self.subTest(texto=texto):
                self.assertEqual(_ocr_to_digits(texto), "21668732")

    def test_sem_prefixo_mantem_confusoes_de_ocr(self) -> None:
        self.assertEqual(_ocr_to_digits("B8012"), "88012")
        self.assertEqual(_ocr_to_digits("017355"), "017355")

    def test_serial_de_7_digitos_com_prefixo_continua_serial(self) -> None:
        # Com o dígito fantasma, "SN:4138190" virava 8 dígitos e entrava na faixa de pontuação errada.
        self.assertEqual(len(MeterOCR._digits("SN:4138190")), 7)
        self.assertEqual(MeterOCR._classify("SN:4138190"), "serial")


if __name__ == "__main__":
    unittest.main()
