1 : Bom dia, vamos começar entao a nossa apresentação sobre o Milestone 3 do nosso projeto GameFinder que é um sistema de pesquisa de jogos da Steam.

2 : Começamos por relembrar onde ficamos na apresentação passada e a avaliação alargada. Depois mostramos a pesquisa semantica e as nossas duas explorações individuais. A seguir mostramos os resultados e o estudo da ablação. Por fim o sistema final com a interface e as conclusoes.

3 : A coleção tem 142 mil jogos da Steam, ligados à Wikidata e à Wikipedia. Trabalhamos com estas quatro necessidades.
No milestone 2 comparámos dois setups no Solr. O simple, que pesquisa só o nome e a descrição, ganhou com MAP 0.90. O boosted, com mais campos e peso 3 no nome, ficou com 0.65.
Daqui ficaram três problemas, e este milestone responde a cada um. Primeiro, os jogos usam palavras diferentes das da query, por isso acrescentámos pesquisa semântica. Segundo, não sabíamos porque é que mais campos pioravam os resultados, e fizemos um estudo de ablação. Terceiro, a avaliação era pequena, por isso alargámo-la.

4 : No M2 testámos 2 setups. Agora testámos 12.
Para saber se um setup é bom, temos de saber que jogos estão certos para cada necessidade. Por isso lemos cada jogo e marcamos se é relevante ou não. Não dá para fazer isto aos 142 mil jogos, por isso só vemos os primeiros resultados de cada setup. No total são 277 jogos.
Voltámos a classificar 40 jogos e concordámos em 36, ou seja, 90%. Descontando o que se acertaria por sorte, dá um kappa de 0.80, que é uma concordância forte.
Também corrigimos a métrica do M2: agora, se os 10 primeiros resultados estão todos certos, a nota é 1.


5 : O Solr só encontra jogos que tenham as mesmas palavras da query. A pesquisa semântica compara o significado: por exemplo, peaceful encontra jogos descritos como relaxing.
Usamos um modelo chamado MiniLM, que transforma o nome e a descrição de cada jogo numa lista de números, um vetor. A query também é transformada num vetor, e mostramos os jogos com o vetor mais parecido.
O resultado foi pior do que o Solr simples: MAP de 0.64 contra 0.90. Um só vetor para o jogo todo mistura tudo, por isso perde detalhes.

6 : Um só vetor para o jogo todo pode perder a parte importante da descrição. Por isso dividi cada descrição em pedaços pequenos, e cada jogo fica com a nota do seu melhor pedaço.
Ajuda no IN2: os 5 primeiros estão certos, porque o pedaço que fala de co-op online tem nota alta.
Prejudica no IN1: o Pillow Fight aparece em primeiro por ter um pedaço calmo, mas é um jogo de lutas.
Em média ficou pior, mas usamo-lo na interface para mostrar porque é que cada jogo apareceu.
Passo agora a palavra ao Miguel.

13 : 
13 : Para concluir:
O Solr simples já funciona muito bem. O boosted perdia por causa do peso 3 no nome.
A pesquisa semântica sozinha é mais fraca, e os pedaços só ajudam quando a informação está num só sítio.
A fusão é a melhor nos 5 primeiros resultados. O Solr com peso 1 no nome tem o melhor MAP.
A maior limitação é termos só 4 necessidades. Para melhorar, o sistema devia perceber o "no" de "no combat", e devíamos testar com mais necessidades.
Obrigado, estamos disponíveis para perguntas.


---------------------------------------------------------------------------

3. Pesquisa semântica (base do grupo)
A ideia: o Solr só encontra jogos com as mesmas palavras que a query. Um modelo de linguagem consegue comparar significados.

Como funciona:

O modelo MiniLM lê o nome e a descrição de cada jogo e transforma-os num vetor de 384 números.
Textos com significados parecidos ficam com vetores parecidos.
Na pesquisa, a query também é transformada num vetor, e os jogos são ordenados pelo vetor mais parecido (semelhança de cosseno).
Os vetores dos 142 mil jogos são calculados uma vez (cerca de 20 min) e guardados num ficheiro. Depois disso, cada pesquisa demora menos de 1 s.
Chamamos a este setup dense: um vetor por jogo. O resultado foi um MAP@10 de 0.636, pior do que o simple (0.899).

Porque é que fica pior:

um só vetor faz uma média do jogo todo, e os detalhes perdem-se;
o modelo só lê os primeiros 256 tokens, por isso as descrições longas são cortadas;
não percebe o "no" de "no combat".
4. A tua exploração: passage retrieval
A pergunta
Se o jogo todo vira um só vetor, perde-se a parte importante da descrição? As descrições costumam começar pela história, e a frase que interessa ("joga online com amigos") aparece mais abaixo, ou até fica cortada.

O que fizeste
Cada jogo é dividido em passagens (pedaços):
uma passagem só com o nome;
a descrição cortada em pedaços de 160 tokens, com 32 de sobreposição, para nenhuma frase ficar cortada a meio.
Cada passagem tem o seu vetor. No total são 507 959 passagens.
Um jogo vale o mesmo que a sua melhor passagem.
Onde está no código: a divisão em passagens está em src/semantic_index.py e a pesquisa em src/search_m3.py.

O que deu
IN1	IN2	IN3	IN4	MAP@10
Um vetor (dense)	0.571	0.416	0.767	0.790	0.636
Passagens	0.357	0.560	0.443	0.716	0.519
Ajuda no IN2: os 5 primeiros estão todos certos (RRRRR), a começar pelo Eden Crafters. O pedaço que fala de co-op online tem nota alta, mesmo que o resto da descrição seja a história.
Prejudica no IN1 e no IN3:
no IN1 aparece em 1.º o Pillow Fight, que tem um pedaço calmo mas é um jogo de lutas;
no IN3 aparece em 1.º o Samurai Ninja Wars, que fala de samurais mas não se passa no Japão.
A conclusão
A melhor passagem funciona quando a informação está num só sítio (o modo co-op), e falha quando a necessidade é sobre o jogo todo (sem combate, ambientado no Japão).

Onde é usada no sistema
Na interface, por baixo de cada resultado, aparece o pedaço mais próximo da query (o texto com a barra verde). Serve para explicar porque é que o jogo apareceu.
No ranking final não se usam as passagens. A fusão final é com o dense, porque funcionou melhor.
5. A exploração do Miguel: fusão (RRF)
A pergunta: o Solr e a pesquisa semântica erram em jogos diferentes? Se sim, juntá-los pode ser melhor do que cada um sozinho.

Como funciona: junta duas listas de resultados. Um jogo na posição r de uma lista recebe 1/(60 + r) pontos, e os pontos das duas listas somam-se. Um jogo que está alto nas duas listas sobe, e um que só está alto numa desce.

Exemplo: o Pillow Fight está alto nas passagens mas não no Solr, por isso desce na fusão.

Resultados:

simple + passagens: P@5 = 1.000;
simple + dense: P@5 = 1.000 e MAP@10 = 0.911 → é o sistema final.
6. Avaliação alargada (a tua parte dos slides)
Mais setups: passámos de 2 para 12.

Classificar a relevância: para cada necessidade, lemos cada jogo (descrição, tags e Wikipedia) e marcamos 1 se é relevante e 0 se não é.

Pooling: não dá para classificar os 142 mil jogos. Por isso juntamos os primeiros resultados de todos os setups numa lista e só classificamos esses, que são 277 jogos. A lista é baralhada, para não se saber de que setup vem cada jogo.

Verificação: voltaste a classificar 40 jogos sem ver as primeiras classificações e concordaste em 36, ou seja, 90%. Descontando o que se acertaria por sorte, dá κ = 0.80, que é uma concordância forte.

Métricas:

Métrica	O que mede
P@5 / P@10	Quantos dos 5 ou 10 primeiros estão certos
AP@10	Se os certos estão no topo
MAP@10	A média do AP@10 nas 4 necessidades
nDCG@10	Parecido com o AP@10, mas dá mais peso às primeiras posições
Curvas PR	A precisão à medida que se desce na lista
Correção ao M2: o AP@10 passou a dividir por min(R, 10). Assim, se os 10 primeiros estão todos certos, o AP@10 é 1. Era exatamente o que o professor tinha criticado.

7. Ablação
Para que serve: perceber porque é que o boosted perdia, mudando uma coisa de cada vez.

Mudança	MAP@10	Conclusão
Só análise em inglês (stemming)	0.899 → 0.911	Não é o culpado
Só os campos e pesos do boosted	0.899 → 0.710	O problema está aqui
Boosted sem phrase boost	0.653 → 0.653	Não muda nada
Boosted com o nome a peso 1	0.653 → 0.927	O culpado era o peso 3 no nome
Com peso 3, uma palavra da query no nome chega para o jogo subir. Foi assim que o Kingdom Of Peace (um jogo de guerra) apareceu nos jogos "peaceful".

8. Resultados finais
Setup	P@5	P@10	MAP@10
Simple (Solr)	0.950	0.925	0.899
Boosted (Solr)	0.700	0.750	0.653
Dense (semântica)	0.800	0.750	0.636
Passagens (tu)	0.750	0.675	0.519
Fusão simple + passagens	1.000	0.900	0.883
Final: simple + dense	1.000	0.925	0.911
Boosted com peso 1 (ablação)	0.950	0.950	0.927
Porque escolhemos a fusão se o boosted com peso 1 tem MAP mais alto:

tem os 5 primeiros perfeitos, e é isso que o utilizador vê primeiro;
com só 4 necessidades, a diferença no MAP corresponde a poucas trocas de posição.


------------------------------------------------------------------

O log-odds ratio é uma forma de descobrir que palavras são típicas de um grupo de textos em comparação com outro. Por exemplo:

que palavras são típicas das descrições de jogos Casual em relação aos outros jogos?
que palavras aparecem mais na Steam do que na Wikipedia?
Dá a cada palavra uma pontuação:

muito positiva → a palavra é típica do grupo A;
perto de 0 → aparece igual nos dois;
muito negativa → é típica do grupo B