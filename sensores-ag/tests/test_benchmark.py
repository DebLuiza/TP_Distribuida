import csv
import json

import pytest

from benchmark import montar_peers, resumir_execucoes, salvar_resumos


def test_montar_peers_ordena_ids_e_incrementa_portas():
    assert montar_peers([3, 1, 2], 50051) == (
        "1:localhost:50051,2:localhost:50052,3:localhost:50053"
    )


def test_resumir_execucoes_calcula_media_e_desvio_amostral_por_numero_de_nos():
    linhas = [
        {"nos": 1, "status": "ok", "duracao_s": 10.0, "melhor_fitness": 0.5},
        {"nos": 1, "status": "ok", "duracao_s": 14.0, "melhor_fitness": 0.7},
        {"nos": 2, "status": "ok", "duracao_s": 8.0, "melhor_fitness": 0.8},
    ]

    resumo = resumir_execucoes(linhas)

    assert resumo == [
        {
            "nos": 1,
            "execucoes_validas": 2,
            "falhas": 0,
            "duracao_media_s": pytest.approx(12.0),
            "duracao_desvio_s": pytest.approx(2.8284271247461903),
            "fitness_medio": pytest.approx(0.6),
            "fitness_desvio": pytest.approx(0.14142135623730948),
        },
        {
            "nos": 2,
            "execucoes_validas": 1,
            "falhas": 0,
            "duracao_media_s": pytest.approx(8.0),
            "duracao_desvio_s": 0.0,
            "fitness_medio": pytest.approx(0.8),
            "fitness_desvio": 0.0,
        },
    ]


def test_resumir_execucoes_contabiliza_falhas_sem_inclui_las_nas_estatisticas():
    linhas = [
        {"nos": 3, "status": "ok", "duracao_s": 9.0, "melhor_fitness": 0.75},
        {"nos": 3, "status": "timeout", "duracao_s": 60.0, "melhor_fitness": None},
        {"nos": 3, "status": "erro", "duracao_s": 1.0, "melhor_fitness": None},
    ]

    assert resumir_execucoes(linhas) == [
        {
            "nos": 3,
            "execucoes_validas": 1,
            "falhas": 2,
            "duracao_media_s": 9.0,
            "duracao_desvio_s": 0.0,
            "fitness_medio": 0.75,
            "fitness_desvio": 0.0,
        }
    ]


def test_salvar_resumos_cria_csvs_e_json_reproduziveis(tmp_path):
    linhas = [
        {
            "nos": 1,
            "repeticao": 1,
            "semente": 42,
            "geracoes": 100,
            "duracao_s": 3.5,
            "melhor_fitness": 0.8,
            "status": "ok",
            "erro": "",
        }
    ]

    salvar_resumos(linhas, tmp_path)

    with (tmp_path / "execucoes.csv").open(encoding="utf-8", newline="") as arquivo:
        assert list(csv.DictReader(arquivo)) == [
            {
                "nos": "1",
                "repeticao": "1",
                "semente": "42",
                "geracoes": "100",
                "duracao_s": "3.5",
                "melhor_fitness": "0.8",
                "status": "ok",
                "erro": "",
            }
        ]

    with (tmp_path / "resumo.csv").open(encoding="utf-8", newline="") as arquivo:
        resumo_csv = list(csv.DictReader(arquivo))
    assert resumo_csv[0]["nos"] == "1"
    assert resumo_csv[0]["execucoes_validas"] == "1"
    assert resumo_csv[0]["duracao_desvio_s"] == "0.0"

    with (tmp_path / "resumo.json").open(encoding="utf-8") as arquivo:
        resumo_json = json.load(arquivo)
    assert resumo_json == [
        {
            "nos": 1,
            "execucoes_validas": 1,
            "falhas": 0,
            "duracao_media_s": 3.5,
            "duracao_desvio_s": 0.0,
            "fitness_medio": 0.8,
            "fitness_desvio": 0.0,
        }
    ]
