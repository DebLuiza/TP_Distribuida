"""Nó do sistema: servidor gRPC + threads de sensor, heartbeat/eleição e AG."""

import argparse
import csv
import heapq
import json
import os
import random
import shutil
import threading
import time
from concurrent import futures
from datetime import datetime
from pathlib import Path

import grpc

import config
from ag import AlgoritmoGenetico
from cliente import ClienteNos, pb, pb_grpc
from eleicao import Bully
from lamport import Registrador, RelogioLamport


def aguardar_lider(bully, evento_parar, timeout: float) -> bool:
    """Espera a eleição terminar sem bloquear indefinidamente o nó."""
    limite = time.monotonic() + timeout
    while not evento_parar.is_set():
        if bully.lider_atual() is not None:
            return True
        restante = limite - time.monotonic()
        if restante <= 0:
            return False
        evento_parar.wait(min(0.05, restante))
    return False


def salvar_resultado_benchmark(id_no: int, geracao: int, fitness: float) -> Path:
    """Publica atomicamente o melhor resultado final de uma ilha local."""
    diretorio = Path(config.DIR_RESULTADOS)
    diretorio.mkdir(parents=True, exist_ok=True)
    destino = diretorio / f"benchmark_no_{id_no}.json"
    temporario = diretorio / f"benchmark_no_{id_no}.{os.getpid()}.tmp"
    dados = {"id_no": id_no, "geracao": geracao, "fitness": fitness}
    with temporario.open("w", encoding="utf-8") as arquivo:
        json.dump(dados, arquivo, ensure_ascii=False, indent=2)
    os.replace(temporario, destino)
    return destino


def salvar_metricas_benchmark(id_no: int, metricas: dict) -> Path:
    """Publica atomicamente as métricas de desempenho de uma ilha."""
    diretorio = Path(config.DIR_RESULTADOS)
    diretorio.mkdir(parents=True, exist_ok=True)
    destino = diretorio / f"benchmark_metricas_no_{id_no}.json"
    temporario = diretorio / f"benchmark_metricas_no_{id_no}.{os.getpid()}.tmp"
    dados = {"id_no": id_no, **metricas}
    with temporario.open("w", encoding="utf-8") as arquivo:
        json.dump(dados, arquivo, ensure_ascii=False, indent=2)
    os.replace(temporario, destino)
    return destino


def registrar_progresso_benchmark(id_no: int, geracao: int, tempo_s: float,
                                  fitness: float, avaliacoes: int) -> None:
    """Anexa um ponto de progresso para comparar fitness no mesmo tempo."""
    diretorio = Path(config.DIR_RESULTADOS)
    diretorio.mkdir(parents=True, exist_ok=True)
    caminho = diretorio / f"benchmark_curva_no_{id_no}.csv"
    novo = not caminho.exists()
    with caminho.open("a", encoding="utf-8", newline="") as arquivo:
        escritor = csv.writer(arquivo)
        if novo:
            escritor.writerow(["geracao", "tempo_s", "melhor_fitness", "avaliacoes"])
        escritor.writerow([geracao, f"{tempo_s:.6f}", f"{fitness:.12f}", avaliacoes])


class Agregador:
    """Papel de líder: consolida migrações, guarda o melhor global e registra leituras."""

    def __init__(self, log, executor):
        self.log = log
        self.executor = executor
        self.trava = threading.Lock()
        self.pool = []
        self.melhor = None
        self.ultima_linha_historico = None
        self.leituras = []
        self.finalizado = False

    def assumir(self):
        """Ao virar líder, continua a partir da réplica local em memória ou disco."""
        with self.trava:
            if os.path.exists(config.ARQ_MELHOR_GLOBAL):
                with open(config.ARQ_MELHOR_GLOBAL, encoding="utf-8") as f:
                    dados = json.load(f)
                if self.melhor is None or dados["fitness"] > self.melhor["fitness"]:
                    self.melhor = dados
            if self.melhor is not None:
                self._inserir_pool([(self.melhor["individuo"], self.melhor["fitness"])])
                self._salvar_json()

    def sincronizar_remoto(self, geracao, individuos):
        """Atualiza a réplica local do melhor global a partir da resposta do líder."""
        if not individuos:
            return
        with self.trava:
            self._inserir_pool(individuos)
            topo_ind, topo_fit = self.pool[0]
            if self.melhor is None or topo_fit > self.melhor["fitness"]:
                self.melhor = {
                    "fitness": topo_fit,
                    "individuo": topo_ind,
                    "geracao": geracao,
                    "timestamp": datetime.now().isoformat(timespec="seconds"),
                }
                self._salvar_json()

    def _inserir_pool(self, individuos):
        vistos = {tuple(round(x, 6) for x in ind) for ind, _ in self.pool}
        for ind, fit in individuos:
            chave = tuple(round(x, 6) for x in ind)
            if chave not in vistos:
                vistos.add(chave)
                self.pool.append((list(ind), fit))
        self.pool.sort(key=lambda par: par[1], reverse=True)
        del self.pool[config.TAMANHO_POOL_GLOBAL:]

    def consolidar(self, id_origem, geracao, individuos):
        """Junta os migrantes ao pool global e devolve os 5 melhores globais."""
        with self.trava:
            self._inserir_pool(individuos)
            topo_ind, topo_fit = self.pool[0]
            melhorou = self.melhor is None or topo_fit > self.melhor["fitness"]
            if melhorou:
                self.melhor = {"fitness": topo_fit, "individuo": topo_ind, "geracao": geracao,
                               "timestamp": datetime.now().isoformat(timespec="seconds")}
                self._salvar_json()
            self._registrar_historico(geracao, self.melhor["fitness"])
            melhores = [(list(i), f) for i, f in self.pool[:config.NUM_MIGRANTES]]
            finalizado = self.finalizado
        if melhorou:
            self.log(f"NOVO MELHOR GLOBAL: fitness={topo_fit:.4f} (origem no={id_origem}, "
                     f"geração {geracao}) salvo em melhor_global.json")
        self.log(f"geração {geracao}: melhor fitness global = {self.melhor['fitness']:.4f}")
        if melhorou and finalizado:
            self.executor.submit(self.finalizar)
        return melhores

    def _salvar_json(self):
        os.makedirs(config.DIR_RESULTADOS, exist_ok=True)
        temporario = f"{config.ARQ_MELHOR_GLOBAL}.{os.getpid()}.tmp"
        with open(temporario, "w", encoding="utf-8") as f:
            json.dump(self.melhor, f, indent=2)
        try:
            os.replace(temporario, config.ARQ_MELHOR_GLOBAL)
        except OSError:
            if os.path.exists(temporario):
                os.remove(temporario)

    def _registrar_historico(self, geracao, melhor_fitness):
        linha = (geracao, f"{melhor_fitness:.6f}")
        if linha == self.ultima_linha_historico:
            return
        self.ultima_linha_historico = linha
        os.makedirs(config.DIR_RESULTADOS, exist_ok=True)
        novo = not os.path.exists(config.ARQ_HISTORICO)
        with open(config.ARQ_HISTORICO, "a", newline="", encoding="utf-8") as f:
            escritor = csv.writer(f)
            if novo:
                escritor.writerow(["geracao", "melhor_fitness_global"])
            escritor.writerow(linha)

    def registrar_leitura(self, id_no, valor, ts_lamport):
        with self.trava:
            heapq.heappush(self.leituras, (ts_lamport, id_no, valor))

    def descarregar_leituras(self):
        """Grava no log as leituras acumuladas, ordenadas por (ts_lamport, id_no)."""
        with self.trava:
            pendentes = [heapq.heappop(self.leituras) for _ in range(len(self.leituras))]
        if not pendentes:
            return
        os.makedirs(config.DIR_RESULTADOS, exist_ok=True)
        with open(config.ARQ_LEITURAS, "a", encoding="utf-8") as f:
            for ts, id_no, valor in pendentes:
                linha = self.log(f"leitura recebida: origem=no{id_no} ts_leitura={ts} "
                                 f"valor={valor:.2f}")
                f.write(linha + "\n")

    def finalizar(self):
        with self.trava:
            self.finalizado = True
            melhor = dict(self.melhor) if self.melhor else None
        if melhor is None:
            self.log("fim do AG: nenhum resultado global consolidado ainda")
            return
        genes = ", ".join(f"{x:.2f}" for x in melhor["individuo"])
        self.log(f"MELHOR INDIVÍDUO GLOBAL: fitness={melhor['fitness']:.4f} "
                 f"(geração {melhor['geracao']}) -> [{genes}]")
        from plot import desenhar_solucao
        caminho = desenhar_solucao(melhor["individuo"])
        self.log(f"solução desenhada em {caminho}")


class ServicoNo(pb_grpc.NoServiceServicer):

    def __init__(self, no):
        self.no = no

    def _receber(self, requisicao):
        self.no.relogio.receber(requisicao.ts_lamport)
        self.no.bully.reativar(requisicao.id_no)

    def _ts(self):
        return self.no.relogio.incrementar()

    def _lider(self):
        lider = self.no.bully.lider_atual()
        return -1 if lider is None else lider

    def EnviarLeitura(self, requisicao, contexto):
        self._receber(requisicao)
        ok = self.no.bully.sou_lider()
        if ok:
            self.no.agregador.registrar_leitura(requisicao.id_no, requisicao.valor,
                                                requisicao.ts_lamport)
        return pb.Ack(id_no=self.no.id_no, ts_lamport=self._ts(), ok=ok, lider=self._lider())

    def Heartbeat(self, requisicao, contexto):
        self._receber(requisicao)
        self.no.bully.ao_receber_heartbeat(requisicao.id_no)
        return pb.Ack(id_no=self.no.id_no, ts_lamport=self._ts(), ok=True, lider=self._lider())

    def Migrar(self, requisicao, contexto):
        self._receber(requisicao)
        self.no.log(f"migração recebida de no={requisicao.id_no} (geração {requisicao.geracao}, "
                    f"{len(requisicao.individuos)} indivíduos)")
        if not self.no.bully.sou_lider():
            return pb.Populacao(id_no=self.no.id_no, ts_lamport=self._ts(),
                                geracao=requisicao.geracao)
        recebidos = [(list(i.genes), i.fitness) for i in requisicao.individuos]
        melhores = self.no.agregador.consolidar(requisicao.id_no, requisicao.geracao, recebidos)
        return pb.Populacao(id_no=self.no.id_no, ts_lamport=self._ts(), geracao=requisicao.geracao,
                            individuos=[pb.Individuo(genes=ind, fitness=fit)
                                        for ind, fit in melhores])

    def Eleicao(self, requisicao, contexto):
        self._receber(requisicao)
        ok = self.no.bully.ao_receber_eleicao(requisicao.id_no)
        return pb.EleicaoResp(id_no=self.no.id_no, ts_lamport=self._ts(), ok=ok)

    def Coordenador(self, requisicao, contexto):
        self._receber(requisicao)
        self.no.bully.ao_receber_coordenador(requisicao.id_no)
        return pb.Ack(id_no=self.no.id_no, ts_lamport=self._ts(), ok=True, lider=self._lider())


class No:
    def __init__(self, args):
        self.id_no = args.id
        self.args = args
        self.relogio = RelogioLamport()
        self.log = Registrador(self.id_no, self.relogio)
        self.peers = interpretar_peers(args.peers, self.id_no)
        self.executor = futures.ThreadPoolExecutor(max_workers=32)
        self.parar = threading.Event()
        self.cliente = ClienteNos(self.id_no, self.peers, self.relogio, self.log,
                                  ao_falhar=self._ao_falhar_peer)
        self.bully = Bully(self.id_no, self.peers.keys(), self.cliente, self.log, self.executor)
        self.bully.ao_assumir = self._ao_assumir
        self.agregador = Agregador(self.log, self.executor)
        semente = None if args.semente is None else args.semente + self.id_no
        self.ag = AlgoritmoGenetico(
            semente=semente, contar_avaliacoes=args.aguardar_lider)
        self.aleatorio = random.Random(semente)
        self.inicio_benchmark = float(os.environ.get(
            "SENSORES_BENCHMARK_START", self._relogio_benchmark()))
        self.fitness_alvo = float(os.environ.get(
            "SENSORES_FITNESS_ALVO", getattr(args, "fitness_alvo", 0.8)))
        self.tempo_alvo_s = None
        self._trava_tempo_alvo = threading.Lock()
        self._trava_curva_benchmark = threading.Lock()
        self.ag_concluido = threading.Event()
        self._trava_migracao = threading.Lock()
        self._migrando = False

    def _ao_falhar_peer(self, id_peer):
        self.bully.marcar_suspeito(id_peer)

    def _ao_assumir(self):
        self.agregador.assumir()
        if self.ag_concluido.is_set():
            self.executor.submit(self.agregador.finalizar)

    def _thread_ag(self):
        if self.args.aguardar_lider:
            self._registrar_progresso_benchmark(0)
            timeout = config.ATRASO_ELEICAO_INICIAL + config.TIMEOUT_COORDENADOR + 1.0
            self.log(f"benchmark: aguardando líder por até {timeout:.1f}s antes do AG")
            if not aguardar_lider(self.bully, self.parar, timeout):
                self.log("benchmark: eleição não terminou; AG não iniciado")
                return
        self.log(f"AG iniciado: população={self.ag.tamanho_populacao}, "
                 f"gerações={self.args.geracoes}")
        for _ in range(self.args.geracoes):
            if self.parar.is_set():
                return
            geracao = self.ag.proxima_geracao()
            if self.args.aguardar_lider:
                self._registrar_progresso_benchmark(geracao)
            if geracao % config.INTERVALO_MIGRACAO == 0:
                self.log(f"geração {geracao}: melhor fitness local = {self.ag.melhor()[1]:.4f}")
                self._disparar_migracao(geracao)
            self.parar.wait(self.args.atraso)
        if self.args.aguardar_lider:
            self._aguardar_migracao_benchmark()
        self.ag_concluido.set()
        individuo, valor = self.ag.melhor()
        if self.bully.sou_lider():
            self.agregador.finalizar()
        if self.args.aguardar_lider:
            salvar_resultado_benchmark(self.id_no, self.ag.geracao, valor)
        self.log(f"AG concluído ({self.args.geracoes} gerações); melhor local = {valor:.4f}. "
                 f"Nó segue ativo (Ctrl+C para sair)")
        if self.args.aguardar_lider:
            self._aguardar_barreira_metricas()
            self.parar.set()
            self.bully.parar()
            self.executor.shutdown(wait=True, cancel_futures=True)
            salvar_metricas_benchmark(self.id_no, {
                "geracoes": self.ag.geracao,
                "melhor_fitness": self.ag.melhor()[1],
                "avaliacoes": self.ag.avaliacoes,
                "tempo_alvo_s": self._ler_tempo_alvo(),
                **self.cliente.metricas_rpc(),
            })
            self.log("benchmark: metricas RPC e fitness coletadas apos barreira")

    def _disparar_migracao(self, geracao):
        """Nunca bloqueia o AG: a migração remota roda em outra thread."""
        with self._trava_migracao:
            if self._migrando:
                self.log("migração anterior ainda pendente; janela ignorada")
                return
            self._migrando = True
        melhores = self.ag.melhores(config.NUM_MIGRANTES)
        lider = self.bully.lider_atual()
        if lider is None:
            self.log("sem líder conhecido; migração adiada para a próxima janela")
            self._fim_migracao()
        elif lider == self.id_no:
            recebidos = self.agregador.consolidar(self.id_no, geracao, melhores)
            self.ag.substituir_piores([ind for ind, _ in recebidos])
            if self.args.aguardar_lider:
                self._registrar_progresso_benchmark(geracao)
            self.log("migração local consolidada; 5 piores substituídos pelos 5 melhores globais")
            self._fim_migracao()
        else:
            self.executor.submit(self._migrar_remoto, lider, geracao, melhores)

    def _migrar_remoto(self, lider, geracao, melhores):
        try:
            self.log(f"migração enviada ao líder no={lider} (geração {geracao}, top-5)")
            resposta = self.cliente.chamar(
                lider, "Migrar", pb.Populacao, geracao=geracao,
                individuos=[pb.Individuo(genes=ind, fitness=fit) for ind, fit in melhores])
            if resposta is None:
                self.log("migração falhou; AG continua e tenta na próxima janela")
            elif not resposta.individuos:
                self.log(f"no={lider} não é mais líder; migração descartada")
            else:
                recebidos = [(list(i.genes), i.fitness) for i in resposta.individuos]
                self.ag.substituir_piores([ind for ind, _ in recebidos])
                self.agregador.sincronizar_remoto(resposta.geracao, recebidos)
                if self.args.aguardar_lider:
                    self._registrar_progresso_benchmark(self.ag.geracao)
                melhor = max(i.fitness for i in resposta.individuos)
                self.log(f"migração recebida do líder no={lider}: top-5 global "
                         f"(melhor={melhor:.4f}) substituiu os 5 piores")
        except Exception as erro:  # o AG não pode morrer por erro de rede
            self.log(f"erro na migração: {erro}")
        finally:
            self._fim_migracao()

    def _fim_migracao(self):
        with self._trava_migracao:
            self._migrando = False

    def _registrar_progresso_benchmark(self, geracao):
        _, valor = self.ag.melhor()
        tempo_s = max(0.0, self._relogio_benchmark() - self.inicio_benchmark)
        if valor >= self.fitness_alvo:
            with self._trava_tempo_alvo:
                if self.tempo_alvo_s is None:
                    self.tempo_alvo_s = tempo_s
        with self._trava_curva_benchmark:
            registrar_progresso_benchmark(
                self.id_no, geracao, tempo_s, valor, self.ag.avaliacoes)

    @staticmethod
    def _relogio_benchmark():
        return getattr(time, config.RELOGIO_BENCHMARK)()

    def _ler_tempo_alvo(self):
        with self._trava_tempo_alvo:
            return self.tempo_alvo_s

    def _aguardar_migracao_benchmark(self):
        limite = (time.monotonic() + config.TIMEOUT_RPC *
                  (len(config.BACKOFF_RETRY) + 1) + sum(config.BACKOFF_RETRY) + 1.0)
        while time.monotonic() < limite:
            with self._trava_migracao:
                if not self._migrando:
                    return
            time.sleep(0.01)

    def _aguardar_barreira_metricas(self):
        caminho = os.environ.get("SENSORES_BENCHMARK_BARRIER")
        if not caminho:
            return
        limite = time.monotonic() + float(os.environ.get(
            "SENSORES_BENCHMARK_BARRIER_TIMEOUT", "120"))
        while not self.parar.is_set() and time.monotonic() < limite:
            if os.path.exists(caminho):
                return
            self.parar.wait(0.01)
        self.log("benchmark: barreira de metricas ausente; usando coleta local")

    def _thread_sensor(self):
        temperatura = self.aleatorio.uniform(25.0, 35.0)
        while not self.parar.wait(config.INTERVALO_LEITURA):
            temperatura = min(config.TEMP_MAX, max(config.TEMP_MIN,
                                                   temperatura + self.aleatorio.gauss(0, 0.5)))
            valor = min(config.TEMP_MAX, max(config.TEMP_MIN,
                                             temperatura + self.aleatorio.gauss(0, 0.3)))
            lider = self.bully.lider_atual()
            if lider is None:
                self.log(f"sem líder; leitura {valor:.2f} descartada")
            elif lider == self.id_no:
                ts = self.relogio.incrementar()
                self.agregador.registrar_leitura(self.id_no, valor, ts)
            else:
                resposta = self.cliente.chamar(lider, "EnviarLeitura", pb.Leitura, valor=valor)
                if resposta is not None:
                    estado = "ok" if resposta.ok else f"recusada, líder indicado={resposta.lider}"
                    self.log(f"leitura enviada ao líder no={lider}: valor={valor:.2f} ({estado})")

    def _thread_leituras(self):
        while not self.parar.wait(config.INTERVALO_LEITURA):
            if self.bully.sou_lider():
                self.agregador.descarregar_leituras()

    def executar(self):
        servidor = grpc.server(futures.ThreadPoolExecutor(max_workers=16))
        pb_grpc.add_NoServiceServicer_to_server(ServicoNo(self), servidor)
        endereco = f"{self.args.host}:{self.args.port}"
        servidor.add_insecure_port(endereco)
        servidor.start()
        self.log(f"servidor gRPC ouvindo em {endereco}; peers={self.peers}")

        self.bully.iniciar()
        for alvo in (self._thread_ag, self._thread_sensor, self._thread_leituras):
            threading.Thread(target=alvo, daemon=True).start()
        try:
            while True:
                time.sleep(0.5)
        except KeyboardInterrupt:
            self.log("encerrando nó (Ctrl+C)")
        finally:
            self.parar.set()
            self.bully.parar()
            servidor.stop(0)
            self.executor.shutdown(wait=False, cancel_futures=True)
            os._exit(0)


def interpretar_peers(texto, id_proprio):
    """'1:localhost:50051,2:192.168.0.10:50052' -> {1: 'localhost:50051', ...}"""
    peers = {}
    for item in filter(None, (p.strip() for p in (texto or "").split(","))):
        id_texto, host, porta = item.rsplit(":", 2)
        if int(id_texto) != id_proprio:
            peers[int(id_texto)] = f"{host}:{int(porta)}"
    return peers


def ler_argumentos():
    parser = argparse.ArgumentParser(description="Nó do AG distribuído / rede de sensores")
    parser.add_argument("--id", type=int, required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--peers", default="", help="lista id:host:porta separada por vírgulas")
    parser.add_argument("--host", default="[::]", help="endereço de escuta (padrão: todas)")
    parser.add_argument("--geracoes", type=int, default=config.NUM_GERACOES)
    parser.add_argument("--atraso", type=float, default=config.ATRASO_GERACAO,
                        help="pausa entre gerações em segundos")
    parser.add_argument("--semente", type=int, default=None)
    parser.add_argument("--aguardar-lider", action="store_true",
                        help="aguarda a eleição antes do AG (uso pelo benchmark)")
    parser.add_argument("--fitness-alvo", type=float, default=0.8,
                        help="alvo de fitness para medir tempo no benchmark")
    parser.add_argument("--limpar", action="store_true",
                        help="apaga resultados/ antes de iniciar")
    return parser.parse_args()


if __name__ == "__main__":
    argumentos = ler_argumentos()
    if argumentos.limpar:
        shutil.rmtree(config.DIR_RESULTADOS, ignore_errors=True)
    No(argumentos).executar()