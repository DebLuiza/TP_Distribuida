import math

import pytest

import config
from fitness import POIS, componentes, fitness, gerar_pois


def test_pois_deterministicos_e_dentro_da_area():
    assert len(POIS) == 40
    assert gerar_pois() == POIS
    assert all(0 <= x <= 100 and 0 <= y <= 100 for x, y in POIS)


def test_todos_na_base():
    individuo = [50.0, 50.0] * config.NUM_SENSORES
    cobertura, energia, sobreposicao = componentes(individuo)
    esperado = sum(1 for x, y in POIS if math.dist((x, y), (50, 50)) <= 15) / 40
    assert cobertura == pytest.approx(esperado)
    assert energia == 0.0
    assert sobreposicao == 1.0
    assert fitness(individuo) == pytest.approx(esperado - 0.2)


def test_energia_nos_cantos():
    cantos = [0, 0, 100, 0, 0, 100, 100, 100]
    individuo = (cantos * 3)[:2 * config.NUM_SENSORES]
    _, energia, _ = componentes(individuo)
    assert energia == pytest.approx(2.0)


def test_sem_sobreposicao_quando_afastados():
    individuo = []
    for i in range(config.NUM_SENSORES):
        individuo += [5.0 + 20 * (i % 5), 20.0 + 60 * (i // 5)]
    _, _, sobreposicao = componentes(individuo)
    assert sobreposicao == 0.0


def test_cobertura_exata_com_pois_proprios():
    pois = [(10, 10), (90, 90), (50, 50), (24.9, 10)]
    individuo = [10.0, 10.0] + [90.0, 90.0] * (config.NUM_SENSORES - 1)
    cobertura, _, _ = componentes(individuo, pois)
    assert cobertura == pytest.approx(3 / 4)


def test_pesos_configuraveis():
    individuo = [30.0, 70.0] * config.NUM_SENSORES
    c, e, s = componentes(individuo)
    assert fitness(individuo, peso_cobertura=2, peso_energia=0, peso_sobreposicao=1) \
        == pytest.approx(2 * c - s)
