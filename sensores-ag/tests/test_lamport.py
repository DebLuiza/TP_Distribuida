import threading
import re

from lamport import Registrador, RelogioLamport


def test_incrementa_antes_de_enviar():
    relogio = RelogioLamport()
    assert relogio.incrementar() == 1
    assert relogio.incrementar() == 2
    assert relogio.valor == 2


def test_recebimento_usa_maximo_mais_um():
    relogio = RelogioLamport()
    relogio.incrementar()
    assert relogio.receber(10) == 11
    assert relogio.receber(3) == 12


def test_ordem_causal_entre_dois_nos():
    a, b = RelogioLamport(), RelogioLamport()
    envio = a.incrementar()
    recebimento = b.receber(envio)
    assert recebimento > envio


def test_thread_safe():
    relogio = RelogioLamport()

    def trabalhar():
        for _ in range(1000):
            relogio.incrementar()

    threads = [threading.Thread(target=trabalhar) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert relogio.valor == 8000

def test_formato_do_log():
        relogio = RelogioLamport(7)
        reg = Registrador(2, relogio)
        saida = reg.formatar("teste")
        assert re.match(
            r"^\[\d{2}:\d{2}:\d{2}\.\d{3}\]\[no=2\]\[lamport=7\] teste$",
            saida,
        )