"""Testes unitários para o algoritmo de eleição Bully e detector de falhas."""

import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

import config
from cliente import pb
from eleicao import Bully


def _aguardar(condicao, timeout=2.0):
    limite = time.monotonic() + timeout
    while time.monotonic() < limite:
        if condicao():
            return True
        time.sleep(0.01)
    return condicao()


@pytest.fixture
def executor():
    pool = ThreadPoolExecutor(max_workers=4)
    yield pool
    pool.shutdown(wait=False)


def test_no_maior_id_assume_lideranca_imediatamente(executor):
    cliente = MagicMock()
    logs = []
    assumiu = []

    bully = Bully(id_no=3, ids_peers=[1, 2], cliente=cliente, log=logs.append, executor=executor)
    bully.ao_assumir = lambda: assumiu.append(True)

    bully.iniciar_eleicao("início do nó")

    assert _aguardar(lambda: bully.sou_lider() and len(assumiu) == 1)
    assert bully.lider_atual() == 3
    assert assumiu == [True]

    metodos_chamados = [(call.args[0], call.args[1]) for call in cliente.chamar.call_args_list]
    assert (1, "Coordenador") in metodos_chamados
    assert (2, "Coordenador") in metodos_chamados
    assert all(m != "Eleicao" for _, m in metodos_chamados)


def test_no_menor_id_assume_quando_maiores_nao_respondem(executor):
    cliente = MagicMock()
    cliente.chamar.return_value = None
    logs = []

    bully = Bully(id_no=1, ids_peers=[2, 3], cliente=cliente, log=logs.append, executor=executor)
    bully.iniciar_eleicao("líder suspeito")

    assert _aguardar(bully.sou_lider)
    assert bully.lider_atual() == 1

    chamadas_eleicao = [
        call for call in cliente.chamar.call_args_list if call.args[1] == "Eleicao"
    ]
    assert {c.args[0] for c in chamadas_eleicao} == {2, 3}
    for c in chamadas_eleicao:
        assert c.kwargs["retentativas"] == 0
        assert c.kwargs["marcar_suspeito"] is False


def test_no_aguarda_coordenador_ao_receber_ok_de_peer_maior(executor):
    cliente = MagicMock()

    def simular_chamar(id_peer, metodo, tipo_msg, **kwargs):
        if metodo == "Eleicao" and id_peer == 2:
            return MagicMock(ok=True)
        return None

    cliente.chamar.side_effect = simular_chamar
    logs = []

    bully = Bully(id_no=1, ids_peers=[2, 3], cliente=cliente, log=logs.append, executor=executor)
    bully.iniciar_eleicao("início do nó")

    assert _aguardar(lambda: any("OK recebido de [2]" in msg for msg in logs))
    assert not bully.sou_lider()

    bully.ao_receber_coordenador(2)

    assert bully.lider_atual() == 2
    assert not bully.sou_lider()
    assert _aguardar(lambda: not bully._em_eleicao)


def test_timeout_coordenador_reinicia_eleicao_e_assume(executor, monkeypatch):
    monkeypatch.setattr(config, "TIMEOUT_COORDENADOR", 0.15)
    cliente = MagicMock()
    tentativas_eleicao = {"count": 0}

    def simular_chamar(id_peer, metodo, tipo_msg, **kwargs):
        if metodo == "Eleicao" and id_peer == 2:
            tentativas_eleicao["count"] += 1
            if tentativas_eleicao["count"] == 1:
                return MagicMock(ok=True)
        return None

    cliente.chamar.side_effect = simular_chamar
    logs = []

    bully = Bully(id_no=1, ids_peers=[2], cliente=cliente, log=logs.append, executor=executor)
    bully.iniciar_eleicao("início do nó")

    assert _aguardar(bully.sou_lider, timeout=2.0)
    assert any("Coordenador não chegou" in msg for msg in logs)


def test_ao_receber_eleicao_valida_hierarquia_de_ids(executor):
    cliente = MagicMock()
    cliente.chamar.return_value = None
    logs = []

    bully = Bully(id_no=2, ids_peers=[1, 3], cliente=cliente, log=logs.append, executor=executor)

    assert bully.ao_receber_eleicao(3) is False
    assert bully.ao_receber_eleicao(1) is True
    assert _aguardar(bully.sou_lider)


def test_coordenador_ou_heartbeat_de_id_menor_dispara_disputa(executor):
    cliente = MagicMock()
    logs = []

    bully = Bully(id_no=3, ids_peers=[1, 2], cliente=cliente, log=logs.append, executor=executor)

    bully.ao_receber_coordenador(1)
    assert _aguardar(lambda: bully.sou_lider() and not bully._em_eleicao)
    assert bully.lider_atual() == 3

    bully.lider = 2
    bully.ao_receber_heartbeat(1)
    assert _aguardar(lambda: bully.sou_lider() and not bully._em_eleicao)
    assert bully.lider_atual() == 3
    assert any("heartbeat de no=1 com id menor" in msg for msg in logs)


def test_marcar_suspeito_e_reativar_peers(executor):
    cliente = MagicMock()
    cliente.chamar.return_value = None
    logs = []

    # Caso 1: líder atual (no=3) marcado como suspeito dispara eleição
    bully_seguidor = Bully(id_no=1, ids_peers=[2, 3], cliente=cliente, log=logs.append, executor=executor)
    bully_seguidor.lider = 3
    bully_seguidor.marcar_suspeito(3)

    assert 3 not in bully_seguidor.ativos
    assert _aguardar(bully_seguidor.sou_lider)

    # Caso 2: seguidor marcado como suspeito no líder não altera liderança e pode ser reativado
    bully_lider = Bully(id_no=3, ids_peers=[1, 2], cliente=cliente, log=logs.append, executor=executor)
    bully_lider.lider = 3
    bully_lider.marcar_suspeito(1)

    assert bully_lider.sou_lider()
    assert 1 not in bully_lider.ativos

    bully_lider.reativar(1)
    assert 1 in bully_lider.ativos
    assert any("no=1 voltou a responder" in msg for msg in logs)


def test_detector_falha_dispara_eleicao_apos_timeout_heartbeat(executor, monkeypatch):
    monkeypatch.setattr(config, "TIMEOUT_LIDER", 0.2)
    monkeypatch.setattr(config, "ATRASO_ELEICAO_INICIAL", 5.0)
    cliente = MagicMock()
    cliente.chamar.return_value = None
    logs = []

    bully = Bully(id_no=2, ids_peers=[1, 3], cliente=cliente, log=logs.append, executor=executor)
    bully.lider = 3
    bully.ultimo_heartbeat = time.monotonic()

    bully.iniciar()
    try:
        assert _aguardar(bully.sou_lider, timeout=2.5)
        assert any("HEARTBEAT PERDIDO" in msg for msg in logs)
    finally:
        bully.parar()