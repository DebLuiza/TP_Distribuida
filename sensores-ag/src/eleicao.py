"""Eleição de líder pelo algoritmo Bully e detector de falha por heartbeat."""

import threading
import time
from concurrent.futures import wait

import config
from cliente import pb


class Bully:
    """Estado de liderança; `ativos` é a lista de peers usada quando este nó é líder."""

    def __init__(self, id_no, ids_peers, cliente, log, executor):
        self.id_no = id_no
        self.ids_peers = sorted(ids_peers)
        self.cliente = cliente
        self.log = log
        self.executor = executor
        self.trava = threading.Lock()
        self.lider = None
        self.ultimo_heartbeat = time.monotonic()
        self.ativos = set(self.ids_peers)
        self.ao_assumir = None
        self._em_eleicao = False
        self._iniciado = False
        self._evento_coordenador = threading.Event()
        self._heartbeat_em_voo = set()
        self._parar = threading.Event()

    def lider_atual(self):
        with self.trava:
            return self.lider

    def sou_lider(self):
        with self.trava:
            return self.lider == self.id_no

    def iniciar(self):
        threading.Thread(target=self._eleicao_inicial, daemon=True).start()
        threading.Thread(target=self._detector_falha, daemon=True).start()
        threading.Thread(target=self._enviar_heartbeats, daemon=True).start()

    def parar(self):
        self._parar.set()

    def _eleicao_inicial(self):
        if self._parar.wait(config.ATRASO_ELEICAO_INICIAL):
            return
        with self.trava:
            self._iniciado = True
        self.iniciar_eleicao("início do nó")

    def iniciar_eleicao(self, motivo=""):
        with self.trava:
            if self._em_eleicao:
                return
            self._em_eleicao = True
        threading.Thread(target=self._executar_eleicao, args=(motivo,), daemon=True).start()

    def _executar_eleicao(self, motivo):
        try:
            while not self._parar.is_set():
                self._evento_coordenador.clear()
                maiores = [p for p in self.ids_peers if p > self.id_no]
                self.log(f"INÍCIO DE ELEIÇÃO ({motivo}); enviando Eleicao para ids maiores {maiores}")

                # uma única tentativa por peer: o próprio Bully define o timeout de 2 s
                futuros = {p: self.executor.submit(self.cliente.chamar, p, "Eleicao", pb.EleicaoMsg,
                                                   retentativas=0, marcar_suspeito=False)
                           for p in maiores}
                if futuros:
                    wait(list(futuros.values()), timeout=config.TIMEOUT_RESPOSTA_ELEICAO + 0.5)
                responderam_ok = [p for p, f in futuros.items()
                                  if f.done() and f.result() is not None and f.result().ok]

                if not responderam_ok:
                    with self.trava:
                        lider_maior = self.lider is not None and self.lider > self.id_no
                    if self._evento_coordenador.is_set() and lider_maior:
                        return
                    self._assumir_lideranca()
                    return

                self.log(f"OK recebido de {responderam_ok}; aguardando Coordenador por até "
                         f"{config.TIMEOUT_COORDENADOR:.0f}s")
                if self._evento_coordenador.wait(config.TIMEOUT_COORDENADOR):
                    return
                motivo = "Coordenador não chegou a tempo"
                self.log("Coordenador não chegou em 6s; reiniciando eleição")
        finally:
            with self.trava:
                self._em_eleicao = False

    def _assumir_lideranca(self):
        with self.trava:
            self.lider = self.id_no
            self.ativos = set(self.ids_peers)
        self.log("NOVO COORDENADOR: este nó assumiu a liderança; anunciando a todos")
        for p in self.ids_peers:
            self.executor.submit(self.cliente.chamar, p, "Coordenador", pb.CoordenadorMsg)
        if self.ao_assumir:
            self.ao_assumir()

    def ao_receber_eleicao(self, id_remetente):
        if id_remetente < self.id_no:
            self.log(f"Eleicao recebida de no={id_remetente}; respondendo OK")
            self.iniciar_eleicao(f"Eleicao recebida de no={id_remetente}")
            return True
        return False

    def ao_receber_coordenador(self, id_remetente):
        with self.trava:
            self.lider = id_remetente
            self.ultimo_heartbeat = time.monotonic()
        self._evento_coordenador.set()
        self.log(f"NOVO COORDENADOR anunciado: no={id_remetente}")
        if id_remetente < self.id_no:
            self.iniciar_eleicao(f"coordenador no={id_remetente} tem id menor")

    def ao_receber_heartbeat(self, id_remetente):
        disputar = False
        with self.trava:
            self.ultimo_heartbeat = time.monotonic()
            if self.lider != id_remetente:
                if id_remetente > self.id_no:
                    self.lider = id_remetente
                    self._evento_coordenador.set()
                else:
                    disputar = True
        if disputar:
            self.iniciar_eleicao(f"heartbeat de no={id_remetente} com id menor")

    def marcar_suspeito(self, id_peer):
        with self.trava:
            self.ativos.discard(id_peer)
            era_lider = self.lider == id_peer
            if era_lider:
                self.lider = None
        if era_lider:
            self.log(f"líder no={id_peer} inacessível; disparando eleição")
            self.iniciar_eleicao(f"líder no={id_peer} suspeito")

    def reativar(self, id_peer):
        with self.trava:
            if id_peer not in self.ids_peers or id_peer in self.ativos:
                return
            self.ativos.add(id_peer)
            sou_lider = self.lider == self.id_no
        if sou_lider:
            self.log(f"no={id_peer} voltou a responder; reincluído na lista ativa")

    def _detector_falha(self):
        while not self._parar.wait(0.5):
            disparar = None
            with self.trava:
                agora = time.monotonic()
                if (self.lider is not None and self.lider != self.id_no
                        and agora - self.ultimo_heartbeat > config.TIMEOUT_LIDER):
                    self.log(f"HEARTBEAT PERDIDO: {config.HEARTBEATS_PERDIDOS} heartbeats "
                             f"sem notícias do líder no={self.lider}")
                    self.lider = None
                    disparar = "heartbeat perdido"
                elif self.lider is None and self._iniciado and not self._em_eleicao:
                    disparar = "nó sem líder"
            if disparar:
                self.iniciar_eleicao(disparar)

    def _enviar_heartbeats(self):
        while not self._parar.wait(config.INTERVALO_HEARTBEAT):
            with self.trava:
                if self.lider != self.id_no:
                    continue
                alvos = self.ativos - self._heartbeat_em_voo
                self._heartbeat_em_voo |= alvos
            for p in alvos:
                self.executor.submit(self._heartbeat_para, p)

    def _heartbeat_para(self, id_peer):
        try:
            self.cliente.chamar(id_peer, "Heartbeat", pb.HeartbeatMsg)
        finally:
            with self.trava:
                self._heartbeat_em_voo.discard(id_peer)
