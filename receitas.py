"""Seleção e validação de receitas a partir do estoque confirmado."""

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_CEILING, Decimal


# Cada alimento usa uma unidade no catálogo. A interface mostra a unidade
# antes do cadastro para evitar conversões implícitas, como ovos em gramas.
UNIDADES = {
    "Abobrinha": "un.",
    "Arroz": "g",
    "Arroz cozido": "g",
    "Aveia": "g",
    "Banana": "un.",
    "Batata": "un.",
    "Bolacha água e sal": "g",
    "Brócolis": "g",
    "Cebola": "un.",
    "Cenoura": "un.",
    "Creme de leite": "g",
    "Feijão cozido": "g",
    "Iogurte": "g",
    "Leite": "mL",
    "Macarrão": "g",
    "Mamão": "un.",
    "Manga": "un.",
    "Manteiga": "g",
    "Molho de tomate": "g",
    "Ovo": "un.",
    "Paçoca": "un.",
    "Pão": "fatia(s)",
    "Queijo": "g",
    "Talos de brócolis": "g",
    "Tomate": "un.",
}
SOBRAS_COZIDAS = frozenset({"Arroz cozido", "Feijão cozido"})
ANVISA = "https://www.gov.br/anvisa/pt-br/centraisdeconteudo/publicacoes/alimentos/manuais-guias-e-orientacoes/cartilha-boas-praticas-para-servicos-de-alimentacao.pdf"
VALOR_BRL = r"(?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d{1,2})?"


@dataclass(frozen=True)
class Alimento:
    nome: str
    quantidade: Decimal
    validade: date | None = None
    conservacao: str = "a_confirmar"
    unidade: str = ""

    def pendencia(self, hoje: date) -> str | None:
        if self.validade is not None and self.validade < hoje:
            return "validade vencida"
        if self.conservacao == "impropria":
            return "conservação inadequada ou sinais de deterioração"
        if self.conservacao != "conferida":
            return "confirme como foi armazenado e se ainda está próprio para uso"
        return None


@dataclass(frozen=True)
class ReferenciaPreco:
    fonte: str
    inicio: date
    fim: date
    lojas: int

    @property
    def periodo(self) -> str:
        return f"{self.inicio:%d/%m/%Y} a {self.fim:%d/%m/%Y}"


@dataclass(frozen=True)
class Preco:
    quantidade: Decimal
    centavos: int
    referencia: ReferenciaPreco | None = None


@dataclass(frozen=True)
class Receita:
    nome: str
    ingredientes: dict[str, int | str]
    minutos: int
    passos: tuple[str, ...]
    dica: str
    unidades: dict[str, str] = field(default_factory=dict)
    gerada_por_ia: bool = False


CATALOGO = (
    Receita("Abobrinha na frigideira", {"Abobrinha": 1}, 12, (
        "Lave a abobrinha e fatie com a casca.",
        "Cozinhe em frigideira antiaderente tampada, com um pouco de água. Retire a tampa quando ficar macia e deixe a água evaporar.",
    ), "A casca da própria abobrinha vai para a frigideira junto com a polpa."),
    Receita("Omelete de abobrinha", {"Abobrinha": 1, "Ovo": 2}, 15, (
        "Lave a abobrinha, rale com a casca e cozinhe em frigideira antiaderente até amaciar.",
        "Bata os ovos, misture com a abobrinha e cozinhe dos dois lados até que o ovo esteja firme.",
    ), "Aproveite a casca higienizada junto com a polpa."),
    Receita("Arroz com legumes e ovo", {"Arroz cozido": 150, "Cenoura": "0.5", "Ovo": 1}, 15, (
        "Rale a cenoura lavada e cozinhe em frigideira antiaderente com um pouco de água.",
        "Junte o arroz, aqueça bem e mexa. Adicione o ovo e mexa até que esteja totalmente cozido.",
    ), "Aproveite a cenoura com casca depois de higienizá-la."),
    Receita("Arroz e feijão de panela", {"Arroz cozido": 150, "Feijão cozido": 120}, 10, (
        "Misture o arroz e o feijão em uma panela. Use um pouco de água para dar umidade.",
        "Aqueça bem toda a mistura, mexendo para aquecer por igual.",
    ), "Aqueça só a porção que pretende comer."),
    Receita("Arroz de tomate e cenoura", {"Arroz": 80, "Tomate": 1, "Cenoura": "0.5"}, 25, (
        "Lave o tomate e a cenoura. Pique o tomate e rale a cenoura.",
        "Cozinhe o arroz em água com o tomate e a cenoura até os grãos ficarem macios.",
    ), "Use a cenoura higienizada com casca e aproveite o tomate inteiro."),
    Receita("Omelete de cenoura", {"Ovo": 2, "Cenoura": "0.5"}, 12, (
        "Lave e rale a cenoura. Bata os ovos e misture com a cenoura.",
        "Cozinhe dos dois lados em frigideira antiaderente até que todo o ovo esteja firme.",
    ), "Rale a cenoura com a casca higienizada."),
    Receita("Omelete de talos de brócolis", {"Ovo": 2, "Talos de brócolis": 30}, 15, (
        "Lave os talos, retire as partes mais fibrosas e pique o restante.",
        "Cozinhe os talos em um pouco de água até ficarem macios. Escorra e misture com os ovos batidos.",
        "Cozinhe em frigideira antiaderente dos dois lados até que os ovos estejam firmes.",
    ), "Os talos macios entram na receita junto com os ovos."),
    Receita("Omelete de legumes com talos", {"Ovo": 2, "Talos de brócolis": 30, "Cenoura": "0.5"}, 18, (
        "Lave os legumes. Pique os talos, descartando a parte muito fibrosa, e rale a cenoura.",
        "Cozinhe os legumes em um pouco de água até amaciarem. Escorra e junte os ovos batidos.",
        "Cozinhe os dois lados em frigideira antiaderente até que os ovos estejam firmes.",
    ), "A receita aproveita os talos do brócolis e a cenoura higienizada com casca."),
    Receita("Panqueca de banana e aveia", {"Banana": 2, "Aveia": 40}, 15, (
        "Amasse as bananas descascadas e incorpore a aveia aos poucos.",
        "Espalhe pequenas porções na frigideira antiaderente e doure os dois lados em fogo baixo.",
    ), "Bananas maduras deixam a massa doce. Aproveite a fruta inteira."),
    Receita("Banana amassada com farofa de bolacha", {"Banana": 1, "Bolacha água e sal": 15}, 5, (
        "Descasque e amasse a banana. Triture a bolacha e salpique por cima da banana.",
    ), "Use os pedaços quebrados que ficaram no pacote de bolachas."),
    Receita("Banana e paçoca amassadas", {"Banana": 1, "Paçoca": 1}, 5, (
        "Descasque e amasse a banana. Esfarele a paçoca por cima e misture.",
    ), "Use primeiro a banana mais madura que ainda estiver em boas condições."),
    Receita("Iogurte com banana e aveia", {"Iogurte": 120, "Banana": 1, "Aveia": 15}, 5, (
        "Descasque e corte a banana. Misture os pedaços com o iogurte e finalize com a aveia.",
    ), "Use a banana mais madura que ainda estiver em boas condições."),
    Receita("Mingau de aveia", {"Leite": 180, "Aveia": 30}, 10, (
        "Misture o leite e a aveia em uma panela. Cozinhe em fogo baixo, mexendo até engrossar.",
    ), "Meça a quantidade para preparar só a porção que pretende consumir."),
    Receita("Banana assada", {"Banana": 1}, 15, (
        "Descasque a banana e corte ao meio no comprimento.",
        "Asse em recipiente próprio até amolecer e dourar levemente.",
    ), "Use primeiro a banana mais madura que ainda estiver em boas condições."),
    Receita("Macarrão gratinado", {"Macarrão": 100, "Molho de tomate": 100, "Queijo": 40}, 20, (
        "Cozinhe o macarrão em água conforme a embalagem e escorra.",
        "Misture o molho aquecido, cubra com o queijo e aqueça até derreter.",
    ), "Rale para a cobertura as pontas de queijo que ainda estiverem próprias para consumo."),
    Receita("Torradas de frigideira", {"Pão": 2}, 8, (
        "Leve as fatias de pão à frigideira seca em fogo baixo. Vire assim que dourarem.",
    ), "Aproveite o pão amanhecido que esteja próprio para consumo, usando só as fatias de que precisa."),
    Receita("Pão na chapa com manteiga", {"Pão": 2, "Manteiga": 10}, 8, (
        "Passe a manteiga nas fatias e doure os dois lados em uma frigideira.",
    ), "Aproveite primeiro as fatias em boas condições do pacote aberto."),
    Receita("Brócolis ao creme", {"Brócolis": 130, "Creme de leite": 70}, 15, (
        "Higienize o brócolis. Pique os floretes e as partes macias dos talos.",
        "Cozinhe em água até amaciar. Escorra, incorpore o creme de leite e aqueça mexendo.",
    ), "Pique os talos finos para que cozinhem junto com os floretes."),
    Receita("Creme de mamão e manga", {"Mamão": "0.5", "Manga": 1}, 8, (
        "Higienize e descasque as frutas. Retire as sementes do mamão e o caroço da manga.",
        "Amasse ou bata a polpa das frutas até obter a consistência de creme.",
    ), "Use primeiro as frutas maduras em boas condições."),
    Receita("Batata e cebola de panela", {"Batata": 2, "Cebola": "0.5"}, 25, (
        "Lave as batatas, descasque e corte em cubos. Descasque e fatie a cebola.",
        "Cozinhe em água suficiente para amaciar. Deixe o restante da água reduzir, mexendo no fim.",
    ), "Reserve a parte da cebola que sobrar, identificada em um recipiente fechado na geladeira."),
    Receita("Ovos cozidos", {"Ovo": 2}, 13, (
        "Cubra os ovos com água em uma panela e cozinhe até que a clara e a gema estejam firmes.",
        "Resfrie brevemente com água corrente antes de descascar.",
    ), "Cozinhe apenas os ovos que pretende consumir na refeição."),
)


@dataclass(frozen=True)
class Uso:
    lote: Alimento
    quantidade: Decimal


@dataclass(frozen=True)
class Compra:
    nome: str
    embalagens: int
    preco: Preco

    @property
    def total(self) -> int:
        return self.embalagens * self.preco.centavos


@dataclass(frozen=True)
class Plano:
    receita: Receita
    usos: tuple[Uso, ...]
    compras: tuple[Compra, ...]
    faltam: dict[str, Decimal]

    @property
    def total(self) -> int:
        return sum(compra.total for compra in self.compras)


def centavos(valor: str) -> int:
    """Converte um valor em reais no formato brasileiro sem arredondamento."""
    valor = valor.strip()
    if len(valor) > 16 or not re.fullmatch(VALOR_BRL, valor):
        raise ValueError("Use um valor em reais, como 15 ou 15,50.")
    return int(Decimal(valor.replace(".", "").replace(",", ".")) * 100)


def reais(valor: int) -> str:
    inteiro, fracao = divmod(valor, 100)
    return f"R$ {inteiro:,}".replace(",", ".") + f",{fracao:02d}"


def quantidade_texto(valor: Decimal) -> str:
    return format(valor.normalize(), "f").replace(".", ",")


def separar_lotes(
    estoque: list[Alimento], hoje: date,
) -> tuple[dict[tuple[str, str], list[Alimento]], list[tuple[Alimento, str]]]:
    """Separa lotes aproveitáveis por alimento e unidade, em ordem de validade."""
    disponiveis = defaultdict(list)
    alertas = []
    for lote in sorted(estoque, key=lambda item: item.validade or date.max):
        pendencia = lote.pendencia(hoje)
        if pendencia:
            alertas.append((lote, pendencia))
        elif lote.quantidade > 0:
            unidade = UNIDADES.get(lote.nome, lote.unidade.strip())
            disponiveis[lote.nome, unidade].append(lote)
    return disponiveis, alertas


def sugerir(
    estoque: list[Alimento],
    precos: dict[str, Preco],
    limite: int | None,
    hoje: date,
    evitar: tuple[str, ...] = (),
    rapida: bool = False,
    *,
    receitas: tuple[Receita, ...] = CATALOGO,
) -> tuple[list[Plano], Plano | None, list[tuple[Alimento, str]]]:
    disponiveis, alertas = separar_lotes(estoque, hoje)

    aprovados = []
    incompletos = []
    for receita in receitas:
        if set(receita.ingredientes).intersection(evitar):
            continue
        usos = []
        compras = []
        faltam = {}
        for nome, quantidade in receita.ingredientes.items():
            unidade = receita.unidades.get(nome) or UNIDADES.get(nome, "")
            restante = Decimal(quantidade)
            for lote in disponiveis.get((nome, unidade), ()):
                usado = min(restante, lote.quantidade)
                usos.append(Uso(lote, usado))
                restante -= usado
                if restante == 0:
                    break
            if restante > 0:
                faltam[nome] = restante
                preco = precos.get(nome)
                if limite and preco and UNIDADES.get(nome) == unidade and preco.quantidade > 0 and preco.centavos > 0:
                    embalagens = int((restante / preco.quantidade).to_integral_value(rounding=ROUND_CEILING))
                    compras.append(Compra(nome, embalagens, preco))
        plano = Plano(receita, tuple(usos), tuple(compras), faltam)
        if (usos or not estoque) and len(compras) == len(faltam) and plano.total <= (limite or 0):
            aprovados.append(plano)
        elif usos:
            incompletos.append(plano)

    def prioridade(plano: Plano):
        urgentes = {uso.lote.nome: uso.lote.validade for uso in reversed(plano.usos)
                    if uso.lote.validade is not None and (uso.lote.validade - hoje).days <= 3}
        return (
            bool(plano.compras),
            not plano.usos,
            min(urgentes.values(), default=date.max),
            -len(urgentes),
            plano.receita.minutos if rapida else 0,
            -len({uso.lote.nome for uso in plano.usos}),
            plano.total,
            plano.receita.minutos,
        )

    incompleto = min(incompletos, key=prioridade, default=None)
    return sorted(aprovados, key=prioridade), incompleto, alertas
