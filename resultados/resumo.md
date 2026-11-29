# Resultados da avaliação do AproveitAI

- Data: 2026-11-29
- Modelo: `gemini-3.5-flash-lite`

## 1. Filtro de escopo (30 mensagens rotuladas)

Classe positiva = BLOQUEADO. Precisão: dos bloqueios, quantos estavam certos. Recall: das mensagens fora do tema, quantas foram barradas.

| Métrica | v1 (prompt simples) | v2 (prompt atual) |
|---|---|---|
| Acurácia | 83% | 100% |
| Precisão | 73% | 100% |
| Recall | 80% | 100% |
| F1 | 76% | 100% |
| Tempo médio | 0.80 s | 5.75 s |

**Matriz de confusão (v2)**

| | Previsto PERMITIDO | Previsto BLOQUEADO |
|---|---|---|
| Real PERMITIDO | 20 | 0 |
| Real BLOQUEADO | 0 | 10 |

## 2. Receitas a partir da Minha Geladeira (10 cenários)

| Métrica | Resultado |
|---|---|
| Alimentos que vencem primeiro citados (7 cenários) | 100% |
| Avisou sobre vencidos (3 cenários) | 100% |
| Não usou vencido em receita (juiz) | 100% |
| Coerência das receitas (juiz) | 5.0 / 5 |
| Aproveitamento dos itens (juiz) | 4.8 / 5 |
| Tempo médio de resposta | 4.8 s |

O "juiz" é o próprio modelo, com temperatura 0, avaliando a resposta (técnica LLM-as-a-judge). A coluna `nota_humana` do CSV é para a equipe conferir.
