"""Testes unitários para o wrapper gRPC ClienteNos (timeout, retry, backoff e Lamport)."""

import os
import sys
from unittest.mock import MagicMock

import grpc
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

import cliente as cliente_mod
import config
from cliente import ClienteNos, pb


class _ErroRpcFalso(grpc.RpcError):
    def __init__(self, nome_codigo="UNAVAILABLE"):
        super().__init__()
        self._nome_codigo = nome_codigo

    def code(self):
        cod = MagicMock()
        cod.name = self._nome_codigo
        return cod


def _criar_cliente(ao_falhar=None):
    relogio = MagicMock()
    relogio.incrementar.side_effect = lambda: relogio.incrementar.call_count
    logs = []
    peers = {2: "localhost:50052", 3: "localhost:50053"}
    cli = ClienteNos(id_no=1, peers=peers, relogio=relogio, log=logs.append, ao_falhar=ao_falhar)
    stub = MagicMock()
    cli._stubs[2] = stub
    return cli, stub, relogio, logs


def test_chamar_sucesso_atualiza_lamport_e_metricas():
    cli, stub, relogio, logs = _criar_cliente()
    resposta_falsa = MagicMock(ts_lamport=15)
    resposta_falsa.ByteSize.return_value = 12
    stub.Heartbeat.return_value = resposta_falsa

    resp = cli.chamar(2, "Heartbeat", pb.HeartbeatMsg)

    assert resp is resposta_falsa
    relogio.incrementar.assert_called_once()
    relogio.receber.assert_called_once_with(15)
    assert logs == []

    metricas = cli.metricas_rpc()
    assert metricas["rpc_tentativas"] == 1
    assert metricas["rpc_falhas"] == 0
    assert metricas["rpc_bytes_enviados"] > 0
    assert metricas["rpc_bytes_recebidos"] == 12


def test_chamar_retry_com_backoff_ate_sucesso(monkeypatch):
    esperas_registradas = []
    monkeypatch.setattr(cliente_mod.time, "sleep", esperas_registradas.append)

    falhas_callback = []
    cli, stub, relogio, logs = _criar_cliente(ao_falhar=falhas_callback.append)

    resposta_ok = MagicMock(ts_lamport=9)
    resposta_ok.ByteSize.return_value = 10
    stub.Heartbeat.side_effect = [
        _ErroRpcFalso("UNAVAILABLE"),
        _ErroRpcFalso("DEADLINE_EXCEEDED"),
        resposta_ok,
    ]

    resp = cli.chamar(2, "Heartbeat", pb.HeartbeatMsg)

    assert resp is resposta_ok
    assert esperas_registradas == list(config.BACKOFF_RETRY[:2])
    assert falhas_callback == []
    assert len(logs) == 2
    assert "UNAVAILABLE" in logs[0]
    assert "DEADLINE_EXCEEDED" in logs[1]

    metricas = cli.metricas_rpc()
    assert metricas["rpc_tentativas"] == 3
    assert metricas["rpc_falhas"] == 2


def test_chamar_esgota_retentativas_e_marca_suspeito(monkeypatch):
    esperas_registradas = []
    monkeypatch.setattr(cliente_mod.time, "sleep", esperas_registradas.append)

    suspeitos = []
    cli, stub, _, logs = _criar_cliente(ao_falhar=suspeitos.append)
    stub.Heartbeat.side_effect = _ErroRpcFalso("UNAVAILABLE")

    resp = cli.chamar(2, "Heartbeat", pb.HeartbeatMsg)

    assert resp is None
    assert esperas_registradas == list(config.BACKOFF_RETRY)
    assert suspeitos == [2]
    assert any("no=2 marcado como SUSPEITO" in msg for msg in logs)

    metricas = cli.metricas_rpc()
    total_esperado = len(config.BACKOFF_RETRY) + 1
    assert metricas["rpc_tentativas"] == total_esperado
    assert metricas["rpc_falhas"] == total_esperado


def test_chamar_sem_retentativas_e_sem_marcar_suspeito(monkeypatch):
    esperas_registradas = []
    monkeypatch.setattr(cliente_mod.time, "sleep", esperas_registradas.append)

    suspeitos = []
    cli, stub, _, logs = _criar_cliente(ao_falhar=suspeitos.append)
    stub.Eleicao.side_effect = _ErroRpcFalso("DEADLINE_EXCEEDED")

    resp = cli.chamar(2, "Eleicao", pb.EleicaoMsg, retentativas=0, marcar_suspeito=False)

    assert resp is None
    assert esperas_registradas == []
    assert suspeitos == []
    assert logs == []
    assert cli.metricas_rpc()["rpc_tentativas"] == 1


def test_metricas_rpc_retorna_copia_isolada():
    cli, stub, _, _ = _criar_cliente()
    resposta = MagicMock(ts_lamport=2)
    resposta.ByteSize.return_value = 4
    stub.Heartbeat.return_value = resposta

    cli.chamar(2, "Heartbeat", pb.HeartbeatMsg)
    copia = cli.metricas_rpc()
    copia["rpc_tentativas"] = 999

    assert cli.metricas_rpc()["rpc_tentativas"] == 1