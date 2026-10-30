"""Desenha a área, os POIs, a estação base e os círculos de cobertura da solução."""

import json
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle

import config
from fitness import POIS, componentes, fitness, sensores_de

COR_SENSOR = "#2563eb"
COR_COBERTO = "#1f2937"
COR_DESCOBERTO = "#c2410c"
COR_BASE = "#111827"


def desenhar_solucao(individuo, caminho=config.ARQ_SOLUCAO, pois=POIS):
    sensores = sensores_de(individuo)
    raio2 = config.RAIO ** 2
    cobertos, descobertos = [], []
    for (px, py) in pois:
        dentro = any((px - sx) ** 2 + (py - sy) ** 2 <= raio2 for sx, sy in sensores)
        (cobertos if dentro else descobertos).append((px, py))

    cobertura, energia, sobreposicao = componentes(individuo, pois)
    valor = fitness(individuo, pois)

    figura, eixo = plt.subplots(figsize=(7, 7))
    for (sx, sy) in sensores:
        eixo.add_patch(Circle((sx, sy), config.RAIO, facecolor=COR_SENSOR, alpha=0.10,
                              edgecolor="none"))
        eixo.add_patch(Circle((sx, sy), config.RAIO, facecolor="none",
                              edgecolor=COR_SENSOR, linewidth=1.2))
    eixo.scatter([s[0] for s in sensores], [s[1] for s in sensores], s=60, marker="s",
                 color=COR_SENSOR, edgecolor="white", linewidth=1.5, zorder=3,
                 label=f"Sensores (R={config.RAIO:g})")
    if cobertos:
        eixo.scatter([p[0] for p in cobertos], [p[1] for p in cobertos], s=28,
                     color=COR_COBERTO, zorder=4, label=f"POI coberto ({len(cobertos)})")
    if descobertos:
        eixo.scatter([p[0] for p in descobertos], [p[1] for p in descobertos], s=40,
                     marker="x", color=COR_DESCOBERTO, linewidth=2, zorder=4,
                     label=f"POI descoberto ({len(descobertos)})")
    eixo.scatter([config.BASE[0]], [config.BASE[1]], s=140, marker="^", color=COR_BASE,
                 edgecolor="white", linewidth=1.5, zorder=5, label="Estação base")

    eixo.set_xlim(0, config.LARGURA)
    eixo.set_ylim(0, config.LARGURA)
    eixo.set_aspect("equal")
    eixo.grid(color="#e5e7eb", linewidth=0.6)
    eixo.set_axisbelow(True)
    for lado in ("top", "right"):
        eixo.spines[lado].set_visible(False)
    eixo.set_title(f"Melhor solução global — fitness {valor:.4f}\n"
                   f"cobertura {cobertura:.0%} · energia {energia:.3f} · "
                   f"sobreposição {sobreposicao:.3f}", fontsize=11)
    eixo.legend(loc="upper center", bbox_to_anchor=(0.5, -0.06), ncol=2, frameon=False,
                fontsize=9)

    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    figura.savefig(caminho, dpi=150, bbox_inches="tight")
    plt.close(figura)
    return caminho


if __name__ == "__main__":
    arquivo = sys.argv[1] if len(sys.argv) > 1 else config.ARQ_MELHOR_GLOBAL
    with open(arquivo, encoding="utf-8") as f:
        dados = json.load(f)
    print(desenhar_solucao(dados["individuo"]))
