from ag import AlgoritmoGenetico


def novo_ag(**kwargs):
    return AlgoritmoGenetico(semente=1, **kwargs)


def test_populacao_inicial():
    ag = novo_ag()
    assert len(ag.populacao) == 50
    assert all(len(ind) == 20 and all(0 <= g <= 100 for g in ind) for ind, _ in ag.populacao)


def test_torneio_devolve_o_melhor_dos_sorteados():
    ag = novo_ag(tamanho_torneio=50)
    assert ag.torneio() == ag.melhor()[0]


def test_cruzamento_aritmetico_fica_no_segmento():
    ag = novo_ag(taxa_cruzamento=1.0)
    p1, p2 = [0.0] * 20, [100.0] * 20
    filho = ag.cruzamento(p1, p2)
    assert len(set(filho)) == 1 and 0 <= filho[0] <= 100


def test_sem_cruzamento_copia_p1():
    ag = novo_ag(taxa_cruzamento=0.0)
    p1 = [1.0] * 20
    assert ag.cruzamento(p1, [2.0] * 20) == p1


def test_mutacao_respeita_limites():
    ag = novo_ag(prob_mutacao=1.0, sigma_mutacao=500)
    mutado = ag.mutacao([0.0] * 10 + [100.0] * 10)
    assert all(0 <= g <= 100 for g in mutado)


def test_elitismo_nao_piora_o_melhor():
    ag = novo_ag()
    anterior = ag.melhor()[1]
    for _ in range(20):
        ag.proxima_geracao()
        atual = ag.melhor()[1]
        assert atual >= anterior
        anterior = atual


def test_evolucao_melhora_fitness():
    ag = novo_ag()
    inicial = ag.melhor()[1]
    for _ in range(60):
        ag.proxima_geracao()
    assert ag.melhor()[1] > inicial
    assert ag.geracao == 60


def test_substituir_piores():
    ag = novo_ag()
    pior = min(f for _, f in ag.populacao)
    melhores = [ind for ind, _ in ag.melhores(5)]
    ag.substituir_piores(melhores)
    assert len(ag.populacao) == 50
    assert min(f for _, f in ag.populacao) >= pior
    assert sum(1 for ind, _ in ag.populacao if ind == melhores[0]) == 2
