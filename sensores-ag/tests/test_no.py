import sys
import threading
import json

import config
from no import aguardar_lider, ler_argumentos, salvar_resultado_benchmark


class BullyControlado:
    def __init__(self, lider=None):
        self.lider = lider

    def lider_atual(self):
        return self.lider


def test_aguardar_lider_retorna_quando_coordenador_ja_e_conhecido():
    assert aguardar_lider(BullyControlado(3), threading.Event(), timeout=0.1)


def test_aguardar_lider_observa_eleicao_concluida_durante_a_espera():
    bully = BullyControlado()
    temporizador = threading.Timer(0.02, setattr, args=(bully, "lider", 2))
    temporizador.start()
    try:
        assert aguardar_lider(bully, threading.Event(), timeout=0.5)
    finally:
        temporizador.cancel()


def test_aguardar_lider_expira_quando_eleicao_nao_termina():
    assert not aguardar_lider(BullyControlado(), threading.Event(), timeout=0.02)


def test_aguardar_lider_interrompe_quando_no_esta_encerrando():
    parar = threading.Event()
    parar.set()
    assert not aguardar_lider(BullyControlado(), parar, timeout=1.0)


def test_flag_aguardar_lider_e_desativada_por_padrao(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["no.py", "--id", "1", "--port", "50051"])
    assert not ler_argumentos().aguardar_lider


def test_flag_aguardar_lider_pode_ser_ativada(monkeypatch):
    monkeypatch.setattr(
        sys,
        "argv",
        ["no.py", "--id", "1", "--port", "50051", "--aguardar-lider"],
    )
    assert ler_argumentos().aguardar_lider


def test_salvar_resultado_benchmark_publica_fitness_final_atomicamente(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DIR_RESULTADOS", str(tmp_path))

    caminho = salvar_resultado_benchmark(id_no=3, geracao=19, fitness=0.734)

    assert caminho.name == "benchmark_no_3.json"
    assert json.loads(caminho.read_text(encoding="utf-8")) == {
        "id_no": 3,
        "geracao": 19,
        "fitness": 0.734,
    }
    assert list(tmp_path.glob("*.tmp")) == []
