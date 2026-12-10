"""Wrappers gRPC para falar com os peers, com timeout, retry e backoff exponencial."""

import os
import threading
import time

import grpc

import config


def _garantir_stubs():
    dir_src = os.path.dirname(os.path.abspath(__file__))
    if os.path.exists(os.path.join(dir_src, "sensores_pb2_grpc.py")):
        return
    from grpc_tools import protoc
    dir_proto = os.path.join(config.RAIZ_PROJETO, "proto")
    codigo = protoc.main([
        "grpc_tools.protoc",
        f"-I{dir_proto}",
        f"--python_out={dir_src}",
        f"--grpc_python_out={dir_src}",
        os.path.join(dir_proto, "sensores.proto"),
    ])
    if codigo != 0:
        raise RuntimeError("falha ao gerar os stubs gRPC a partir de proto/sensores.proto")


_garantir_stubs()

import sensores_pb2 as pb
import sensores_pb2_grpc as pb_grpc

OPCOES_CANAL = [
    ("grpc.initial_reconnect_backoff_ms", 500),
    ("grpc.min_reconnect_backoff_ms", 500),
    ("grpc.max_reconnect_backoff_ms", 2000),
]


class ClienteNos:
    """Um stub por peer; cada envio avança o relógio de Lamport e usa timeout de 2 s."""

    def __init__(self, id_no, peers, relogio, log, ao_falhar=None):
        self.id_no = id_no
        self.peers = dict(peers)
        self.relogio = relogio
        self.log = log
        self.ao_falhar = ao_falhar
        self._stubs = {}
        self._trava = threading.Lock()
        self._trava_metricas = threading.Lock()
        self._metricas_rpc = {
            "rpc_tentativas": 0,
            "rpc_falhas": 0,
            "rpc_bytes_enviados": 0,
            "rpc_bytes_recebidos": 0,
            "rpc_tempo_acumulado_s": 0.0,
        }

    def _stub(self, id_peer):
        with self._trava:
            if id_peer not in self._stubs:
                canal = grpc.insecure_channel(self.peers[id_peer], options=OPCOES_CANAL)
                self._stubs[id_peer] = pb_grpc.NoServiceStub(canal)
            return self._stubs[id_peer]

    def chamar(self, id_peer, metodo, tipo_msg, retentativas=len(config.BACKOFF_RETRY),
               marcar_suspeito=True, **campos):
        """Retorna a resposta, ou None após esgotar as retentativas (backoff 0.5/1/2 s)."""
        stub = self._stub(id_peer)
        esperas = config.BACKOFF_RETRY[:retentativas]
        for tentativa in range(len(esperas) + 1):
            mensagem = tipo_msg(id_no=self.id_no, ts_lamport=self.relogio.incrementar(), **campos)
            tamanho_envio = mensagem.ByteSize()
            with self._trava_metricas:
                self._metricas_rpc["rpc_tentativas"] += 1
                self._metricas_rpc["rpc_bytes_enviados"] += tamanho_envio
            inicio_rpc = time.monotonic()
            try:
                resposta = getattr(stub, metodo)(mensagem, timeout=config.TIMEOUT_RPC)
                tempo_rpc = time.monotonic() - inicio_rpc
                with self._trava_metricas:
                    self._metricas_rpc["rpc_tempo_acumulado_s"] += tempo_rpc
                    self._metricas_rpc["rpc_bytes_recebidos"] += resposta.ByteSize()
                self.relogio.receber(resposta.ts_lamport)
                return resposta
            except grpc.RpcError as erro:
                tempo_rpc = time.monotonic() - inicio_rpc
                with self._trava_metricas:
                    self._metricas_rpc["rpc_falhas"] += 1
                    self._metricas_rpc["rpc_tempo_acumulado_s"] += tempo_rpc
                codigo = erro.code().name if hasattr(erro, "code") else "ERRO"
                if tentativa < len(esperas):
                    self.log(f"falha em {metodo} para no={id_peer} ({codigo}); "
                             f"nova tentativa em {esperas[tentativa]}s")
                    time.sleep(esperas[tentativa])
        if marcar_suspeito:
            self.log(f"no={id_peer} marcado como SUSPEITO após "
                     f"{len(esperas) + 1} tentativas de {metodo}")
            if self.ao_falhar:
                self.ao_falhar(id_peer)
        return None

    def metricas_rpc(self):
        """Retorna uma cópia consistente dos contadores de chamadas RPC."""
        with self._trava_metricas:
            return dict(self._metricas_rpc)
