"""POIs, estação base e função de aptidão (fitness) do posicionamento de sensores."""

import math
import random

import config


def gerar_pois(quantidade=config.NUM_POIS, semente=config.SEMENTE_POIS):
    """POIs determinísticos (gerador próprio semeado, sem afetar o random global)."""
    gerador = random.Random(semente)
    return [(gerador.uniform(0, config.LARGURA), gerador.uniform(0, config.LARGURA))
            for _ in range(quantidade)]


POIS = gerar_pois()


def sensores_de(individuo):
    """Converte [x1,y1,...,xS,yS] em lista de tuplas (x, y)."""
    return [(individuo[i], individuo[i + 1]) for i in range(0, len(individuo), 2)]


def componentes(individuo, pois=POIS, raio=config.RAIO, base=config.BASE):
    """Retorna (cobertura, energia, sobreposicao), cada um normalizado."""
    sensores = sensores_de(individuo)
    num_sensores = len(sensores)
    raio2 = raio * raio

    cobertos = 0
    for (px, py) in pois:
        for (sx, sy) in sensores:
            if (px - sx) ** 2 + (py - sy) ** 2 <= raio2:
                cobertos += 1
                break
    cobertura = cobertos / len(pois)

    soma_dist2 = sum((sx - base[0]) ** 2 + (sy - base[1]) ** 2 for (sx, sy) in sensores)
    energia = soma_dist2 / (num_sensores * 50.0 ** 2)

    pares_proximos = 0
    for i in range(num_sensores):
        for j in range(i + 1, num_sensores):
            dx = sensores[i][0] - sensores[j][0]
            dy = sensores[i][1] - sensores[j][1]
            if dx * dx + dy * dy < raio2:
                pares_proximos += 1
    total_pares = math.comb(num_sensores, 2)
    sobreposicao = pares_proximos / total_pares if total_pares else 0.0

    return cobertura, energia, sobreposicao


def fitness(individuo, pois=POIS,
            peso_cobertura=config.PESO_COBERTURA,
            peso_energia=config.PESO_ENERGIA,
            peso_sobreposicao=config.PESO_SOBREPOSICAO):
    """Fitness a maximizar: w1*cobertura - w2*energia - w3*sobreposicao."""
    cobertura, energia, sobreposicao = componentes(individuo, pois)
    return (peso_cobertura * cobertura
            - peso_energia * energia
            - peso_sobreposicao * sobreposicao)
