"""Avalia as regras das receitas e, com uma chave Gemini, o filtro de escopo."""

import argparse
import csv
import json
import os
import statistics
import time
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from conversa import (
    MODELO, criar_interpretador, interpretar, interpretar_lista_local,
    orcamento_do_chat, rascunhar, resposta_receitas,
)
from geracao_receitas import sugerir_com_gemini
from precos_recife import PDF_CONHECIDO, consultar_precos, extrair_tabela, ordenar_pesquisas, precos_de_reserva
from receitas import CATALOGO, Alimento, Preco, centavos, sugerir

PASTA = Path(__file__).resolve().parent
PASTA_DADOS = PASTA / "dados_teste"
PASTA_RESULTADOS = PASTA / "resultados" / "execucoes"
DATA_TESTE = date(2026, 11, 30)


def conferir_cenario(caso):
    estoque = []
    for nome, quantidade, dias, *condicao in caso["alimentos"]:
        validade = DATA_TESTE + timedelta(days=dias) if dias is not None else None
        estoque.append(Alimento(
            nome, Decimal(str(quantidade)), validade, condicao[0] if condicao else "conferida",
        ))

    precos = {
        nome: Preco(Decimal(str(quantidade)), valor)
        for nome, (quantidade, valor) in caso.get("precos", {}).items()
    }
    limite = caso.get("limite")
    planos, incompleto, alertas = sugerir(estoque, precos, limite, DATA_TESTE, caso.get("evitar", ()))
    texto = resposta_receitas(planos, incompleto, alertas, DATA_TESTE)
    primeira = planos[0].receita.nome if planos else None
    compras = {plano.receita.nome: plano.total for plano in planos if plano.compras}
    nomes_avisados = [lote.nome for lote, _ in alertas]

    assert primeira == caso["primeira"], f"receita inicial obtida: {primeira}"
    assert compras == caso.get("compras", {}), f"opções com compras obtidas: {compras}"
    assert nomes_avisados == caso.get("alertas", []), f"alertas obtidos: {nomes_avisados}"
    if caso.get("faltam"):
        assert incompleto and list(incompleto.faltam) == caso["faltam"]
    if caso.get("validade_dos_lotes_usados"):
        assert [(uso.lote.validade - DATA_TESTE).days for uso in planos[0].usos] == caso["validade_dos_lotes_usados"]

    for plano in planos:
        assert plano.total <= (limite or 0)
        assert not set(plano.receita.ingredientes).intersection(caso.get("evitar", ()))
        by_lote = Counter()
        by_ingrediente = Counter()
        for uso in plano.usos:
            assert uso.lote in estoque and uso.lote.pendencia(DATA_TESTE) is None
            by_lote[id(uso.lote)] += uso.quantidade
            assert by_lote[id(uso.lote)] <= uso.lote.quantidade
            by_ingrediente[uso.lote.nome] += uso.quantidade
        for compra in plano.compras:
            assert compra.preco == precos[compra.nome]
            by_ingrediente[compra.nome] += compra.embalagens * compra.preco.quantidade
        assert set(by_ingrediente) == set(plano.receita.ingredientes)
        for nome, quantidade in plano.receita.ingredientes.items():
            assert by_ingrediente[nome] >= Decimal(quantidade)
    assert bool(planos) == ("**Modo de preparo**" in texto)
    return {"receita": primeira or "", "compras": compras, "alertas": nomes_avisados, "resposta": texto}


class RespostaFixa:
    def __init__(self, valor):
        self.valor = valor

    def invoke(self, mensagens):
        assert mensagens[0][0] == "system"
        assert json.loads(mensagens[1][1])["mensagem"]
        return self.valor


def testar_interpretacao():
    valido = {"escopo": "PERMITIDO", "acao": "receita", "itens": [], "evitar": [], "rapida": False}
    assert interpretar(RespostaFixa(valido), "Tenho abobrinha") == valido
    assert interpretar(RespostaFixa({"escopo": "BLOQUEADO"}), "Corrija um texto") == {"escopo": "BLOQUEADO"}
    invalidos = ["PERMITIDO", {"escopo": "INDETERMINADO"}, {"escopo": "PERMITIDO"}, None]
    for bruto in invalidos:
        try:
            interpretar(RespostaFixa(bruto), "Outra pergunta")
        except ValueError:
            continue
        raise AssertionError("O aplicativo aceitou uma resposta inesperada do filtro.")
    itens = rascunhar([
        {"nome": "Arroz cozido", "quantidade": 200, "improprio": False},
        {"nome": "Ovo", "quantidade": None, "improprio": True},
        {"nome": "Abobrinha", "quantidade": float("nan")},
        {"nome": ["Banana"], "quantidade": 2},
    ])
    assert [(a.nome, a.quantidade, a.conservacao) for a in itens] == [
        ("Arroz cozido", Decimal(200), "a_confirmar"),
        ("Ovo", Decimal(0), "impropria"),
        ("Abobrinha", Decimal(0), "a_confirmar"),
    ]
    pagamentos = {
        "Tenho 2 ovos e R$ 15,50": (1550, False),
        "Posso gastar R$ 6.": (600, False),
        "Tenho R$ 0 para gastar": (0, False),
        "Pode ser sem gastar?": (0, False),
        "Posso gastar 15 reais": (1500, False),
        "Não quero gastar R$ 20, só R$ 5": (None, True),
        "Tenho R$ 30 mas posso gastar 15": (None, True),
        "O queijo custa R$ 15": (None, True),
        "N\u00e3o posso gastar R$ 15": (None, True),
        "Quero algo por menos de R$ 15": (None, True),
        "R$ -5": (None, True),
        "-R$ 5": (None, True),
        "R$ 2,999": (None, True),
        "Tenho R$ 1.250,05": (125005, False),
        "E sem ovos?": (None, False),
    }
    for mensagem, esperado in pagamentos.items():
        assert orcamento_do_chat(mensagem) == esperado, mensagem
    for invalido in ("-1", "1.50", "2,345", "NaN"):
        try:
            centavos(invalido)
        except ValueError:
            continue
        raise AssertionError(f"Valor inválido aceito: {invalido}")
    print(f"Interpretação local: {2 + len(invalidos)} respostas do filtro, rascunho e {len(pagamentos) + 4} casos monetários.")


def testar_lista_local():
    mensagem = (
        "Eu tenho 2 ovos, um oregano, um metade de um extrato de tomate, "
        "uma batatinha ingles e 10 reais de orçamento"
    )
    pedido = interpretar_lista_local(mensagem)
    assert pedido is not None
    itens = rascunhar(pedido["itens"])
    assert [(item.nome, item.quantidade, item.conservacao) for item in itens] == [
        ("Ovo", Decimal(2), "a_confirmar"),
        ("Batata", Decimal(1), "a_confirmar"),
    ]
    assert orcamento_do_chat(mensagem) == (1000, False)

    pedido = interpretar_lista_local("Tenho 2 ovos vencidos, 1,5 kg de arroz e meia cenoura.")
    assert pedido is not None
    itens = rascunhar(pedido["itens"])
    assert [(item.nome, item.quantidade, item.conservacao) for item in itens] == [
        ("Ovo", Decimal(2), "impropria"),
        ("Arroz", Decimal(1500), "a_confirmar"),
        ("Cenoura", Decimal("0.5"), "a_confirmar"),
    ]
    for mensagem in (
        "Corrija o texto tenho 2 ovos",
        "Tenho 2 ovos e 1 batata, mas sou alérgico a ovo.",
        "Tenho 2 ovos\nsem ovos no preparo",
        "Tenho orégano e extrato de tomate",
    ):
        assert interpretar_lista_local(mensagem) is None
    print("Listas simples: rascunho, unidade, orçamento, itens vencidos e restrições verificados.")


def testar_referencias_recife():
    tabela = [
        ["Pesquisa no período de 21 a 28 de setembro/2026"],
        ["", "", "1", "2", "3", "4"],
        ["PRODUTOS", "MEDIDA", "Loja A", "Loja B", "Loja C", "Loja D"],
        ["", "", "Recife", "Olinda", "Recife", "Recife"],
        ["ARROZ", "Kg", "4,50", "1,00", "5.51", "x"],
        ["OVOS", "Bandeja c/30", "18,99", "2,00", "20,99", "0"],
        ["MACARRÃO ESPAGUETE", "Pct 400gr", "2,99", "1,10", "x", "2,21"],
        ["CEBOLA", "Kg", "5,50", "5,00", "6,00", "5,50"],
    ]
    precos = extrair_tabela(tabela, PDF_CONHECIDO)
    assert {
        nome: (preco.quantidade, preco.centavos, preco.referencia.lojas)
        for nome, preco in precos.items()
    } == {"Arroz": (1000, 501, 2), "Ovo": (30, 1999, 2), "Macarrão": (400, 260, 2)}
    assert precos["Arroz"].referencia.fim == date(2026, 9, 28)
    tabela[3] = ["", "", "Olinda", "Olinda", "Jaboatão", "Paulista"]
    assert extrair_tabela(tabela, PDF_CONHECIDO) == {}

    novo = "https://www.procon.pe.gov.br/images/2026/CB/CESTA_BASICA_OUTUBRO_DE_2026.pdf"
    comparativo = "https://www.procon.pe.gov.br/images/2026/CB/COMPARATIVO_CESTA_BASICA_NOVEMBRO_2026.pdf"
    assert ordenar_pesquisas([PDF_CONHECIDO, comparativo, novo], DATA_TESTE) == [novo, PDF_CONHECIDO]
    with patch("precos_recife.localizar_pdfs", return_value=[PDF_CONHECIDO]), patch(
        "precos_recife.ler_pesquisa", side_effect=TimeoutError,
    ):
        reserva = consultar_precos(DATA_TESTE)
        assert not reserva.online and reserva.precos == precos_de_reserva()

    estoque = [Alimento("Tomate", Decimal(1), conservacao="conferida"),
               Alimento("Cenoura", Decimal(1), conservacao="conferida")]
    planos, incompleto, alertas = sugerir(estoque, precos, 501, DATA_TESTE)
    assert planos[0].receita.nome == "Arroz de tomate e cenoura" and planos[0].total == 501
    resposta = resposta_receitas(planos, incompleto, alertas, DATA_TESTE)
    assert "Total estimado" in resposta and "média de 2 lojas do Recife" in resposta
    assert PDF_CONHECIDO in resposta
    for limite in (None, 0, 500):
        assert sugerir(estoque, precos, limite, DATA_TESTE)[0] == []
    print("Recife: origem por município, embalagens, média, orçamento, fonte e consulta indisponível verificados.")


def testar_receitas_gemini():
    ovo = Alimento("Ovo", Decimal(2), DATA_TESTE, "conferida")
    batata = Alimento("Batata", Decimal(1), conservacao="conferida")
    tomate = Alimento("Tomate", Decimal(1), conservacao="conferida")
    pendente = Alimento("Cenoura", Decimal(1))
    vencido = Alimento("Arroz", Decimal(100), DATA_TESTE - timedelta(days=1), "conferida")
    estoque = [ovo, batata, tomate, pendente, vencido]
    precos = {"Queijo": Preco(Decimal(50), 400)}
    pedido = "Faça algo na frigideira."
    contexto = "Só tenho fogão."

    def propor(mensagens):
        dados = json.loads(mensagens[-1][1])
        ids = {item["nome"]: id_ for id_, item in dados["insumos"].items()}
        assert set(ids) == {"Ovo", "Batata", "Tomate", "Queijo"}
        assert dados["pedido"] == pedido and dados["contexto_anterior"] == contexto
        assert dados["orcamento_centavos"] == 500 and dados["excluir"] == ["Cenoura"]
        assert dados["insumos"][ids["Ovo"]]["primeira_validade"] == DATA_TESTE.isoformat()
        assert dados["insumos"][ids["Queijo"]]["preco_por_embalagem_centavos"] == 400

        preparo = {
            "nome": "Omelete de batata e tomate", "minutos": 20,
            "ingredientes": [{"id": ids[nome], "quantidade": qtd}
                             for nome, qtd in (("Ovo", 2), ("Batata", 1), ("Tomate", 1))],
            "passos": [
                {"operacao": "bater", "itens": [ids["Ovo"]]},
                {"operacao": "cozinhar_em_agua", "itens": [ids["Batata"]]},
                {"operacao": "frigideira", "itens": [ids["Ovo"], ids["Batata"], ids["Tomate"]]},
            ],
        }
        if modo == "compra":
            preparo["ingredientes"].append({"id": ids["Queijo"], "quantidade": 75})
            preparo["passos"][-1]["itens"].append(ids["Queijo"])
        invalido = {**preparo, "ingredientes": [{"id": "i999", "quantidade": 1}]}
        return {"receitas": [invalido, preparo]}

    for modo in ("estoque", "compra"):
        with patch("geracao_receitas.criar_gemini") as criar:
            criar.return_value.invoke.side_effect = propor
            geradas = sugerir_com_gemini(
                "chave de teste", estoque, precos, 500, DATA_TESTE, ("Cenoura",), False, pedido, contexto,
            )
        assert len(geradas) == 1 and all(geradas[0].nome != receita.nome for receita in CATALOGO)
        planos, incompleto, alertas = sugerir(estoque, precos, 500, DATA_TESTE, receitas=geradas)
        if modo == "compra":
            assert not planos and incompleto.compras[0].embalagens == 2 and incompleto.total == 800
        else:
            assert planos[0].total == 0 and {uso.lote for uso in planos[0].usos} == {ovo, batata, tomate}
            assert "Sugerida pelo Gemini" in resposta_receitas(planos, incompleto, alertas, DATA_TESTE)

    with patch("geracao_receitas.criar_gemini") as criar:
        assert not sugerir_com_gemini(
            "chave de teste", [pendente, vencido], precos, 500, DATA_TESTE, (), False, pedido, contexto,
        )
        criar.assert_not_called()
    print("Geração Gemini simulada: contexto, receita inédita, conservação, ingredientes e limite verificados.")


def avaliar_filtro(interpretador, pausa):
    with (PASTA_DADOS / "filtro.csv").open(encoding="utf-8", newline="") as arquivo:
        casos = list(csv.DictReader(arquivo))
    linhas = []
    for caso in casos:
        inicio = time.perf_counter()
        try:
            previsto = interpretar(interpretador, caso["mensagem"], caso["contexto"])["escopo"]
        except Exception:
            previsto = "ERRO"
        linhas.append({
            **caso, "previsto": previsto, "acertou": previsto == caso["esperado"],
            "segundos": round(time.perf_counter() - inicio, 2),
        })
        print(f"Filtro {caso['id']:>2}: {previsto} (esperado {caso['esperado']})")
        if pausa:
            time.sleep(pausa)
    return linhas


def salvar_csv(nome, linhas):
    with (PASTA_RESULTADOS / nome).open("w", encoding="utf-8-sig", newline="") as arquivo:
        escritor = csv.DictWriter(arquivo, fieldnames=list(linhas[0]))
        escritor.writeheader()
        escritor.writerows(linhas)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--simular", action="store_true", help="roda as verificações locais sem chamar a API")
    parser.add_argument("--so-filtro", action="store_true", help="pula os cenários de receita")
    parser.add_argument("--modelo", default=MODELO, help="modelo do filtro na avaliação com a API")
    parser.add_argument("--pausa", type=float, default=4.0, help="segundos entre chamadas à API")
    args = parser.parse_args()
    if args.pausa < 0:
        parser.error("--pausa deve ser maior ou igual a zero")

    testar_interpretacao()
    testar_lista_local()
    if not args.so_filtro:
        testar_referencias_recife()
        testar_receitas_gemini()
        casos = json.loads((PASTA_DADOS / "cenarios.json").read_text(encoding="utf-8"))
        linhas = []
        for i, caso in enumerate(casos, 1):
            print(f"{i:>2}. {caso['descricao']}", flush=True)
            resultado = conferir_cenario(caso)
            linhas.append({"id": i, "descricao": caso["descricao"], **resultado})
        print(f"Receitas: {len(linhas)}/{len(casos)} cenários aprovados.")
        PASTA_RESULTADOS.mkdir(exist_ok=True)
        salvar_csv("receitas.csv", linhas)

    if args.simular:
        print("O Gemini não foi chamado nesta execução.")
        return
    chave = os.getenv("GOOGLE_API_KEY", "").strip() or os.getenv("GEMINI_API_KEY", "").strip()
    if not chave:
        raise SystemExit("Defina GOOGLE_API_KEY para medir o filtro com o Gemini ou use --simular.")
    linhas = avaliar_filtro(criar_interpretador(chave, args.modelo), args.pausa)
    PASTA_RESULTADOS.mkdir(exist_ok=True)
    salvar_csv("filtro_api.csv", linhas)
    acertos = sum(linha["acertou"] for linha in linhas)
    erros = sum(linha["previsto"] == "ERRO" for linha in linhas)
    segundos = statistics.mean(linha["segundos"] for linha in linhas)
    print(f"Gemini ({args.modelo}): {acertos}/{len(linhas)} acertos, {erros} respostas indisponíveis ou inválidas, {segundos:.2f}s em média.")


if __name__ == "__main__":
    main()
