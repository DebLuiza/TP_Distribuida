"""Relógio lógico de Lamport e registrador de logs no formato do trabalho."""

from datetime import datetime
import threading


class RelogioLamport:
    def __init__(self, inicial=0):
        self._valor = inicial
        self._trava = threading.Lock()

    def incrementar(self):
        with self._trava:
            self._valor += 1
            return self._valor

    def receber(self, ts_recebido):
        with self._trava:
            self._valor = max(self._valor, int(ts_recebido)) + 1
            return self._valor

    @property
    def valor(self):
        with self._trava:
            return self._valor


class Registrador:
    """Imprime eventos como: [hh:mm:ss.mmm][no=<id>][lamport=<ts>] <evento>."""

    _trava_saida = threading.Lock()

    def __init__(self, id_no, relogio):
        self.id_no = id_no
        self.relogio = relogio

    def formatar(self, evento: str, tempo: int | None = None) -> str:
        if tempo is None:
            tempo = self.relogio.valor
        agora = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        return f"[{agora}][no={self.id_no}][lamport={tempo}] {evento}"

    def __call__(self, evento):
        linha = self.formatar(evento)
        with Registrador._trava_saida:
            print(linha, flush=True)
        return linha