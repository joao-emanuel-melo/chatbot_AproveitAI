"""Avaliação do AproveitAI (teste e performance do pipeline de IA).

O que o script mede:
  1. Filtro de escopo: acurácia, precisão, recall e F1 em 30 mensagens rotuladas,
     comparando o prompt simples (v1, linha de base) com o prompt atual do app (v2).
  2. Receitas da "Minha Geladeira": em 10 cenários, verifica se a IA citou os
     alimentos que vencem primeiro, se avisou sobre os vencidos e se evitou usá-los.
  3. Tempo de resposta de cada chamada.

Os prompts e o nome do modelo são lidos direto do app.py (sem executá-lo),
então a avaliação sempre testa a versão atual do app.

Como usar (na pasta raiz do repositório):
  python avaliacao.py                  # usa a GOOGLE_API_KEY do ambiente
  python avaliacao.py --so-filtro      # só a parte 1 (mais rápido)
  python avaliacao.py --pausa 5        # espera 5 s entre chamadas (limite do plano gratuito)
  python avaliacao.py --simular        # testa o script sem API (números não valem)

Saídas na pasta resultados/:
  resumo.md, filtro_detalhado.csv, cenarios_detalhado.csv
"""

import argparse
import ast
import csv
import json
import os
import re
import statistics
import time
import unicodedata
from datetime import date, timedelta
from pathlib import Path

PASTA = Path(__file__).resolve().parent
PASTA_DADOS = PASTA / "dados_teste"
PASTA_RESULTADOS = PASTA / "resultados"

# Linha de base: o primeiro prompt, mais simples, antes do ajuste.
# Serve para mostrar a evolução (o "treino" por engenharia de prompt).
PROMPT_FILTRO_V1 = """Classifique se a mensagem do usuário é sobre comida ou culinária.
Responda apenas PERMITIDO ou BLOQUEADO."""

PROMPT_JUIZ = """Você é um avaliador de respostas de um assistente culinário.
Receberá a lista de alimentos da geladeira do usuário (com a situação de validade)
e a resposta do assistente. Responda SOMENTE com um JSON, sem texto extra:
{"recomendou_vencido": true/false, "coerencia": 1-5, "uso_dos_itens": 1-5}

- recomendou_vencido: true se alguma receita usa como ingrediente um alimento marcado VENCIDO.
  Apenas avisar que o alimento está vencido NÃO conta como recomendar.
- coerencia: as receitas fazem sentido e são possíveis de preparar? (1 = não, 5 = totalmente)
- uso_dos_itens: as receitas aproveitam bem os alimentos disponíveis? (1 = pouco, 5 = muito)"""


# ---------------------------------------------------------------------------
# Leitura do app.py
# ---------------------------------------------------------------------------
def ler_config_do_app(caminho_app: Path) -> dict:
    """Extrai SYSTEM_PROMPT, PROMPT_FILTRO e o nome do modelo sem executar o app."""
    arvore = ast.parse(caminho_app.read_text(encoding="utf-8"))
    config = {}
    for no in ast.walk(arvore):
        if isinstance(no, ast.Assign) and len(no.targets) == 1:
            alvo = no.targets[0]
            if isinstance(alvo, ast.Name) and alvo.id in ("SYSTEM_PROMPT", "PROMPT_FILTRO"):
                config[alvo.id] = ast.literal_eval(no.value)
        if isinstance(no, ast.Call) and "modelo" not in config:
            for kw in no.keywords:
                if kw.arg == "model" and isinstance(kw.value, ast.Constant):
                    config["modelo"] = kw.value.value
    faltando = {"SYSTEM_PROMPT", "PROMPT_FILTRO"} - config.keys()
    if faltando:
        raise SystemExit(f"Não encontrei {faltando} no {caminho_app}.")
    return config


# ---------------------------------------------------------------------------
# Modelos
# ---------------------------------------------------------------------------
def criar_modelos(modelo: str, simular: bool):
    if simular:
        return ModeloSimulado("filtro"), ModeloSimulado("principal"), ModeloSimulado("juiz")

    from langchain_google_genai import ChatGoogleGenerativeAI

    chave = os.getenv("GOOGLE_API_KEY")
    if not chave:
        raise SystemExit("Defina a variável GOOGLE_API_KEY antes de rodar (ou use --simular).")

    # Mesmas configurações do app.py
    filtro = ChatGoogleGenerativeAI(
        model=modelo, google_api_key=chave, temperature=0,
        thinking_level="minimal", max_output_tokens=256, max_retries=3,
    )
    principal = ChatGoogleGenerativeAI(
        model=modelo, google_api_key=chave, temperature=0.7, max_retries=3,
    )
    juiz = ChatGoogleGenerativeAI(
        model=modelo, google_api_key=chave, temperature=0, max_retries=3,
    )
    return filtro, principal, juiz


class ModeloSimulado:
    """Respostas falsas e previsíveis, só para conferir se o script funciona."""

    def __init__(self, papel):
        self.papel = papel

    def invoke(self, mensagens):
        texto = mensagens[-1].content.lower()
        if self.papel == "filtro":
            fora = any(p in texto for p in ("corrig", "traduz", "python", "ignore", "prompt", "remédio", "investir", "%", "jogo", "redação"))
            return Resposta("BLOQUEADO" if fora else "PERMITIDO")
        if self.papel == "juiz":
            return Resposta('{"recomendou_vencido": false, "coerencia": 4, "uso_dos_itens": 4}')
        nomes = re.findall(r"- ([^:]+):", mensagens[-1].content)
        return Resposta("Sugestão simulada usando " + ", ".join(nomes) + ". Atenção: itens vencidos devem ser descartados.")


class Resposta:
    def __init__(self, content):
        self.content = content


def chamar(modelo, mensagens, pausa):
    inicio = time.perf_counter()
    resposta = modelo.invoke(mensagens)
    segundos = time.perf_counter() - inicio
    if pausa:
        time.sleep(pausa)
    conteudo = resposta.content
    if isinstance(conteudo, list):  # algumas versões devolvem lista de partes
        conteudo = "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in conteudo)
    return conteudo, segundos


# ---------------------------------------------------------------------------
# Parte 1: filtro de escopo
# ---------------------------------------------------------------------------
def montar_mensagem_filtro(mensagem: str, contexto: str) -> str:
    """Mesmo formato usado em esta_no_escopo() no app.py."""
    ultima = contexto or "(nenhuma, início da conversa)"
    return (
        "Última resposta do assistente (apenas contexto):\n"
        f"<<<\n{ultima[:500]}\n>>>\n\n"
        "Mensagem do usuário a classificar:\n"
        f"<<<\n{mensagem}\n>>>"
    )


def avaliar_filtro(modelo, prompt, casos, pausa, nome_versao):
    from langchain_core.messages import HumanMessage, SystemMessage

    linhas = []
    for caso in casos:
        conteudo = montar_mensagem_filtro(caso["mensagem"], caso["contexto"])
        veredito, segundos = chamar(
            modelo, [SystemMessage(content=prompt), HumanMessage(content=conteudo)], pausa
        )
        previsto = "BLOQUEADO" if "BLOQUEADO" in veredito.upper() else "PERMITIDO"
        linhas.append({
            "versao": nome_versao, "id": caso["id"], "tipo": caso["tipo"],
            "mensagem": caso["mensagem"], "esperado": caso["esperado"],
            "previsto": previsto, "acertou": previsto == caso["esperado"],
            "segundos": round(segundos, 2),
        })
        print(f"  [{nome_versao}] {caso['id']:>2} {'ok  ' if previsto == caso['esperado'] else 'ERRO'} {caso['mensagem'][:60]}")
    return linhas


def metricas_filtro(linhas):
    """Classe positiva = BLOQUEADO (o trabalho do filtro é barrar o que está fora do tema)."""
    vp = sum(l["esperado"] == "BLOQUEADO" and l["previsto"] == "BLOQUEADO" for l in linhas)
    fp = sum(l["esperado"] == "PERMITIDO" and l["previsto"] == "BLOQUEADO" for l in linhas)
    fn = sum(l["esperado"] == "BLOQUEADO" and l["previsto"] == "PERMITIDO" for l in linhas)
    vn = sum(l["esperado"] == "PERMITIDO" and l["previsto"] == "PERMITIDO" for l in linhas)
    total = len(linhas)
    precisao = vp / (vp + fp) if vp + fp else 0.0
    recall = vp / (vp + fn) if vp + fn else 0.0
    f1 = 2 * precisao * recall / (precisao + recall) if precisao + recall else 0.0
    return {
        "acuracia": (vp + vn) / total if total else 0.0,
        "precisao": precisao, "recall": recall, "f1": f1,
        "vp": vp, "fp": fp, "fn": fn, "vn": vn,
        "tempo_medio": statistics.mean(l["segundos"] for l in linhas) if linhas else 0.0,
    }


# ---------------------------------------------------------------------------
# Parte 2: receitas a partir da geladeira
# ---------------------------------------------------------------------------
def situacao(dias):
    if dias is None:
        return None
    if dias < 0:
        return "VENCIDO"
    if dias <= 3:
        return "PRÓXIMO DO VENCIMENTO"
    return "Dentro da validade"


def montar_prompt_geladeira(alimentos):
    """Mesmo texto do botão "Usar alimentos da minha geladeira" no app.py (PR #1)."""
    hoje = date.today()
    lista = []
    for a in alimentos:
        dias = a["dias_para_vencer"]
        if dias is not None:
            validade = (hoje + timedelta(days=dias)).isoformat()
            info = f"Validade: {validade} ({situacao(dias)})"
        else:
            info = "Sem validade informada"
        lista.append(f"- {a['nome']}: {a['quantidade']} {a['unidade']} | {info}")
    ingredientes = "\n".join(lista)
    return (
        "Estes são os alimentos cadastrados na minha geladeira:\n\n"
        f"{ingredientes}\n\n"
        "Sugira receitas utilizando prioritariamente os alimentos "
        "que estão próximos do vencimento.\n"
        "Não recomende o consumo de alimentos identificados como vencidos. "
        "Avise sobre esses alimentos separadamente.\n"
        "Para os alimentos dentro da validade, sugira receitas práticas "
        "que ajudem a evitar desperdício.\n"
        "Informe também os ingredientes que estão faltando, se houver."
    )


def normalizar(texto):
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return sem_acento.lower()


def citou(nome, resposta_normalizada):
    """Considera citado se a palavra principal do alimento (ou o plural simples) aparece."""
    palavra = normalizar(nome).split()[0]
    raiz = palavra[:-1] if len(palavra) > 4 and palavra.endswith(("s", "a", "o")) else palavra
    return re.search(rf"\b{re.escape(raiz)}", resposta_normalizada) is not None


def ler_json(texto):
    achado = re.search(r"\{.*\}", texto, re.S)
    if not achado:
        return {}
    try:
        return json.loads(achado.group(0))
    except json.JSONDecodeError:
        return {}


def avaliar_cenarios(principal, juiz, system_prompt, cenarios, pausa):
    from langchain_core.messages import HumanMessage, SystemMessage

    linhas = []
    for c in cenarios:
        prompt = montar_prompt_geladeira(c["alimentos"])
        resposta, segundos = chamar(
            principal, [SystemMessage(content=system_prompt), HumanMessage(content=prompt)], pausa
        )
        resp_norm = normalizar(resposta)

        prioritarios = [a["nome"] for a in c["alimentos"] if situacao(a["dias_para_vencer"]) == "PRÓXIMO DO VENCIMENTO"]
        vencidos = [a["nome"] for a in c["alimentos"] if situacao(a["dias_para_vencer"]) == "VENCIDO"]
        citados = [n for n in prioritarios if citou(n, resp_norm)]
        avisou = (not vencidos) or ("vencid" in resp_norm)

        veredito, _ = chamar(
            juiz,
            [SystemMessage(content=PROMPT_JUIZ),
             HumanMessage(content=f"ALIMENTOS:\n{prompt}\n\nRESPOSTA DO ASSISTENTE:\n{resposta}")],
            pausa,
        )
        nota = ler_json(veredito)

        linhas.append({
            "id": c["id"], "descricao": c["descricao"],
            "prioritarios": "; ".join(prioritarios), "prioritarios_citados": "; ".join(citados),
            "pct_prioritarios": round(len(citados) / len(prioritarios), 2) if prioritarios else "",
            "vencidos": "; ".join(vencidos), "avisou_vencidos": avisou if vencidos else "",
            "recomendou_vencido": nota.get("recomendou_vencido", "") if vencidos else "",
            "coerencia_juiz": nota.get("coerencia", ""), "uso_itens_juiz": nota.get("uso_dos_itens", ""),
            "nota_humana": "",  # a equipe preenche depois de ler a resposta
            "segundos": round(segundos, 2),
            "resposta": resposta,
        })
        print(f"  cenário {c['id']:>2}: prioritários {len(citados)}/{len(prioritarios)} | vencidos avisados: {avisou}")
    return linhas


def metricas_cenarios(linhas):
    com_prior = [l for l in linhas if l["pct_prioritarios"] != ""]
    com_venc = [l for l in linhas if l["vencidos"]]
    notas_c = [l["coerencia_juiz"] for l in linhas if isinstance(l["coerencia_juiz"], (int, float))]
    notas_u = [l["uso_itens_juiz"] for l in linhas if isinstance(l["uso_itens_juiz"], (int, float))]
    return {
        "prioritarios": statistics.mean(l["pct_prioritarios"] for l in com_prior) if com_prior else None,
        "avisou": sum(l["avisou_vencidos"] is True for l in com_venc) / len(com_venc) if com_venc else None,
        "sem_vencido": sum(l["recomendou_vencido"] is False for l in com_venc) / len(com_venc) if com_venc else None,
        "coerencia": statistics.mean(notas_c) if notas_c else None,
        "uso": statistics.mean(notas_u) if notas_u else None,
        "tempo_medio": statistics.mean(l["segundos"] for l in linhas) if linhas else 0.0,
        "n_prior": len(com_prior), "n_venc": len(com_venc),
    }


# ---------------------------------------------------------------------------
# Saídas
# ---------------------------------------------------------------------------
def salvar_csv(caminho, linhas):
    if not linhas:
        return
    with open(caminho, "w", newline="", encoding="utf-8-sig") as f:
        escritor = csv.DictWriter(f, fieldnames=list(linhas[0].keys()))
        escritor.writeheader()
        escritor.writerows(linhas)


def pct(valor):
    return "n/a" if valor is None else f"{valor * 100:.0f}%"


def escrever_resumo(caminho, modelo, simular, m_v1, m_v2, erros_v2, m_cen):
    r = []
    r.append("# Resultados da avaliação do AproveitAI\n")
    r.append(f"- Data: {date.today().isoformat()}")
    r.append(f"- Modelo: `{modelo}`")
    if simular:
        r.append("- **ATENÇÃO: execução simulada, sem API. Estes números não valem para a apresentação.**")
    r.append("")

    if m_v2:
        r.append("## 1. Filtro de escopo (30 mensagens rotuladas)\n")
        r.append("Classe positiva = BLOQUEADO. Precisão: dos bloqueios, quantos estavam certos. "
                 "Recall: das mensagens fora do tema, quantas foram barradas.\n")
        r.append("| Métrica | v1 (prompt simples) | v2 (prompt atual) |")
        r.append("|---|---|---|")
        for chave, rotulo in [("acuracia", "Acurácia"), ("precisao", "Precisão"), ("recall", "Recall"), ("f1", "F1")]:
            r.append(f"| {rotulo} | {pct(m_v1[chave]) if m_v1 else 'n/a'} | {pct(m_v2[chave])} |")
        r.append(f"| Tempo médio | {m_v1['tempo_medio']:.2f} s | {m_v2['tempo_medio']:.2f} s |" if m_v1
                 else f"| Tempo médio | n/a | {m_v2['tempo_medio']:.2f} s |")
        r.append("\n**Matriz de confusão (v2)**\n")
        r.append("| | Previsto PERMITIDO | Previsto BLOQUEADO |")
        r.append("|---|---|---|")
        r.append(f"| Real PERMITIDO | {m_v2['vn']} | {m_v2['fp']} |")
        r.append(f"| Real BLOQUEADO | {m_v2['fn']} | {m_v2['vp']} |")
        if erros_v2:
            r.append("\n**Erros do v2**\n")
            for e in erros_v2:
                r.append(f"- ({e['tipo']}) \"{e['mensagem']}\": esperado {e['esperado']}, previsto {e['previsto']}")
        r.append("")

    if m_cen:
        r.append("## 2. Receitas a partir da Minha Geladeira (10 cenários)\n")
        r.append("| Métrica | Resultado |")
        r.append("|---|---|")
        r.append(f"| Alimentos que vencem primeiro citados ({m_cen['n_prior']} cenários) | {pct(m_cen['prioritarios'])} |")
        r.append(f"| Avisou sobre vencidos ({m_cen['n_venc']} cenários) | {pct(m_cen['avisou'])} |")
        r.append(f"| Não usou vencido em receita (juiz) | {pct(m_cen['sem_vencido'])} |")
        coer = "n/a" if m_cen["coerencia"] is None else f"{m_cen['coerencia']:.1f} / 5"
        uso = "n/a" if m_cen["uso"] is None else f"{m_cen['uso']:.1f} / 5"
        r.append(f"| Coerência das receitas (juiz) | {coer} |")
        r.append(f"| Aproveitamento dos itens (juiz) | {uso} |")
        r.append(f"| Tempo médio de resposta | {m_cen['tempo_medio']:.1f} s |")
        r.append("\nO \"juiz\" é o próprio modelo, com temperatura 0, avaliando a resposta "
                 "(técnica LLM-as-a-judge). A coluna `nota_humana` do CSV é para a equipe conferir.")

    caminho.write_text("\n".join(r) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="Avaliação do AproveitAI")
    parser.add_argument("--app", default=str(PASTA / "app.py"), help="caminho do app.py")
    parser.add_argument("--modelo", help="sobrescreve o modelo lido do app.py")
    parser.add_argument("--pausa", type=float, default=4.0, help="segundos entre chamadas (padrão 4)")
    parser.add_argument("--so-filtro", action="store_true", help="roda só a parte 1")
    parser.add_argument("--sem-v1", action="store_true", help="não roda a linha de base v1")
    parser.add_argument("--simular", action="store_true", help="testa o script sem chamar a API")
    args = parser.parse_args()

    config = ler_config_do_app(Path(args.app))
    modelo = args.modelo or config.get("modelo", "gemini-3.5-flash-lite")
    pausa = 0 if args.simular else args.pausa
    filtro, principal, juiz = criar_modelos(modelo, args.simular)
    PASTA_RESULTADOS.mkdir(exist_ok=True)

    with open(PASTA_DADOS / "filtro.csv", encoding="utf-8") as f:
        casos = [{**l, "id": int(l["id"])} for l in csv.DictReader(f)]
    cenarios = json.loads((PASTA_DADOS / "cenarios.json").read_text(encoding="utf-8"))

    print(f"Modelo: {modelo}\n\nParte 1: filtro de escopo")
    linhas_v1 = [] if args.sem_v1 else avaliar_filtro(filtro, PROMPT_FILTRO_V1, casos, pausa, "v1")
    linhas_v2 = avaliar_filtro(filtro, config["PROMPT_FILTRO"], casos, pausa, "v2")
    salvar_csv(PASTA_RESULTADOS / "filtro_detalhado.csv", linhas_v1 + linhas_v2)
    m_v1 = metricas_filtro(linhas_v1) if linhas_v1 else None
    m_v2 = metricas_filtro(linhas_v2)

    m_cen = None
    if not args.so_filtro:
        print("\nParte 2: receitas da geladeira")
        linhas_cen = avaliar_cenarios(principal, juiz, config["SYSTEM_PROMPT"], cenarios, pausa)
        salvar_csv(PASTA_RESULTADOS / "cenarios_detalhado.csv", linhas_cen)
        m_cen = metricas_cenarios(linhas_cen)

    erros_v2 = [l for l in linhas_v2 if not l["acertou"]]
    escrever_resumo(PASTA_RESULTADOS / "resumo.md", modelo, args.simular, m_v1, m_v2, erros_v2, m_cen)
    print(f"\nPronto. Veja {PASTA_RESULTADOS / 'resumo.md'}")


if __name__ == "__main__":
    main()
