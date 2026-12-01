# Relatório de avaliação do AproveitAI

**30 de novembro de 2026 · Geração contextual com Gemini**

## Resultado

O fluxo de estoque e orçamento passou em **24 de 24 cenários locais de receita**. Com respostas simuladas do Gemini, o chat mostrou uma receita fora do catálogo com ovos, batata e tomate, seguida de uma adaptação sem ovos. As duas opções custaram R$ 0,00 em compras.

## Correções verificadas

| Problema anterior | Comportamento após a correção | Resultado observado |
| --- | --- | --- |
| O orçamento era uma instrução ao modelo | O aplicativo calcula em centavos o custo de embalagens inteiras e compara o total com o limite. Preços ausentes impedem a indicação de uma compra. | Uma alternativa de R$ 4,50 apareceu com limite de R$ 4,50 e foi excluída com limite de R$ 4,49 ou R$ 0. |
| O inventário por validade ainda estava fora do aplicativo | **Minha Geladeira** permite cadastrar, editar e remover lotes com quantidade, validade e condição de armazenamento. As sugestões começam por uma opção sem compras, quando disponível, priorizando os lotes aptos que vencem primeiro. | O aplicativo combinou dois lotes aptos para completar uma receita, utilizou primeiro o lote mais urgente e excluiu o vencido. |
| Uma receita podia exigir um ingrediente que estava faltando | O aplicativo valida os ingredientes exigidos antes de mostrar o preparo, tanto nas sugestões do Gemini quanto nas do catálogo. Quando encontra uma receita próxima no catálogo, informa o que falta. | Uma proposta com um ingrediente inexistente foi descartada. Outra foi rejeitada porque exigia duas embalagens que somavam R$ 8,00, acima do limite de R$ 5,00. |
| A condição de uma sobra podia ser presumida | Lotes vencidos, inadequadamente armazenados ou com condição ainda desconhecida ficam fora da receita e geram avisos. | Uma sobra de arroz sem armazenamento confirmado ficou fora da sugestão mesmo com validade futura. |
| Uma resposta inesperada do filtro podia seguir para a geração | Vereditos e formatos inválidos interrompem o pedido. Mensagens barradas ou com falha não substituem o contexto culinário. | A interface rejeitou um veredito inesperado e manteve o contexto para a adaptação seguinte. |
| A chave do servidor aparecia como valor padrão de um widget | Com `GOOGLE_API_KEY` configurada, o widget de chave fica oculto e o segredo é usado no backend. Falhas da API recebem uma mensagem genérica. | O teste com uma chave fictícia verificou que ela estava ausente dos campos e da mensagem de erro. |

## Verificação

- **Regras de receita** · 24 cenários aprovados. O avaliador conferiu quantidades por lote, ingredientes essenciais, compras, somas, limites, exclusões e a primeira opção retornada.
- **Interpretação local** · 6 respostas simuladas do filtro, validação do rascunho e 19 casos de formatação ou interpretação de valores monetários.
- **Geração contextual** · O teste do Streamlit passou pela confirmação dos lotes, pelo formato de resposta do SDK Gemini, pela adaptação da receita e pelo retorno ao catálogo após uma proposta inválida.
- **Integração Streamlit** · Cadastro, edição, exclusão, orçamentos de R$ 4,50, R$ 4,49 e R$ 0, rascunho a confirmar, seleção sem ovos, manutenção de contexto, isolamento entre sessões e proteção da chave.
- **Resultados anteriores** · Os [CSV do filtro](filtro_detalhado.csv) e [das receitas](cenarios_detalhado.csv) registram a execução anterior de 29 de novembro. Os 30/30 acertos e as notas do juiz se referem àquele código.

## Limites da versão

O Gemini interpreta texto livre e propõe receitas com os alimentos confirmados. O app mantém um catálogo de **21 receitas** para uso sem chave ou quando a geração não produz uma opção válida. O inventário dura enquanto a sessão estiver ativa. Para calcular compras, o app usa preços manuais ou referências do Procon-PE quando elegíveis. A interpretação e a geração com uma chave real precisam ser validadas no ambiente da apresentação.

Para reproduzir as verificações locais, execute `python avaliacao.py --simular`. Para medir o filtro com a API, execute `python avaliacao.py --so-filtro` com `GOOGLE_API_KEY` configurada.
