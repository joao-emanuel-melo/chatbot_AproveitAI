"""Médias por embalagem de estabelecimentos do Recife na pesquisa do Procon-PE."""

import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from html.parser import HTMLParser
from io import BytesIO
from urllib.parse import unquote, urljoin, urlsplit
from urllib.request import Request, urlopen

from receitas import Preco, ReferenciaPreco, centavos

RECIFE = "Recife (PE)"
ORIGEM = "https://www.procon.pe.gov.br"
INDICE = f"{ORIGEM}/pesquisa-de-preco/36-pesquisa-de-preco/cesta-basica-geral"
INDICE_CONHECIDO = f"{INDICE}/752-cesta-basica-2026"
PDF_CONHECIDO = f"{ORIGEM}/images/2026/CB/1__CESTA_BSICA_SETEMBRO_DE_2026_1.pdf"
MES = {
    nome: numero for numero, nome in enumerate(
        ("janeiro", "fevereiro", "marco", "abril", "maio", "junho", "julho",
         "agosto", "setembro", "outubro", "novembro", "dezembro"), 1,
    )
}
PRODUTOS = {"arroz": "Arroz", "ovos": "Ovo", "macarrao espaguete": "Macarrão"}
ITENS_CONSULTADOS = frozenset(PRODUTOS.values())


@dataclass(frozen=True)
class Pesquisa:
    precos: dict[str, Preco]
    online: bool


def normalizar(texto: str | None) -> str:
    sem_acentos = unicodedata.normalize("NFD", (texto or "").casefold())
    return " ".join("".join(c for c in sem_acentos if not unicodedata.combining(c)).split())


class Links(HTMLParser):
    def __init__(self, url: str, html: str):
        super().__init__()
        self.url = url
        self.enderecos = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        href = dict(attrs).get("href")
        if tag == "a" and href:
            endereco = urljoin(self.url, href)
            partes = urlsplit(endereco)
            if partes.scheme == "https" and partes.netloc == urlsplit(ORIGEM).netloc:
                self.enderecos.append(endereco)


def baixar(url: str, limite: int) -> bytes:
    requisicao = Request(url, headers={"User-Agent": "AproveitAI/1.0"})
    with urlopen(requisicao, timeout=6) as resposta:
        dados = resposta.read(limite + 1)
    if len(dados) > limite:
        raise ValueError("Arquivo do Procon-PE excede o tamanho esperado")
    return dados


def links_do_indice(url: str) -> list[str]:
    try:
        html = baixar(url, 800_000).decode("utf-8", errors="replace")
    except (OSError, ValueError):
        return []
    return Links(url, html).enderecos


def ordenar_pesquisas(links: list[str], hoje: date) -> list[str]:
    pesquisas = {}
    for link in links:
        caminho = unquote(urlsplit(link).path)
        ano = re.match(r"/images/(20\d{2})/", caminho)
        nome = normalizar(caminho.rsplit("/", 1)[-1])
        palavras = re.findall(r"[a-z]+|\d+", nome)
        if not ano or not nome.endswith(".pdf") or "cesta" not in palavras or "comparativo" in palavras:
            continue
        ano = int(ano[1])
        meses = [MES[palavra] for palavra in palavras if palavra in MES]
        if str(ano) in palavras and len(meses) == 1 and (ano, meses[0]) <= (hoje.year, hoje.month):
            pesquisas[link] = (ano, meses[0])
    return sorted(pesquisas, key=pesquisas.get, reverse=True)


def localizar_pdfs(hoje: date) -> list[str]:
    links = links_do_indice(INDICE)
    anuais = {}
    for link in links:
        ano = re.search(r"/\d+-cesta-basica-(20\d{2})/?$", urlsplit(link).path)
        if ano and int(ano[1]) <= hoje.year:
            anuais[int(ano[1])] = link
    if anuais:
        links += links_do_indice(anuais[max(anuais)])
    elif not ordenar_pesquisas(links, hoje):
        links += links_do_indice(INDICE_CONHECIDO)
    links.append(PDF_CONHECIDO)
    # Tenta a edição mais recente, com a edição já validada como alternativa.
    return list(dict.fromkeys([*ordenar_pesquisas(links, hoje)[:1], PDF_CONHECIDO]))


def periodo_da_coleta(tabela: list[list[str | None]]) -> tuple[date, date] | None:
    for linha in tabela[:5]:
        titulo = normalizar(linha[0])
        periodo = re.search(r"\bperiodo de (\d{1,2}) a (\d{1,2}) de (\w+)\s*/\s*(20\d{2})\b", titulo)
        if periodo and periodo[3] in MES:
            mes, ano = MES[periodo[3]], int(periodo[4])
            inicio, fim = date(ano, mes, int(periodo[1])), date(ano, mes, int(periodo[2]))
            return (inicio, fim) if inicio <= fim else None
    return None


def tamanho_da_embalagem(produto: str, medida: str) -> Decimal | None:
    if produto == "Ovo":
        unidades = re.fullmatch(r"(?:bandeja|bnd\.?|pct\.?)\s*c?\s*/?\s*(\d{1,3})(?:\s*unid\.?)?", medida)
        return Decimal(unidades[1]) if unidades else None
    peso = re.fullmatch(r"(?:pct\.?\s*|pacote\s*)?(\d{1,5})?\s*(kg|gr?)", medida)
    if peso and peso[2] == "kg":
        return Decimal(peso[1] or 1) * 1000
    return Decimal(peso[1]) if peso and peso[1] else None


def extrair_tabela(tabela: list[list[str | None]], fonte: str) -> dict[str, Preco]:
    nomes = [[normalizar(celula) for celula in linha] for linha in tabela]
    periodo = periodo_da_coleta(tabela)
    cabecalho = next((i for i, linha in enumerate(nomes) if linha[:2] == ["produtos", "medida"]), None)
    if not periodo or cabecalho is None or cabecalho < 1 or cabecalho + 1 >= len(nomes):
        return {}
    numeracao, cidades = nomes[cabecalho - 1], nomes[cabecalho + 1]
    colunas = [
        i for i, cidade in enumerate(cidades)
        if i >= 2 and i < len(numeracao) and numeracao[i].isdigit()
        and cidade in ("recife", "recife-pe", "recife - pe")
    ]
    if not colunas:
        return {}

    precos = {}
    for linha in nomes[cabecalho + 2:]:
        if len(linha) <= max(colunas) or (produto := PRODUTOS.get(linha[0])) is None:
            continue
        tamanho = tamanho_da_embalagem(produto, linha[1])
        valores = [
            centavos(linha[i].replace(".", ","))
            for i in colunas if re.fullmatch(r"\d{1,6}(?:[.,]\d{1,2})?", linha[i])
        ]
        valores = [valor for valor in valores if valor > 0]
        if tamanho and valores:
            media = int((Decimal(sum(valores)) / len(valores)).to_integral_value(rounding=ROUND_HALF_UP))
            precos[produto] = Preco(tamanho, media, ReferenciaPreco(fonte, *periodo, len(valores)))
    return precos


def ler_pesquisa(url: str) -> dict[str, Preco]:
    import pdfplumber
    from pdfminer.pdfdocument import PDFSyntaxError

    dados = baixar(url, 3_000_000)
    if not dados.startswith(b"%PDF-"):
        return {}
    try:
        with pdfplumber.open(BytesIO(dados)) as documento:
            for tabela in documento.pages[0].extract_tables():
                if precos := extrair_tabela(tabela, url):
                    return precos
    except (PDFSyntaxError, IndexError, ValueError):
        return {}
    return {}


def precos_de_reserva() -> dict[str, Preco]:
    # Médias da edição oficial de setembro, calculadas com as colunas do Recife.
    inicio, fim = date(2026, 9, 21), date(2026, 9, 28)
    return {
        nome: Preco(Decimal(quantidade), media, ReferenciaPreco(PDF_CONHECIDO, inicio, fim, lojas))
        for nome, quantidade, media, lojas in (
            ("Arroz", 1000, 502, 14),
            ("Ovo", 30, 1932, 13),
            ("Macarrão", 400, 266, 14),
        )
    }


def consultar_precos(hoje: date) -> Pesquisa:
    for url in localizar_pdfs(hoje):
        try:
            precos = ler_pesquisa(url)
        except (OSError, ValueError):
            continue
        if precos and all(preco.referencia.fim <= hoje for preco in precos.values()):
            return Pesquisa(precos, online=True)
    reserva = precos_de_reserva() if hoje >= date(2026, 9, 28) else {}
    return Pesquisa(reserva, online=False)
