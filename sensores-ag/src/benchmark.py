"""Benchmark local reproduzível do AG distribuído."""

import csv
import json
import statistics
from collections import defaultdict
from pathlib import Path


CAMPOS_EXECUCAO = (
    "nos",
    "repeticao",
    "semente",
    "geracoes",
    "duracao_s",
    "melhor_fitness",
    "status",
    "erro",
)

CAMPOS_RESUMO = (
    "nos",
    "execucoes_validas",
    "falhas",
    "duracao_media_s",
    "duracao_desvio_s",
    "fitness_medio",
    "fitness_desvio",
)


def montar_peers(ids: list[int], porta_base: int) -> str:
    """Monta a lista ``id:host:porta`` usada pela CLI dos nós."""
    return ",".join(
        f"{id_no}:localhost:{porta_base + id_no - 1}"
        for id_no in sorted(ids)
    )


def _desvio_amostral(valores: list[float]) -> float:
    return statistics.stdev(valores) if len(valores) > 1 else 0.0


def resumir_execucoes(linhas: list[dict]) -> list[dict]:
    """Agrupa execuções por número de nós e resume apenas as bem-sucedidas."""
    grupos = defaultdict(list)
    for linha in linhas:
        grupos[int(linha["nos"])].append(linha)

    resumo = []
    for numero_nos in sorted(grupos):
        grupo = grupos[numero_nos]
        validas = [linha for linha in grupo if linha["status"] == "ok"]
        duracoes = [float(linha["duracao_s"]) for linha in validas]
        fitness = [float(linha["melhor_fitness"]) for linha in validas]
        resumo.append({
            "nos": numero_nos,
            "execucoes_validas": len(validas),
            "falhas": len(grupo) - len(validas),
            "duracao_media_s": statistics.mean(duracoes) if duracoes else None,
            "duracao_desvio_s": _desvio_amostral(duracoes) if duracoes else None,
            "fitness_medio": statistics.mean(fitness) if fitness else None,
            "fitness_desvio": _desvio_amostral(fitness) if fitness else None,
        })
    return resumo


def _salvar_csv(caminho: Path, linhas: list[dict], campos: tuple[str, ...]) -> None:
    with caminho.open("w", encoding="utf-8", newline="") as arquivo:
        escritor = csv.DictWriter(arquivo, fieldnames=campos, extrasaction="ignore")
        escritor.writeheader()
        escritor.writerows(linhas)


def salvar_resumos(linhas: list[dict], destino: Path) -> None:
    """Salva execuções brutas e estatísticas agregadas em formatos tabulares."""
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=True)
    resumo = resumir_execucoes(linhas)
    _salvar_csv(destino / "execucoes.csv", linhas, CAMPOS_EXECUCAO)
    _salvar_csv(destino / "resumo.csv", resumo, CAMPOS_RESUMO)
    with (destino / "resumo.json").open("w", encoding="utf-8") as arquivo:
        json.dump(resumo, arquivo, ensure_ascii=False, indent=2)
