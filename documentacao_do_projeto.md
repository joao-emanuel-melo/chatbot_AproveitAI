# AproveitAI

O AproveitAI ajuda a preparar refeições com os alimentos que já estão em casa. Ele prioriza receitas sem compras e, entre opções comparáveis, os lotes em boas condições mais próximos do vencimento.

## Instalação

Esta entrega foi testada com Python 3.14. Instale as dependências e inicie o aplicativo na pasta do projeto.

```powershell
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Abra `http://localhost:8501`. O cadastro e o botão **Sugerir receitas** funcionam sem chave da API.

## Como usar

1. Em **Minha Geladeira**, adicione os alimentos com suas quantidades, validades quando conhecidas e condições de armazenamento. Se houver lotes diferentes do mesmo alimento, cadastre cada um separadamente.
2. Em **Orçamento e preços**, salve seu limite em reais. Informe o tamanho e o preço das embalagens que encontrou ou selecione **Recife (PE)** em **Cidade da compra** para usar as referências do Procon-PE. O cálculo usa embalagens inteiras. Deixe o limite em branco para consultar o que pode preparar em casa.
3. Clique em **Sugerir receitas**. Se quiser adaptar a próxima sugestão, use **Ingredientes a evitar**.
4. Descreva o que quer no chat, como “Tenho 2 ovos, 1 tomate e 1 batata. Quero algo na frigideira sem gastar.” Confira as quantidades e marque a condição dos itens que já verificou antes de clicar em **Confirmar e sugerir receitas**. Com o Gemini configurado, continue a conversa com “E sem ovos?” para adaptar o preparo.

O cadastro, o orçamento e os preços são individuais e duram enquanto a sessão do navegador estiver ativa. **Limpar conversa** apaga as mensagens e preferências informadas no chat. O cadastro e as configurações permanecem disponíveis na sessão.

## Preços de referência no Recife

Selecione **Recife (PE)** em **Cidade da compra**. Marque **Ver preços de referência do Recife** para ver as médias por embalagem, o período da coleta e o número de lojas. O aplicativo usa somente as colunas de estabelecimentos identificados como Recife na planilha do Procon-PE.

- A consulta cobre **arroz, ovos e macarrão espaguete**. A média usa as lojas que informaram um preço para a mesma embalagem. Alimentos vendidos por quilo com receitas em unidades, como banana e cebola, continuam no cadastro manual.
- Com um limite positivo, o aplicativo usa as referências elegíveis no chat e no botão **Sugerir receitas**. Preços cadastrados por você têm prioridade. Com R$ 0, as sugestões não disparam a pesquisa.
- O aplicativo tenta consultar a edição mais recente anunciada pelo Procon-PE, mantém o resultado em cache por até uma hora e sinaliza quando usa a cópia de reserva. Se a conexão voltar, use **Tentar consulta online novamente** para atualizar a tabela. Os valores são estimativas das datas indicadas. A seleção da cidade é manual e funciona sem chave Gemini.

[Pesquisas de cesta básica do Procon-PE](https://www.procon.pe.gov.br/pesquisa-de-preco/36-pesquisa-de-preco/cesta-basica-geral) · [Edição de setembro de 2026](https://www.procon.pe.gov.br/images/2026/CB/1__CESTA_BSICA_SETEMBRO_DE_2026_1.pdf)

## Configurar o Gemini

Para uso local, você pode informar sua chave na barra lateral do aplicativo. Para uma instância compartilhada, configure a chave no servidor. Os comandos abaixo são para PowerShell.

```powershell
$env:GOOGLE_API_KEY = "SUA_CHAVE"
python -m streamlit run app.py
```

Quando `GOOGLE_API_KEY` ou `GEMINI_API_KEY` está configurada, o widget de chave fica oculto e a chave do servidor é usada somente pelo backend. Em **Chave Gemini opcional**, use **Testar interpretação do Gemini** para confirmar que o modelo reconhece 1 banana e 40 g de aveia em um pedido de exemplo. O teste usa a API real e não modifica a geladeira nem o histórico.

Na interpretação, o modelo recebe a pergunta, os nomes e unidades do catálogo e um trecho curto da conversa. Na geração, recebe o pedido, um trecho da troca anterior, as quantidades confirmadas, as exclusões, o limite e os preços por embalagem disponíveis. Quando a interpretação falha, o aplicativo tenta reconhecer listas simples de ingredientes localmente.

## Como a sugestão é validada

Com uma chave Gemini, o chat e o botão **Sugerir receitas** podem criar combinações e preparos além das 21 receitas do catálogo. O aplicativo identifica a origem no resultado. Quando a geração fica indisponível ou as propostas falham na validação, o aplicativo consulta o catálogo.

- Alimentos vencidos, com armazenamento inadequado ou ainda a confirmar ficam fora das sugestões e aparecem em um aviso.
- A receita só é exibida se houver quantidade suficiente em casa ou se o complemento tiver preço informado e couber no limite. Com R$ 0 ou sem limite definido, só entram opções sem compras.
- Ingredientes cadastrados em **Outro alimento** podem entrar nas receitas do Gemini na unidade informada. A sugestão usa somente os lotes confirmados para esses ingredientes.
- Os preparos podem usar água potável. As compras usam preços manuais ou referências elegíveis do Procon-PE.

[Orientações de armazenamento e preparo da Anvisa](https://www.gov.br/anvisa/pt-br/centraisdeconteudo/publicacoes/alimentos/manuais-guias-e-orientacoes/cartilha-boas-praticas-para-servicos-de-alimentacao.pdf)

## Avaliação

Para rodar os cenários de receitas, a geração simulada, as verificações locais de interpretação e os testes de preços do Recife, execute `python avaliacao.py --simular`. Com `GOOGLE_API_KEY` configurada, execute `python avaliacao.py` para medir também o filtro com os 30 casos rotulados. As execuções geram CSVs em `resultados/execucoes/`.

[Relatório atual](resultados/resumo.md)
