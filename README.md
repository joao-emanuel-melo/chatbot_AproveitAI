# AproveitAI

Assistente culinário que ajuda a aproveitar os alimentos que você já tem em casa e a planejar refeições dentro do orçamento.

## Problema

Sobras e ingredientes próximos do vencimento podem acabar no lixo quando falta uma ideia do que preparar. Se a receita exige compras, ainda é preciso descobrir o que falta e quanto isso vai custar.

## Solução

O Gemini interpreta pedidos e cria receitas com os ingredientes confirmados, o orçamento e o contexto do chat. O Python confere as quantidades, a conservação e o custo das embalagens antes de exibir o preparo. O app prioriza opções sem compras e alimentos em boas condições que vencem primeiro. O catálogo interno cobre o uso sem Gemini e serve de reserva quando a geração falha.

## Funcionalidades

- **Minha Geladeira** — cadastro, edição e remoção de lotes com quantidade, validade e condição de armazenamento.
- **Chat culinário** — informe ingredientes e orçamento em texto livre, confirme a conservação dos itens reconhecidos e peça receitas ou adaptações ao Gemini.
- **Reaproveitamento** — receba dicas para aproveitar sobras, talos e cascas. Lotes vencidos ou com conservação a confirmar ficam fora das sugestões.
- **Compras dentro do orçamento** — cadastre preços por embalagem. O aplicativo calcula quantas embalagens são necessárias. Com R$ 0, considera apenas receitas com os ingredientes disponíveis.
- **Preços de referência em Recife (PE)** — consulta online ao Procon-PE para arroz, ovos e macarrão espaguete. Mostra o preço médio por embalagem, o período da coleta e o número de lojas pesquisadas.

## Stack

- **Python** — seleção de receitas, validação do estoque e cálculo do orçamento em centavos.
- **Streamlit** — interface web, chat e formulários.
- **LangChain e Google Gemini 3.5 Flash-Lite** — interpretação de pedidos e geração de receitas.
- **`urllib`, `HTMLParser` e `pdfplumber`** — consulta aos levantamentos públicos do Procon-PE e extração das tabelas de preços.

## Como rodar

```bash
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Abra `http://localhost:8501`. O cadastro, as sugestões do catálogo, a consulta de preços e listas simples no chat funcionam sem chave. Para gerar receitas e adaptações com Gemini, configure `GOOGLE_API_KEY` ou informe sua chave na barra lateral.

[Guia de uso](documentacao_do_projeto.md) · [Guia de testes](guia_de_testes.md) · [Relatório de avaliação](resultados/resumo.md)
