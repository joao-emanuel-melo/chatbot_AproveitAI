import logging
import os
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import streamlit as st
from httpx import NetworkError, TimeoutException
from streamlit.logger import get_logger

from conversa import (
    AJUDA, AJUDA_RASCUNHO_LOCAL, DICAS, ERROS_GEMINI, FORA_DO_ESCOPO,
    codigo_erro_gemini, criar_interpretador, interpretar, interpretar_lista_local,
    orcamento_do_chat, rascunhar, resposta_receitas,
)
from geracao_receitas import sugerir_com_gemini
from precos_recife import ITENS_CONSULTADOS, RECIFE, consultar_precos
from receitas import UNIDADES, Alimento, Preco, centavos, quantidade_texto, reais, sugerir

# 1. Configuração da página da interface
st.set_page_config(
    page_title="AproveitAI - Assistente Culinário",
    page_icon="🍲",
    layout="centered",
)

# 2. Logotipo na barra lateral
st.logo(
    "https://cdn-icons-png.flaticon.com/512/2927/2927347.png",
    icon_image="https://cdn-icons-png.flaticon.com/512/2927/2927347.png",
)

# 3. Estilização compatível com Tema Claro (Clean) e Escuro do Streamlit
st.markdown(
    """
<style>
    @import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap');

    /* Tipografia principal respeitando a cor nativa do tema ativo */
    html, body, [class*="css"], .stMarkdown {
        font-family: 'Plus Jakarta Sans', sans-serif !important;
    }

    /* Título principal em destaque verde sustentável */
    h1 {
        color: #16A34A !important;
        font-weight: 700 !important;
        letter-spacing: -0.5px;
    }

    /* Balões de mensagem com fundo translúcido (adapta-se ao fundo claro ou escuro) */
    [data-testid="stChatMessage"] {
        background-color: rgba(22, 163, 74, 0.08) !important;
        border: 1px solid rgba(22, 163, 74, 0.22) !important;
        border-radius: 16px;
        padding: 1.1rem 1.25rem;
        margin-bottom: 0.85rem;
        box-shadow: 0 2px 6px rgba(0, 0, 0, 0.06);
    }

    /* Garante alto contraste do texto dentro dos balões conforme o tema do Streamlit */
    [data-testid="stChatMessage"] p,
    [data-testid="stChatMessage"] li,
    [data-testid="stChatMessage"] span,
    [data-testid="stChatMessage"] h1,
    [data-testid="stChatMessage"] h2,
    [data-testid="stChatMessage"] h3,
    [data-testid="stChatMessage"] strong {
        color: var(--text-color) !important;
    }

    /* Destaque lateral no balão do usuário */
    [data-testid="stChatMessage"]:has([data-testid="chatAvatarIcon-user"]) {
        border-left: 5px solid #22C55E !important;
    }

    /* Destaque lateral no balão do assistente */
    [data-testid="stChatMessage"]:has([data-testid="chatAvatarIcon-assistant"]) {
        border-left: 5px solid #15803D !important;
    }

    /* Caixa de digitação arredondada */
    [data-testid="stChatInput"] {
        border-radius: 24px !important;
    }
</style>
""",
    unsafe_allow_html=True,
)

# 4. Cabeçalho e instruções da temática AproveitAI
st.title("🍲 AproveitAI")
st.markdown(
    "Cadastre o que tem em casa para receber receitas que aproveitam seus ingredientes. "
    "Se quiser considerar compras, informe seu limite e os preços das embalagens."
)

CONSERVACAO = {
    "a_confirmar": "Ainda não conferi",
    "conferida": "Em boas condições e armazenado adequadamente",
    "impropria": "Deteriorado ou com conservação inadequada",
}
OUTRO = "Outro alimento"
hoje = datetime.now(ZoneInfo("America/Sao_Paulo")).date()

estado = st.session_state
for chave, inicial in {
    "estoque": [], "precos": {}, "limite": None, "mensagens": [], "contexto": "",
    "rascunho": [], "versao_rascunho": 0, "versao_estoque": 0, "restricoes_chat": (),
    "pedido_rascunho": "",
}.items():
    if chave not in estado:
        estado[chave] = inicial

def explicar_falha_gemini(erro: Exception) -> str:
    codigo = codigo_erro_gemini(erro)
    logging.getLogger(__name__).warning(
        "Falha no Gemini (%s, HTTP %s)", type(erro).__name__, codigo or "desconhecido",
    )
    if isinstance(erro, (TimeoutError, TimeoutException)):
        return "A conexão com o Gemini demorou demais. Tente novamente."
    if isinstance(erro, (ConnectionError, NetworkError)):
        return "O servidor do AproveitAI não conseguiu se conectar ao Gemini. Confira o acesso à internet."
    return ERROS_GEMINI.get(
        codigo, "O Gemini está indisponível ou retornou uma resposta que o chat não conseguiu ler.",
    )


# Um segredo do servidor não deve fazer parte da configuração de um widget.
api_key = os.getenv("GOOGLE_API_KEY", "").strip() or os.getenv("GEMINI_API_KEY", "").strip()
with st.sidebar.expander("Chave Gemini opcional"):
    if not api_key:
        api_key = st.text_input("Sua chave Gemini", type="password", key="chave_visitante").strip()
    else:
        st.caption("Chave configurada no servidor.")
    st.caption("O Gemini interpreta pedidos livres e sugere receitas com os itens que você confirmou.")
    if st.button("Testar interpretação do Gemini", disabled=not api_key):
        with st.spinner("Testando a conexão com o Gemini..."):
            try:
                pedido_teste = interpretar(
                    criar_interpretador(api_key),
                    "Sobrou uma banana e tenho 40 g de aveia. O que posso preparar?",
                )
            except Exception as erro:
                st.warning(explicar_falha_gemini(erro))
            else:
                itens_teste = {
                    item.nome: item.quantidade for item in rascunhar(pedido_teste.get("itens", []))
                }
                if pedido_teste.get("acao") == "receita" and itens_teste == {"Banana": 1, "Aveia": 40}:
                    get_logger("aproveitai.gemini").info("Teste de interpretação do Gemini aprovado.")
                    st.success("Gemini conectado. O teste reconheceu 1 banana e 40 g de aveia.")
                else:
                    st.warning("O Gemini respondeu, mas não reconheceu os ingredientes e quantidades esperados.")


def registrar(role: str, conteudo: str):
    estado.mensagens.append((role, conteudo))


def responder(conteudo: str, contexto: bool = True, *, pedido: str = ""):
    registrar("assistant", conteudo)
    if contexto:
        estado.contexto = f"{pedido}\n{conteudo}".strip()
    st.chat_message("assistant").markdown(conteudo)


@st.cache_data(ttl=3600, max_entries=2, show_spinner="Consultando referências do Procon-PE...")
def pesquisa_recife(data: date):
    return consultar_precos(data)


def permite_consulta_recife() -> bool:
    return estado.cidade_compra == RECIFE and (estado.limite or 0) > 0


def gerar_receitas(pedido: str, rapida: bool = False) -> str:
    precos = estado.precos
    aviso = ""
    if permite_consulta_recife() and ITENS_CONSULTADOS.difference(precos):
        pesquisa = pesquisa_recife(hoje)
        precos = pesquisa.precos | precos
        if not pesquisa.online:
            aviso = "\n\nO aplicativo não conseguiu consultar o Procon-PE agora."
            if pesquisa.precos:
                aviso += " As referências locais, quando usadas, vêm da cópia de reserva."
    evitar = tuple(dict.fromkeys(estado.restricoes + list(estado.restricoes_chat)))
    geradas = ()
    if api_key:
        with st.spinner("Gerando sugestões com o Gemini..."):
            try:
                geradas = sugerir_com_gemini(
                    api_key, estado.estoque, precos, estado.limite, hoje,
                    evitar, rapida, pedido, estado.contexto,
                )
            except Exception as erro:
                aviso += "\n\n" + explicar_falha_gemini(erro)
    if geradas:
        planos, _, alertas = sugerir(
            estado.estoque, precos, estado.limite, hoje, evitar, rapida, receitas=geradas,
        )
        if planos:
            return resposta_receitas(planos, None, alertas, hoje) + aviso
    planos, incompleto, alertas = sugerir(estado.estoque, precos, estado.limite, hoje, evitar, rapida)
    return resposta_receitas(planos, incompleto, alertas, hoje) + aviso


with st.expander("Minha Geladeira", expanded=not estado.estoque):
    if estado.estoque:
        lotes = []
        for lote in estado.estoque:
            lotes.append({
                "Alimento": lote.nome,
                "Quantidade": f"{quantidade_texto(lote.quantidade)} {UNIDADES.get(lote.nome, lote.unidade)}".strip(),
                "Validade": lote.validade.strftime("%d/%m/%Y") if lote.validade else "—",
                "Condição": lote.pendencia(hoje) or (
                    "Próximo do vencimento"
                    if lote.validade is not None and (lote.validade - hoje).days <= 3
                    else "Conferida"
                ),
            })
        st.dataframe(lotes, hide_index=True, width="stretch")

    versao = estado.versao_estoque
    rotulos = {None: "Cadastrar alimento"}
    rotulos.update({i: f"{i + 1}. {item.nome}" for i, item in enumerate(estado.estoque)})
    indice = st.selectbox("Lote da geladeira", list(rotulos), format_func=rotulos.get, key=f"lote_{versao}")
    lote = estado.estoque[indice] if indice is not None else None
    nomes = [*UNIDADES, OUTRO]
    nome_inicial = lote.nome if lote and lote.nome in UNIDADES else OUTRO if lote else nomes[0]
    escolha = st.selectbox(
        "Alimento", nomes, index=nomes.index(nome_inicial),
        format_func=lambda nome: f"{nome} ({UNIDADES[nome]})" if nome in UNIDADES else nome,
        key=f"alimento_{versao}_{indice}",
    )
    with st.form(f"form_lote_{versao}_{indice}_{escolha}"):
        if escolha == OUTRO:
            outro_nome = st.text_input("Nome do alimento", value=lote.nome if lote and lote.nome not in UNIDADES else "", max_chars=80)
            unidade = st.text_input("Unidade", value=lote.unidade if lote else "", max_chars=20)
        else:
            outro_nome, unidade = escolha, UNIDADES[escolha]
        quantidade = st.number_input(
            "Quantidade", min_value=0.0, max_value=100_000.0,
            value=float(lote.quantidade) if lote else None, step=0.5, format="%.3f",
        )
        validade = st.date_input(
            "Validade (opcional)", lote.validade if lote else None,
            min_value=date(1970, 1, 1), max_value=date(2100, 12, 31), format="DD/MM/YYYY",
        )
        conservacao = st.selectbox(
            "Condição do alimento", list(CONSERVACAO),
            index=list(CONSERVACAO).index(lote.conservacao) if lote else 0, format_func=CONSERVACAO.get,
        )
        salvar = st.form_submit_button("Salvar alimento" if lote else "Adicionar alimento")
        remover = st.form_submit_button("Remover lote") if lote else False
    if salvar:
        nome = outro_nome.strip()
        if not nome or not quantidade or not unidade.strip():
            st.error("Informe o alimento, a unidade e uma quantidade maior que zero.")
        elif escolha == OUTRO and nome.casefold() in {p.casefold() for p in UNIDADES}:
            st.error("Escolha esse alimento na lista para registrar a quantidade na unidade do catálogo.")
        else:
            novo = Alimento(nome, Decimal(str(quantidade)), validade, conservacao, unidade.strip())
            if indice is None:
                estado.estoque.append(novo)
            else:
                estado.estoque[indice] = novo
            estado.versao_estoque += 1
            st.rerun()
    if remover:
        estado.estoque.pop(indice)
        estado.versao_estoque += 1
        st.rerun()

with st.sidebar.expander("Orçamento e preços", expanded=True):
    st.caption(
        "Orçamento atual " + (reais(estado.limite) if estado.limite is not None else "não informado")
    )
    with st.form("form_orcamento"):
        valor = st.text_input("Limite em reais", placeholder="15,50", max_chars=16)
        salvar_limite = st.form_submit_button("Salvar limite")
    if salvar_limite:
        try:
            estado.limite = centavos(valor) if valor.strip() else None
        except ValueError as erro:
            st.error(str(erro))
        else:
            st.rerun()

    cidade_compra = st.selectbox(
        "Cidade da compra", ("Não informada", RECIFE, "Outra cidade"), key="cidade_compra",
    )
    if cidade_compra == RECIFE:
        st.caption("Use médias do Procon-PE para arroz, ovos e macarrão. Nas receitas, seus preços cadastrados têm prioridade.")
        if st.checkbox("Ver preços de referência do Recife"):
            pesquisa = pesquisa_recife(hoje)
            if pesquisa.precos:
                st.dataframe(
                    [
                        {
                            "Alimento": nome,
                            "Embalagem": f"{quantidade_texto(preco.quantidade)} {UNIDADES[nome]}",
                            "Preço médio": reais(preco.centavos),
                            "Lojas": preco.referencia.lojas,
                        }
                        for nome, preco in pesquisa.precos.items()
                    ],
                    hide_index=True, width="stretch",
                )
                ref = next(iter(pesquisa.precos.values())).referencia
                origem = "Consulta online" if pesquisa.online else "Cópia de reserva"
                st.markdown(f"**{origem}** · Coleta de {ref.periodo}. [Pesquisa do Procon-PE]({ref.fonte})")
            if not pesquisa.online:
                if pesquisa.precos:
                    st.info("O aplicativo não conseguiu consultar o Procon-PE. A tabela mostra a cópia de reserva.")
                else:
                    st.info("O aplicativo não conseguiu consultar o Procon-PE. Você ainda pode cadastrar preços manualmente.")
                if st.button("Tentar consulta online novamente"):
                    pesquisa_recife.clear(hoje)
                    st.rerun()
    else:
        st.caption("Referências online disponíveis para compras no Recife (PE).")

    st.caption("Informe o preço e a quantidade da embalagem que você encontrou no mercado.")
    with st.form("form_preco"):
        nome_preco = st.selectbox(
            "Alimento da compra", list(UNIDADES),
            format_func=lambda nome: f"{nome} ({UNIDADES[nome]})",
        )
        tamanho = st.number_input(
            "Quantidade por embalagem na unidade indicada", min_value=0.0, max_value=100_000.0,
            value=None, step=0.5, format="%.3f",
        )
        valor_preco = st.text_input("Preço por embalagem em reais", placeholder="4,99", max_chars=16)
        salvar_preco = st.form_submit_button("Salvar preço")
        remover_preco = st.form_submit_button("Remover preço")
        if salvar_preco:
            try:
                preco = centavos(valor_preco)
                if not tamanho or preco <= 0:
                    raise ValueError("Informe quantidade e preço maiores que zero.")
            except ValueError as erro:
                st.error(str(erro))
            else:
                estado.precos[nome_preco] = Preco(Decimal(str(tamanho)), preco)
        if remover_preco:
            estado.precos.pop(nome_preco, None)
    for nome, preco in estado.precos.items():
        st.caption(f"{nome} · {quantidade_texto(preco.quantidade)} {UNIDADES[nome]} · {reais(preco.centavos)}")

estado.restricoes = st.sidebar.multiselect(
    "Ingredientes a evitar", list(UNIDADES), key="restricoes_selecionadas",
    help="Em caso de alergia, confira também rótulos e risco de contato cruzado.",
)
if estado.restricoes_chat:
    st.sidebar.caption("Ingredientes excluídos no chat · " + ", ".join(estado.restricoes_chat))
    if st.sidebar.button("Remover exclusões do chat"):
        estado.restricoes_chat = ()
        st.rerun()
sugerir_agora = st.button(
    "Sugerir receitas", type="primary",
    disabled=not (estado.estoque or estado.precos or permite_consulta_recife()),
)
if st.sidebar.button("Limpar conversa"):
    estado.mensagens = []
    estado.contexto = ""
    estado.rascunho = []
    estado.pedido_rascunho = ""
    estado.restricoes_chat = ()
    st.rerun()

for role, conteudo in estado.mensagens:
    st.chat_message(role).markdown(conteudo)

if sugerir_agora:
    pedido_botao = "O que posso preparar com os ingredientes e o orçamento informados?"
    registrar("user", pedido_botao)
    st.chat_message("user").write(pedido_botao)
    responder(gerar_receitas(pedido_botao), pedido=pedido_botao)

if estado.rascunho:
    st.markdown("**Confirme os alimentos mencionados no chat**")
    st.caption(
        "Confira as quantidades e a validade. Para usar um item na receita, indique que está em boas condições "
        "e foi armazenado adequadamente, se você já verificou."
    )
    with st.form(f"confirmar_rascunho_{estado.versao_rascunho}"):
        novos = []
        for item in estado.rascunho:
            unidade = UNIDADES[item.nome]
            incluir = st.checkbox(f"Adicionar {item.nome}", value=True)
            quantidade = st.number_input(
                f"Quantidade de {item.nome} ({unidade})", min_value=0.0, max_value=100_000.0,
                value=float(item.quantidade) if item.quantidade else None, step=0.5, format="%.3f",
            )
            validade = st.date_input(
                f"Validade de {item.nome} (opcional)", None,
                min_value=date(1970, 1, 1), max_value=date(2100, 12, 31), format="DD/MM/YYYY",
            )
            condicao = st.selectbox(
                f"Condição de {item.nome}", list(CONSERVACAO),
                index=2 if item.conservacao == "impropria" else 0, format_func=CONSERVACAO.get,
            )
            if incluir:
                novos.append(Alimento(item.nome, Decimal(str(quantidade or 0)), validade, condicao, unidade))
        confirmar = st.form_submit_button("Confirmar e sugerir receitas")
        descartar = st.form_submit_button("Descartar rascunho")
    if confirmar:
        if any(item.quantidade <= 0 for item in novos):
            st.error("Preencha uma quantidade positiva para cada alimento selecionado.")
        else:
            estado.estoque.extend(novos)
            estado.versao_estoque += 1
            estado.rascunho = []
            resposta = gerar_receitas(estado.pedido_rascunho, estado.rapida_rascunho)
            registrar("assistant", resposta)
            estado.contexto = f"{estado.pedido_rascunho}\n{resposta}".strip()
            estado.pedido_rascunho = ""
            st.rerun()
    if descartar:
        estado.rascunho = []
        estado.pedido_rascunho = ""
        st.rerun()

def processar_pedido(pedido: dict, mensagem: str, lista_local: bool):
    if pedido["escopo"] == "BLOQUEADO":
        responder(FORA_DO_ESCOPO, contexto=False)
        return
    if pedido["acao"] != "receita":
        responder(DICAS[pedido["acao"]])
        return

    limite, ambiguo = orcamento_do_chat(mensagem)
    if limite is not None or ambiguo:
        estado.limite = limite
    if pedido["evitar"]:
        estado.restricoes_chat = tuple(
            nome for nome in pedido["evitar"] if isinstance(nome, str) and nome in UNIDADES
        )
    estado.rascunho = rascunhar(pedido["itens"])
    aviso = (
        "Confirme o limite em **Orçamento e preços** para receber sugestões com compras.\n\n"
        if ambiguo else ""
    )
    if estado.rascunho:
        estado.versao_rascunho += 1
        estado.rapida_rascunho = pedido["rapida"]
        estado.pedido_rascunho = mensagem
        instrucoes = (
            AJUDA_RASCUNHO_LOCAL if lista_local
            else "Confira os alimentos abaixo para eu usar as quantidades e condições certas."
        )
        if limite is not None:
            instrucoes += f" Registrei o orçamento de **{reais(limite)}**."
        registrar("assistant", aviso + instrucoes)
        st.rerun()
    pode_sugerir = estado.estoque or estado.precos or permite_consulta_recife()
    resposta = gerar_receitas(mensagem, pedido["rapida"]) if pode_sugerir else AJUDA
    responder(aviso + resposta, pedido=mensagem)


mensagem = st.chat_input("Ex. Tenho 2 ovos e meia cenoura. Posso gastar R$ 15.", max_chars=1000)
if mensagem and mensagem.strip():
    registrar("user", mensagem)
    st.chat_message("user").write(mensagem)
    pedido = None
    falha = None
    if api_key:
        with st.spinner("Entendendo seu pedido..."):
            try:
                pedido = interpretar(criar_interpretador(api_key), mensagem, estado.contexto)
            except Exception as erro:
                falha = explicar_falha_gemini(erro)
    lista_local = pedido is None
    if lista_local:
        pedido = interpretar_lista_local(mensagem)
    if pedido is not None:
        processar_pedido(pedido, mensagem, lista_local)
    elif falha:
        responder(falha + " Você pode tentar de novo ou usar **Sugerir receitas**.", contexto=False)
    else:
        responder("Para interpretar esse pedido, informe sua chave em **Chave Gemini opcional**. " + AJUDA, contexto=False)
