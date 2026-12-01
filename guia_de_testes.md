# Guia de testes do AproveitAI antes da apresentação

Use os cenários com roteiro para conferir o funcionamento da versão que será apresentada. Depois, teste combinações próprias para identificar situações que o roteiro pode deixar de fora. Observe se o app aproveita os ingredientes disponíveis, respeita o orçamento e explica quando uma compra depende de um preço estimado.

## Preparação

1. Use o computador, o navegador e a conexão previstos para a apresentação. Na pasta do projeto, execute os comandos abaixo.

   ```bash
   python -m pip install -r requirements.txt
   python avaliacao.py --simular
   python -m streamlit run app.py
   ```

2. Confira no terminal **24/24 cenários de receita aprovados** e as mensagens de verificação dos preços do Recife e da geração simulada. A consulta real ao Procon-PE e o chat com o Gemini são conferidos no navegador.
3. Abra `http://localhost:8501`. Use uma sessão nova quando o cenário pedir estoque vazio. Feche todas as janelas privativas antes de abrir outra sessão privativa. **Limpar conversa** limpa o histórico e as exclusões do chat. O estoque, o orçamento e os preços manuais permanecem na sessão.
4. Execute os cenários 1 a 5 sem chave Gemini para conferir os resultados do catálogo. Para o cenário 6, configure uma chave válida e clique em **Testar interpretação do Gemini**. A resposta deve confirmar que a API reconheceu 1 banana e 40 g de aveia no exemplo. [Instalação e configuração](documentacao_do_projeto.md)

## Cenários com roteiro

### 1. Refeição com R$ 0

Em uma sessão nova, adicione **1 abobrinha** em **Minha Geladeira**. Em **Condição do alimento**, selecione **Em boas condições e armazenado adequadamente**. Salve o limite de **R$ 0** e clique em **Sugerir receitas**.

**Resultado esperado.** O app sugere **Abobrinha na frigideira**, mostra o preparo, indica como aproveitar a casca e exibe **R$ 0,00 em compras**. O preparo pode usar água.

### 2. Validade e conservação

Em uma sessão nova, com limite de **R$ 0**, cadastre quatro lotes.

| Alimento | Quantidade | Validade | Condição |
| --- | --- | --- | --- |
| Banana | 1 un. | Amanhã | Em boas condições e armazenado adequadamente |
| Abobrinha | 1 un. | Daqui a sete dias | Em boas condições e armazenado adequadamente |
| Ovo | 2 un. | Ontem | Em boas condições e armazenado adequadamente |
| Arroz cozido | 150 g | Amanhã | Ainda não conferi |

Clique em **Sugerir receitas**. **Banana assada** deve aparecer primeiro. O ovo vencido e o arroz com conservação a confirmar devem aparecer no aviso de itens fora das receitas e ficar de fora dos preparos.

### 3. Compra no limite exato

Em uma sessão nova, cadastre **1 abobrinha** em boas condições. Em **Orçamento e preços**, cadastre um preço manual de **R$ 2,25** para uma embalagem de **1 ovo**. Salve um limite de **R$ 4,50** e gere uma sugestão. Repita com **R$ 4,49**.

**Resultado esperado.** Em ambos os limites, **Abobrinha na frigideira** aparece primeiro. Com R$ 4,50, o **Omelete de abobrinha** aparece como alternativa e informa a compra de duas embalagens, com total de R$ 4,50. Com R$ 4,49, o omelete fica fora das opções.

### 4. Preços do Recife e prioridade do preço manual

Em uma sessão nova, cadastre **1 tomate** e **1 cenoura**, ambos em boas condições. Em **Cidade da compra**, selecione **Recife (PE)** e marque **Ver preços de referência do Recife**.

1. Confira se a tabela mostra o preço por embalagem, o número de lojas, o período da coleta e o link do Procon-PE. Use o valor apresentado no dia do teste. Se aparecer o aviso de indisponibilidade, registre o resultado como **cópia de reserva**.
2. Salve um limite que cubra a embalagem de arroz da tabela. Clique em **Sugerir receitas**. A opção **Arroz de tomate e cenoura** deve apresentar a embalagem inteira, o **Total estimado** e a fonte da pesquisa.
3. Troque a seleção para **Outra cidade** e gere outra sugestão. O controle de preços do Recife deve desaparecer. Na resposta mais recente, o app deve indicar que falta arroz e omitir o modo de preparo.
4. Volte para **Recife (PE)**. Cadastre manualmente **1000 g de arroz** por **R$ 3,00**, salve o limite de **R$ 3,00** e gere a sugestão. O app deve usar o valor informado e mostrar **Total da compra** de R$ 3,00.

### 5. Edição e remoção de um lote

Em uma sessão nova, cadastre **1 abobrinha** em boas condições e salve o limite de **R$ 0**. Selecione o lote existente em **Lote da geladeira**, edite a quantidade para **0,5** e use **Salvar alimento**. Gere outra sugestão e depois use **Remover lote**.

**Resultado esperado.** A tabela mostra a quantidade alterada. A resposta informa que falta abobrinha para o preparo e deixa de exibir o modo de preparo. Após remover o lote, a geladeira fica vazia e o botão **Sugerir receitas** fica desativado.

### 6. Chat com Gemini e adaptação de receita

Em uma sessão nova com Gemini configurado, envie estas mensagens, uma por vez.

1. **“Tenho 2 ovos, 1 tomate e 1 batata. Quero algo na frigideira sem gastar.”** O chat deve abrir um rascunho. Selecione **Em boas condições e armazenado adequadamente** em cada item e clique em **Confirmar e sugerir receitas**. Confira se aparece uma opção com o selo **Sugerida pelo Gemini**, modo de preparo na frigideira e **R$ 0,00 em compras**. O título pode variar. Verifique se os ingredientes e suas quantidades cabem nos lotes cadastrados.
2. **“Quem ganhou a Copa do Mundo de 2018?”** O chat deve redirecionar a conversa para culinária.
3. **“E sem ovos?”** O chat deve sugerir um preparo com batata ou tomate, usando a geladeira já cadastrada. Confira se a nova receita omite o ovo, mantém o limite de R$ 0 e se a barra lateral indica a exclusão.

## Cenários livres

Comece por dois percursos e use ingredientes, quantidades e frases diferentes dos roteiros. Antes de gerar cada resposta, anote o que espera ver e o que faria a sugestão falhar.

- **Geladeira com pouco estoque.** Misture um ingrediente disponível só em parte, um que vence hoje e outro com conservação desconhecida. Confira se o app pede o que falta ou oferece um preparo que cabe no estoque.
- **Entradas fora do padrão.** Tente salvar uma quantidade zero ou um orçamento negativo. No chat, diga “Tenho R$ 30, mas só quero gastar R$ 10”. Confira se o app pede a confirmação do limite antes de sugerir compras.
- **Continuação e preferências.** Informe ingredientes no chat, descarte um rascunho e peça uma versão mais rápida ou sem um ingrediente. Confira se o estoque só muda quando você confirma os itens e se a restrição é aplicada na sugestão seguinte.
- **Conservação a confirmar no chat.** Em uma sessão nova, envie a primeira mensagem do cenário 6 e confirme o rascunho mantendo **Ainda não conferi** em todos os itens. A resposta deve indicar os lotes pendentes e oferecer um preparo depois que você conferir a conservação, ajustar a condição em **Minha Geladeira** e clicar em **Sugerir receitas**.
- **Indisponibilidade do Procon-PE.** Se tiver um ambiente local de teste, reinicie o Streamlit com a internet desconectada. Selecione **Recife (PE)** e marque **Ver preços de referência do Recife**. Confira o aviso, a data da cópia de reserva e o funcionamento do cadastro manual. Reconecte a internet, clique em **Tentar consulta online novamente** e confira se os preços voltam a aparecer sem o aviso.

## Registro e ensaio final

Registre cada cenário como **Aprovado**, **Falhou** ou **Bloqueado**. Para uma falha, anote os dados informados, o que apareceu e os passos para repetir. Para um bloqueio, registre a causa, como falta de chave, conexão ou resposta da fonte.

| Cenário | Resultado | Evidência ou observação |
| --- | --- | --- |
|  |  |  |
|  |  |  |
|  |  |  |

Resolva antes da apresentação qualquer caso que exiba uma compra acima do limite, use um lote vencido ou apresente uma referência do Recife sob outra cidade. Na mesma máquina da apresentação, ensaie **R$ 0 → compra no limite → referência do Recife**. Inclua o chat se a chave tiver funcionado no ensaio. Se o Procon-PE estiver indisponível, demonstre o preço manual ou a cópia de reserva com o período da coleta visível.
