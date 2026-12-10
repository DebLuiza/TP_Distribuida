"""Algoritmo genético local de cada ilha: população, operadores e gerações."""

import random
import threading

import config
from fitness import fitness as fitness_padrao


class AlgoritmoGenetico:
    """AG de uma ilha. A população tem lock pois a migração a altera em outra thread."""

    def __init__(self,
                 tamanho_populacao=config.TAMANHO_POPULACAO,
                 num_genes=2 * config.NUM_SENSORES,
                 funcao_fitness=fitness_padrao,
                 semente=None,
                 tamanho_torneio=config.TAMANHO_TORNEIO,
                 taxa_cruzamento=config.TAXA_CRUZAMENTO,
                 sigma_mutacao=config.SIGMA_MUTACAO,
                 prob_mutacao=config.PROB_MUTACAO,
                 num_elite=config.NUM_ELITE,
                 limite=config.LARGURA,
                 contar_avaliacoes=False):
        self.tamanho_populacao = tamanho_populacao
        self.num_genes = num_genes
        self.funcao_fitness = funcao_fitness
        self.tamanho_torneio = tamanho_torneio
        self.taxa_cruzamento = taxa_cruzamento
        self.sigma_mutacao = sigma_mutacao
        self.prob_mutacao = prob_mutacao
        self.num_elite = num_elite
        self.limite = limite
        self.contar_avaliacoes = contar_avaliacoes
        self.aleatorio = random.Random(semente)
        self.trava = threading.Lock()
        self._trava_avaliacoes = threading.Lock()
        self._avaliacoes = 0
        self.geracao = 0
        self.populacao = [self._avaliar(self._individuo_aleatorio())
                          for _ in range(tamanho_populacao)]

    def _individuo_aleatorio(self):
        return [self.aleatorio.uniform(0, self.limite) for _ in range(self.num_genes)]

    def _avaliar(self, individuo):
        if self.contar_avaliacoes:
            with self._trava_avaliacoes:
                self._avaliacoes += 1
        return (individuo, self.funcao_fitness(individuo))

    @property
    def avaliacoes(self):
        with self._trava_avaliacoes:
            return self._avaliacoes

    def _limitar(self, valor):
        return min(self.limite, max(0.0, valor))

    def torneio(self, populacao=None):
        populacao = self.populacao if populacao is None else populacao
        competidores = self.aleatorio.sample(populacao, self.tamanho_torneio)
        return max(competidores, key=lambda par: par[1])[0]

    def cruzamento(self, pai1, pai2):
        """filho = a*p1 + (1-a)*p2; sem cruzamento, o filho é cópia de p1."""
        if self.aleatorio.random() >= self.taxa_cruzamento:
            return list(pai1)
        alfa = self.aleatorio.random()
        return [alfa * g1 + (1 - alfa) * g2 for g1, g2 in zip(pai1, pai2)]

    def mutacao(self, individuo):
        return [self._limitar(gene + self.aleatorio.gauss(0, self.sigma_mutacao))
                if self.aleatorio.random() < self.prob_mutacao else gene
                for gene in individuo]

    def proxima_geracao(self):
        with self.trava:
            atual = list(self.populacao)
        ordenada = sorted(atual, key=lambda par: par[1], reverse=True)
        nova = ordenada[:self.num_elite]
        while len(nova) < self.tamanho_populacao:
            pai1 = self.torneio(atual)
            pai2 = self.torneio(atual)
            filho = self.mutacao(self.cruzamento(pai1, pai2))
            nova.append(self._avaliar(filho))
        with self.trava:
            self.populacao = nova
            self.geracao += 1
            return self.geracao

    def melhores(self, quantidade=1):
        with self.trava:
            ordenada = sorted(self.populacao, key=lambda par: par[1], reverse=True)
        return [(list(ind), fit) for ind, fit in ordenada[:quantidade]]

    def melhor(self):
        return self.melhores(1)[0]

    def substituir_piores(self, novos):
        if not novos:
            return
        avaliados = [self._avaliar(list(ind)) for ind in novos]
        with self.trava:
            self.populacao.sort(key=lambda par: par[1], reverse=True)
            corte = max(0, len(self.populacao) - len(avaliados))
            self.populacao = self.populacao[:corte] + avaliados[:len(self.populacao) - corte]
