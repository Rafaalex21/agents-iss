# Resultados da matriz de experimentos (F5)

Relatório da tarefa T-23. Mede o agente de extração (C7) contra o gabarito prata (D-27) nas 10 células da matriz: Qwen3 4B e Qwen3 14B, ambos em GGUF Q4_K_M, cada um nos cinco níveis de harness da seção 9 do `SPEC.md`.

- **Gabarito:** prata, com 254 pares (235 do cadastro nacional e 19 da conferência na lei), extrato da NFS-e de 03/09/2026.
- **Fotografias:** as mesmas em todas as células, com 600 pares município × subitem por execução.
- **Intervalos:** 95%, por bootstrap de percentil com 1.000 reamostragens dos pares e semente 42. As diferenças usam bootstrap pareado nos mesmos pares.
- **Rodada:** de 02/12/2026 a 04/12/2026, numa só máquina, com o llama-swap local.

## Execuções

| Execução | Modelo | Nível | Pares com achado |
|---|---|---|---|
| 11 | 4B | 0 · resposta livre | 600 |
| 12 | 4B | 1 · gramática | 600 |
| 13 | 4B | 2 · mais evidência literal | 600 |
| 16 | 4B | 3 · mais autoconsistência | 600 |
| 10 | 4B | 4 · mais refinamento | 600 |
| 14 | 14B | 0 | 600 |
| 15 | 14B | 1 | 600 |
| 8 | 14B | 2 | 600 |
| 17 | 14B | 3 | 600 |
| 18 | 14B | 4 | 600 |

A execução 10 começou como piloto e foi completada pela matriz. As execuções 9 (piloto incompleto) e as anteriores à 8 ficam fora da comparação.

## Métricas por célula

As tabelas desta seção e da seguinte usam a conferência literal com que a matriz rodou. A conferência tolerante e os números dela estão em [Conferência tolerante](#conferência-tolerante-d-28).

Acurácia e cobertura dividem pelos 254 pares do gabarito. Precisão e evidência válida dividem pelas alíquotas entregues (o n da coluna).

| Modelo | Nível | Acurácia | Cobertura | Precisão | Evidência válida | n entregues |
|---|---|---|---|---|---|---|
| 4B | 0 | 65,0% [59,1; 70,5] | 97,2% [94,9; 99,2] | 66,8% [60,8; 72,6] | 56,3% [50,0; 62,5] | 247 |
| 4B | 1 | 63,8% [57,5; 69,7] | 99,6% [98,8; 100,0] | 64,0% [57,7; 70,0] | 32,4% [26,5; 38,1] | 253 |
| 4B | 2 | 15,7% [11,4; 20,5] | 19,3% [14,6; 24,0] | 81,6% [71,2; 92,7] | 100,0% | 49 |
| 4B | 3 | 18,5% [13,8; 23,6] | 24,8% [19,7; 29,9] | 74,6% [64,4; 85,5] | 100,0% | 63 |
| 4B | 4 | 25,2% [20,1; 30,3] | 34,3% [28,3; 40,2] | 73,6% [64,6; 82,4] | 100,0% | 87 |
| 14B | 0 | 55,1% [48,8; 61,0] | 68,5% [62,6; 74,0] | 80,5% [74,5; 86,1] | 79,9% [73,7; 85,8] | 174 |
| 14B | 1 | 59,8% [53,5; 65,7] | 75,2% [70,1; 80,7] | 79,6% [74,0; 85,1] | 80,1% [74,1; 85,4] | 191 |
| 14B | 2 | 36,6% [30,3; 42,1] | 44,1% [38,2; 50,4] | 83,0% [75,4; 89,7] | 100,0% | 112 |
| 14B | 3 | 42,9% [36,6; 49,2] | 51,6% [45,3; 57,5] | 83,2% [76,1; 89,6] | 100,0% | 131 |
| 14B | 4 | 43,3% [37,4; 49,2] | 52,0% [45,7; 58,3] | 83,3% [76,4; 89,5] | 100,0% | 132 |

- **Recuperação nos candidatos:** 100% em todas as células (n = 140 pares em que alguma execução achou um trecho com a alíquota certa). O índice não é o gargalo.
- **Abstenção correta:** não medida. O gabarito prata não diz quais pares não têm alíquota na lei; medir exige gabarito ouro ou validação na tela.

## Comparações pareadas

### 14B menos 4B, no mesmo nível

| Nível | Acurácia | Cobertura |
|---|---|---|
| 0 | −9,8 pontos [−15,0; −5,1] | −28,7 pontos [−34,6; −22,8] |
| 1 | −3,9 pontos [−9,8; +1,6] | −24,4 pontos [−29,9; −18,9] |
| 2 | +20,9 pontos [+13,8; +26,8] | +24,8 pontos [+17,7; +31,9] |
| 3 | +24,4 pontos [+17,7; +30,3] | +26,8 pontos [+19,3; +33,5] |
| 4 | +18,1 pontos [+11,8; +24,0] | +17,7 pontos [+11,0; +24,0] |

### Cada nível contra o anterior, no mesmo modelo

| Passo | 4B · acurácia | 4B · cobertura | 14B · acurácia | 14B · cobertura |
|---|---|---|---|---|
| 0 → 1 (gramática) | −1,2 [−4,3; +2,4] | +2,4 [+0,4; +4,7] | +4,7 [+1,6; +8,3] | +6,7 [+3,1; +10,2] |
| 1 → 2 (evidência literal) | −48,0 [−53,9; −41,7] | −80,3 [−85,0; −75,6] | −23,2 [−28,3; −18,1] | −31,1 [−37,0; −25,6] |
| 2 → 3 (autoconsistência) | +2,8 [−0,0; +5,9] | +5,5 [+2,0; +9,4] | +6,3 [+2,8; +10,2] | +7,5 [+3,5; +11,4] |
| 3 → 4 (refinamento) | +6,7 [+3,1; +10,6] | +9,4 [+5,5; +13,4] | +0,4 [−1,2; +2,4] | +0,4 [−1,6; +2,8] |

Diferenças em pontos percentuais, com intervalo de 95%. Os extremos: 4B nível 4 menos 4B nível 0 dá −39,8 pontos de acurácia [−46,1; −34,3]; 14B nível 4 menos 14B nível 0 dá −11,8 [−16,9; −6,7].

## Leitura

1. **Sem conferência, o 4B parece melhor do que é.** Nos níveis 0 e 1 ele responde quase todos os pares e acerta uns 65%, mais que o 14B. Mas só 56% e 32% das evidências que ele cita aparecem no trecho. O 14B responde menos e cita certo em 80% das vezes. A acurácia alta do 4B sem harness vem de respostas que ninguém consegue auditar.
2. **A conferência literal da evidência é o passo que mais pesa.** Do nível 1 para o 2, o 4B entrega 49 alíquotas em vez de 253 e o 14B 112 em vez de 191. A precisão sobe (64% → 82% no 4B), mas a acurácia cai muito mais do que a precisão sobe. Como os níveis 1 e 2 pedem a mesma coisa ao modelo (temperatura 0, mesma semente) e só muda o que é entregue, a queda vem quase toda de respostas certas cuja evidência não passou na conferência: o 4B acertava 162 pares no nível 1 e entrega 40 no nível 2. A seção [Evidências recusadas](#evidências-recusadas-inventadas-ou-cópias-imperfeitas) separa essas evidências em inventadas e cópias imperfeitas; com a conferência tolerante que saiu dela, o 4B no nível 2 sobe de 15,7% para 29,1%.
3. **Com harness, o tamanho do modelo importa.** Do nível 2 em diante, com a evidência conferida, o 14B acerta de 18 a 24 pontos a mais que o 4B, e nenhum intervalo cruza o zero. O harness não compensou o tamanho: o melhor 4B conferido (nível 4, 25,2%) fica abaixo do pior 14B conferido (nível 2, 36,6%). Com a conferência tolerante, a vantagem do 14B no nível 2 cai para 11,4 pontos, ainda com o intervalo longe do zero.
4. **Autoconsistência e refinamento rendem pouco e custam caro.** No 14B, o nível 3 soma 6 pontos ao nível 2 e o nível 4 não soma nada ao 3. No 4B, os dois somam uns 9 pontos juntos. O 14B nos níveis 3 e 4 levou cerca de 1h50 por célula, contra uns 55 minutos nos níveis 0 e 1.
5. **Precisão estável em ~83% no 14B conferido.** Quando o 14B entrega uma alíquota com evidência conferida, ela bate com o gabarito em cerca de 5 de cada 6 pares, em todos os níveis de 2 a 4. Para o uso pretendido (alíquotas com fonte, revisáveis), esse é o número que mais importa, junto com a cobertura.

## Evidências recusadas: inventadas ou cópias imperfeitas

Para saber o que a conferência literal está jogando fora, cada resposta do nível 1 que deu alíquota e foi recusada pela conferência foi comparada com os trechos dos documentos que o modelo recebeu (`scripts/recusadas.py`, sem modelo e sem alterar o banco). As classes vão da mais próxima do texto da lei à mais distante; a coluna "certas" conta as que batem com o gabarito.

| Grupo | O que é | 4B (exec. 12) | certas | 14B (exec. 15) | certas |
|---|---|---|---|---|---|
| Cópia imperfeita | O texto da lei, com o cabeçalho do pedido (`[id] art. 71`) ou a base legal (`Art. 35, LC 116/2003: '...'`) na frente; diferença de acento, pontuação, maiúscula ou hífen; número do trecho errado com a evidência literal noutro candidato; ou letras e palavras trocadas em ≥ 90% do texto | 141 | 54 | 27 | 22 |
| Colagem | Pedaços literais de lugares diferentes do trecho, ligados por reticências ou sem marca | 51 | 18 | 13 | 7 |
| Literal, mas não sustenta a alíquota | A evidência está no trecho, mas não traz a alíquota: a descrição do subitem com a alíquota tirada de outro lugar, um recorte que para antes do número, ou uma lista que não cita o subitem | 48 | 16 | 72 | 28 |
| Não é citação | Referência à lei no lugar do texto (`art. 256, da LC 116/2003`, quase sempre atribuída à lei nacional), paráfrase ou explicação escrita pelo modelo | 139 | 32 | 8 | 3 |
| Resposta incompleta | Encontrou sem alíquota ou JSON quebrado | 1 | 0 | 3 | 0 |
| **Total** | | **380** | **120** | **123** | **60** |

A pergunta tem respostas diferentes para cada modelo:

- **4B:** pouco é invenção pura (1 resposta sem apoio nenhum no texto), mas um terço das recusas (139) não é citação: o 4B escreve uma referência à lei, em geral errada, no lugar do trecho. Outro terço (141) é cópia imperfeita, e é aí que estão quase metade das alíquotas certas perdidas.
- **14B:** quase não inventa nem parafraseia (8). A maior parte das recusas (72) é uma citação literal que não contém a alíquota: o 14B cita a descrição do subitem e tira a alíquota da regra geral ou de outra linha. A conferência tem razão em recusar essas, porque a evidência não prova o número.

**Simulação de uma conferência mais tolerante,** aplicada às mesmas respostas do nível 1. "Segura" aceita também as cópias que só diferem por cabeçalho, base legal na frente, acento, pontuação, maiúscula, hífen ou número do trecho; "frouxa" aceita também as cópias com ≥ 90% do texto. As duas continuam exigindo que a evidência traga a alíquota e cite o subitem quando enumera subitens.

| Execução | Conferência | Acurácia | Cobertura | Precisão |
|---|---|---|---|---|
| 4B nível 1 | atual (= nível 2) | 16,5% | 19,7% | 84,0% |
| 4B nível 1 | segura | 28,0% | 33,1% | 84,5% |
| 4B nível 1 | frouxa | 30,7% | 36,6% | 83,9% |
| 14B nível 1 | atual (= nível 2) | 36,2% | 43,7% | 82,9% |
| 14B nível 1 | segura | 37,4% | 44,9% | 83,3% |
| 14B nível 1 | frouxa | 41,7% | 49,2% | 84,8% |

A precisão não cai em nenhuma das duas: as cópias imperfeitas acertam tanto quanto as literais. A tolerância segura quase dobra a acurácia do 4B conferido (16,5% → 28,0%) e mexe pouco no 14B; a frouxa soma mais 5 pontos ao 14B. Mesmo assim o 4B fica abaixo do 14B. A conferência atual, aplicada de novo, dá 16,5% no 4B contra os 15,7% da execução 13, porque as duas rodadas não saíram idênticas; a simulação é uma estimativa.

## Conferência tolerante (D-28)

A partir desta análise, a conferência passou a aceitar as cópias imperfeitas (cabeçalho ou base legal na frente; acento, maiúscula, pontuação, hífen de quebra de linha; cópia com pelo menos 40 caracteres e 90% igual ao trecho), mas recusa sempre um número diferente. O achado grava o pedaço do trecho como está na lei, e não o texto do modelo; é nesse pedaço que a alíquota é procurada. O piso de 2% escrito com palavras no meio (`alíquota de ISS mínima de dois por cento`) também passou a ser recusado, porque uma amostra das novas aceitas mostrou um caso desses.

`agents-iss reconferir` aplicou a nova conferência às respostas gravadas dos níveis 0 a 2, sem chamar o modelo, criando as execuções 19 a 24 (as originais ficaram intactas):

| Modelo | Nível | Original | Reconferida | Diferença pareada |
|---|---|---|---|---|
| 4B | 2 | 15,7% (exec. 13) | 29,1% [23,6; 34,6] (exec. 22) | +13,4 pontos [+9,4; +17,7] |
| 14B | 2 | 36,6% (exec. 8) | 40,6% [34,3; 46,5] (exec. 19) | +3,9 pontos [+1,6; +6,7] |

A precisão ficou no mesmo lugar (81,3% no 4B, 84,4% no 14B). Nos níveis 0 e 1 a alíquota entregue não depende da conferência, então só a evidência válida muda: no 4B, de 56% para 75% (nível 0) e de 32% para 59% (nível 1); no 14B, de 80% para 85% e para 89%.

Com a conferência tolerante, o 14B no nível 2 ainda acerta 11,4 pontos a mais que o 4B [+5,1; +17,3]. A diferença entre os modelos encolheu à metade, mas continua de pé.

Os níveis 3 e 4 guardam só a amostra escolhida pela votação, e a votação depende das outras amostras; por isso não podem ser reconferidos. Rodar de novo não vale a pena: os dois modelos saíram de uso quando o Bonsai virou o principal (D-29). Por isso, as linhas dos níveis 3 e 4 nas tabelas acima são da conferência literal.

## Funil do recall

O recall é a fração dos pares do gabarito em que a alíquota certa foi entregue; é a acurácia das tabelas acima com outro nome. `agents-iss avaliar --funil` diz em que etapa cada par se perde. O par em que o modelo deu a alíquota certa fica em "entregue" ou "recusada na conferência"; cada um dos outros vai para a primeira etapa em que se perde. Para as etapas da lei e dos candidatos, o funil procura uma cláusula com a alíquota certa que cite o subitem, o item dele ou a regra geral: um 5% de retenção ou de multa não conta.

Nível 2, regra geral marcada e evidência em duas partes, reconferidas sem o modelo (execuções 26 e 29):

| Etapa em que o par se perde | 14B | 4B |
|---|---|---|
| Lei não coletada | 0 | 0 |
| Lei coletada sem a alíquota certa para o subitem | 47 | 53 |
| Alíquota na lei, mas fora dos candidatos | 22 | 20 |
| Modelo sem alíquota | 15 | 0 |
| Alíquota errada | 18 | 18 |
| Alíquota certa recusada na conferência | 45 | 84 |
| **Alíquota certa entregue (recall)** | **107 (42,1%)** | **79 (31,1%)** |
| Municípios com recall de 50% ou mais | 8 de 13 | 5 de 13 |

Por município, no 14B:

| Município | Recall | Onde perde |
|---|---|---|
| Rio Branco | 18/19 | — |
| Curitiba | 16/19 | modelo |
| Porto Velho | 15/20 | conferência |
| Macapá, Florianópolis | 12/20 | conferência; lei sem a alíquota |
| Porto Alegre, Boa Vista, Palmas | 9 a 10 | conferência e candidatos |
| Vitória | 3/20 | alíquota errada (15) |
| Aracaju, Natal | 1 | lei sem a alíquota (Aracaju); modelo e candidatos (Natal) |
| Cuiabá, Salvador | 0/20 | lei sem a alíquota (12 e 17) |

O que a leitura manual confirmou nos casos de "lei sem a alíquota":
- **Cuiabá e Aracaju:** a lei coletada remete a uma tabela de alíquotas anexa. Correção de 22/12/2026: este relatório dizia que a tabela não estava na fotografia, e ela está. Em Aracaju saiu do PDF como texto corrido e não chegava aos candidatos; em Cuiabá, a linha geral traz `(...)` no lugar do percentual (T-51 do SPEC).
- **Salvador:** a tabela de alíquotas usa códigos próprios do município (`Código 26-C`, `10.0`), não os subitens da LC 116; nem o modelo nem a procura no texto ligam um ao outro.
- **Florianópolis:** a lei coletada não cita os subitens 1.0x nem os 2% do cadastro para informática; o mais provável é a redução estar numa lei posterior, não coletada.

Essas quatro somam a maior parte das 47 perdas da primeira etapa, e todas são de coleta ou de normalização, não do modelo. A procura no texto é aproximada: uma tabela que separa o código e a alíquota em trechos diferentes pode cair nessa etapa sem que a lei esteja incompleta.

## Onde o 14B ainda perde (nível 2, conferência tolerante)

Na execução 19 (14B nível 2 reconferido), os 254 pares do gabarito ficam assim: 103 entregues certos, 19 entregues errados, 63 `não encontrou`, 49 com a alíquota certa recusados pela conferência e 20 errados recusados. A precisão de 84% mostra que, quando entrega, o 14B costuma acertar; o que falta é cobertura. As duas perdas grandes foram examinadas com `scripts/perdas.py`, com amostras lidas à mão.

**Os 63 `não encontrou`.** Todos são pares em que o gabarito vem do cadastro.

| O que o modelo recebeu | Pares |
|---|---|
| Um trecho que outra execução usou como evidência da alíquota certa | 14 |
| A regra geral (`demais serviços`) com a alíquota certa | 12 |
| Um trecho que cita o subitem ou o item com a alíquota certa | 1 |
| A alíquota certa em algum trecho, sem citar o subitem nem a regra geral | 14 |
| Nenhum trecho com a alíquota certa | 22 |

- **27 pares (os três primeiros grupos):** o modelo tinha o que precisava. As observações mostram o padrão: o 14B vê a regra geral e escreve que ela "não é alíquota específica" do subitem, embora o pedido diga que a regra geral vale quando a lei não cita o subitem. Em Natal, por exemplo, o art. 74 (`cinco por cento (5%) [...] para os demais serviços`) estava entre os candidatos de 1.01, e o modelo respondeu que não encontrou.
- **14 pares ambíguos:** o número aparece em índice de lei, em redução condicionada ou em outro contexto; não dá para dizer que o modelo deveria ter achado.
- **22 pares sem a alíquota nos candidatos:** em Cuiabá (8) e Aracaju (10), a lei coletada remete a uma tabela anexa que não chegou aos candidatos (ver a correção acima); a abstenção está certa diante do que o modelo recebeu. Em Palmas (3) e Boa Vista (1), a regra geral existe na lei coletada, mas o Índice não a enviou. A recuperação de 100% nas tabelas acima não pegou isso porque só mede os pares em que alguma execução achou a evidência.
- **Aplicar a regra geral automaticamente não resolve:** dos 31 `não encontrou` com uma regra geral numérica entre os candidatos, só 17 trazem a alíquota do gabarito. A correção precisa passar pelo modelo (pedido mais claro sobre a regra geral, ou uma segunda pergunta só sobre ela), não por uma regra fixa.

**Evidência em duas partes.** Das recusas `evidência não contém a alíquota`, 23 do 14B e 24 do 4B tinham a alíquota certa: o modelo citou a descrição do subitem e tirou o número de outro trecho. Se a evidência pudesse ter duas partes (a que identifica o subitem e a que traz a alíquota):

| Execução | Segunda parte aceita em | Certas recuperadas | Erradas que passariam |
|---|---|---|---|
| 14B nível 2 (19) | qualquer candidato | 19 | 11 |
| 14B nível 2 (19) | só a regra geral | 12 | 4 |
| 4B nível 2 (22) | qualquer candidato | 20 | 15 |
| 4B nível 2 (22) | só a regra geral | 19 | 8 |

Aceitar a segunda parte em qualquer candidato traz quase tantas erradas quanto certas. Restrita à regra geral, soma uns 5 pontos de acurácia ao 14B com a precisão perto dos 83% de hoje.

**O que isso diz sobre o treino.** Das perdas do 14B, a maior parte vem de onde treino não ajuda (tabelas que faltam na coleta, regra geral fora dos candidatos) ou de onde o harness é mais barato (a regra geral recusada pelo modelo, a evidência em duas partes). Só depois de resolver essas vale medir de novo e decidir se há algo que o treino corrigiria, para o 4B ou para o 14B.

## Matriz do Bonsai 27B (D-29)

Depois da troca de modelo principal (D-29), o Ternary-Bonsai 2.5 27B (Q2_0) rodou os cinco níveis em 12/12/2026, com as mesmas fotografias e os mesmos 600 pares por execução. Rodou num banco à parte (`dados/bonsai/agents_iss.db`): uma cópia do banco principal sem execuções, com os documentos renormalizados pelo código atual (T37, T38) e com a conferência tolerante e as recusas A39 a A44.

| Nível | Acurácia | Cobertura | Precisão | Evidência válida | n entregues | Duração |
|---|---|---|---|---|---|---|
| 0 | 54,3% [48,0; 60,6] | 56,7% [50,4; 62,6] | 95,8% [92,0; 98,7] | 97,2% [94,1; 99,4] | 144 | 58 min |
| 1 | 70,1% [64,2; 75,6] | 76,4% [70,5; 81,9] | 91,8% [87,2; 95,4] | 97,9% [95,6; 99,5] | 194 | 58 min |
| 2 | 67,7% [61,8; 73,6] | 71,7% [65,7; 77,2] | 94,5% [90,7; 97,6] | 100,0% | 182 | 58 min |
| 3 | 71,3% [65,7; 76,8] | 75,2% [69,7; 80,7] | 94,8% [91,2; 97,8] | 100,0% | 191 | 2 h |
| 4 | 71,7% [65,7; 77,2] | 75,6% [70,1; 80,7] | 94,8% [91,2; 97,8] | 100,0% | 192 | 2 h 04 |

Funil do recall por nível:

| Etapa em que o par se perde | 0 | 1 | 2 | 3 | 4 |
|---|---|---|---|---|---|
| Lei coletada sem a alíquota certa | 47 | 40 | 40 | 38 | 40 |
| Alíquota na lei, mas fora dos candidatos | 25 | 24 | 24 | 22 | 24 |
| Modelo sem alíquota | 43 | 6 | 6 | 1 | 3 |
| Alíquota errada | 1 | 6 | 6 | 6 | 5 |
| Alíquota certa recusada na conferência | 0 | 0 | 6 | 6 | 0 |
| **Alíquota certa entregue (recall)** | **138** | **178** | **172** | **181** | **182** |
| Municípios com recall de 50% ou mais | 9 de 13 | 11 de 13 | 11 de 13 | 11 de 13 | 11 de 13 |

- **Comparação com o Qwen3.** No nível 4, o Bonsai acerta 71,7% e o 14B acertou 43,3%; a precisão sobe de 83% para 95%. A diferença não é só do modelo: a matriz do Qwen3 rodou com a conferência literal e a normalização antiga. Nos mesmos 600 pares do nível 2 e com a mesma conferência (A40), antes do conserto do cabeçalho de Salvador, a diferença medida foi menor: Bonsai 61,4%, Qwen3-14B 57,9%, Qwen 4 68,9%.
- **O modelo quase não perde mais.** A partir do nível 1, modelo sem alíquota, alíquota errada e recusa somam de 8 a 18 pares. As perdas que sobram (cerca de 64 pares, um quarto do gabarito) são de coleta e de recuperação: lei sem a alíquota certa (Cuiabá 18, Aracaju 10, Florianópolis 8) e alíquota fora dos candidatos (Aracaju 9, Natal 7, Palmas 4).
- **Nível 0.** Sem gramática, o Bonsai se abstém muito (43 pares, 19 deles em Vitória), mas o que entrega quase sempre está certo.
- **Custo dos níveis 3 e 4.** Somam 4 pontos ao nível 2 pelo dobro do tempo. O nível 1 chega perto deles em metade do tempo, mas sem evidência literal garantida (97,9%).
- **Próximo ganho.** Está na coleta e no índice, não no modelo: as tabelas anexas de Cuiabá e Aracaju, a lei consolidada de Florianópolis e os candidatos de Natal e Palmas.

## Eixo de treino (F6)

A pergunta era quanto um ajuste fino sem custo melhora o Bonsai 27B e quanto do harness ele dispensa. **O treino funcionou, mas rendeu pouco, e o modelo sem adaptador continua em uso.** Todo o treino rodou na GPU local, com leis de municípios fora dos 30 e nenhum gasto.

| Treino | O que mudou no gabarito | Entrou em uso? |
|---|---|---|
| Reranker ajustado (LoRA) | Trecho certo nos 5 primeiros sobe de 58,6% para 98,7%; certos de 159 para 174 no nível 2, e errados de 10 para 17 | Não: perde 7 pares e erra mais (D-32) |
| Bonsai ajustado (LoRA) | Tabela abaixo | Não (D-33, D-44) |
| Bonsai por preferência (DPO) | Deixa de cair na alíquota condicionada, mas troca a regra geral por `não encontrou` e perde 58 pares no nível 2 | Não (D-36) |
| GRPO | Não foi rodado | Não (D-39) |

As linhas do reranker e do DPO são de 20 e 22/12/2026, com a coleta daquela data, em que o base acertava 159 pares. Não se comparam em número absoluto com a tabela a seguir, que usa a coleta e os candidatos do agente único de 22/12/2026.

### Bonsai ajustado contra o base

O ajuste usou 822 exemplos com rótulos gerados pelo próprio Bonsai no nível 4 e filtrados contra o cadastro nacional. A comparação usa o mesmo servidor e os mesmos pedidos, ligando e desligando o adaptador, nos 254 pares do gabarito. O IC de 95% reamostra os 13 municípios, e não os pares, e por isso difere do usado na matriz.

| Resposta | Base, nível 2 | Ajustado, nível 2 | Base, nível 4 | Ajustado, nível 4 |
|---|---|---|---|---|
| Alíquota certa com evidência | 177 (69,7%) | 181 (71,3%) | 189 (74,4%) | 191 (75,2%) |
| Alíquota errada com evidência | 10 (3,9%) | 10 (3,9%) | 12 (4,7%) | 10 (3,9%) |
| Sem resposta válida | 67 | 63 | 53 | 53 |

| Comparação | Certas (IC de 95%) | Erradas (IC de 95%) |
|---|---|---|
| Ajustado menos base, nível 2 | +1,6 ponto (-3,1 a +6,2) | 0,0 ponto (0,0 a 0,0) |
| Ajustado menos base, nível 4 | +0,8 ponto (0,0 a +2,0) | -0,8 ponto (-2,4 a 0,0) |
| Base no nível 4 menos base no nível 2 | +4,7 pontos (+1,6 a +8,5) | +0,8 ponto (0,0 a +2,4) |
| Ajustado no nível 2 menos base no nível 4 | -3,1 pontos (-6,7 a 0,0) | -0,8 ponto (-2,4 a 0,0) |

- **O harness rendeu mais que o treino.** Subir do nível 2 para o 4 dá 12 acertos sem treinar nada; o ajuste dá 4 no nível 2 e 2 no nível 4. O ajustado no nível 2 não alcança o base no nível 4.
- **Os dois corrigem quase os mesmos casos.** Dos 8 pares que o ajuste ganha no nível 2, o base recupera 7 no nível 4. Em 4 deles a alíquota já estava certa e o que faltava era copiar bem a evidência.
- **Onde o treino não chega.** As maiores perdas são lei sem a alíquota certa (40 pares) e alíquota fora dos candidatos (17 a 19). As duas são de coleta e de busca, e foi nelas que a equipe de agentes ganhou.
- **Por que ficou de fora.** No nível 2 perde 4 pares de Salvador. No nível 4 não perde nenhum do gabarito, mas fora dele erra Campinas 10.05 e deixa de responder São Paulo 10.05, que o base acerta.

Por situação da conciliação, o ganho fica onde lei e cadastro não divergem, como era de esperar de rótulos filtrados pela concordância entre os dois:

| Lei e cadastro | Pares | Base, nível 2 | Ajustado, nível 2 | Base, nível 4 | Ajustado, nível 4 |
|---|---|---|---|---|---|
| Sem divergência apontada (gabarito do cadastro) | 234 | 165 certos, 4 errados | 169 e 4 | 177 e 6 | 179 e 4 |
| Divergem (gabarito conferido na lei) | 20 | 12 e 6 | 12 e 6 | 12 e 6 | 12 e 6 |

### GRPO: por que ficou de fora

O GRPO sorteia várias respostas para o mesmo pedido e aprende comparando as que tiram nota alta com as que tiram nota baixa. Antes de treinar, `scripts/variar_respostas.py` mediu em quantos pedidos de treino as notas diferem, com 4 respostas para cada um de 300 pedidos, no Bonsai ajustado por LoRA. Deram notas diferentes 17 pedidos. Projetado para os 1.222 pedidos de treino, são cerca de 7%.

Na alíquota condicionada, onde o modelo mais erra, em cerca de um terço dos pedidos as 4 respostas saem erradas, e não há uma certa para comparar. Com cerca de 4 horas e meia de GPU por passada, em estimativa, o treino ficou de fora (D-39 do SPEC). É uma medida de viabilidade: o GRPO não foi rodado, e o ganho que ele daria não é conhecido.

## Equipe de agentes

O agente único lê os trechos que a busca lhe entrega. A equipe divide o trabalho entre cinco agentes e um orquestrador, todos pedidos separados ao mesmo Bonsai 27B, cada um com instruções e contexto próprios. O código executa as ferramentas e decide o que entra.

| Agente | O que faz | O que se mediu |
|---|---|---|
| Alíquotas | Lê os trechos e responde a alíquota de cada par | 177 de 254 pares certos, 10 errados |
| Tabela | Lê a tabela anexa com códigos próprios da prefeitura | +20 certos, 19 em Aracaju, nenhum erro novo |
| Exceções | Relê o artigo e tira a alíquota que só vale sob condição | -4 errados, todos de Vitória; não mexeu em nenhuma das 1.224 certas do treino |
| Investigador | Procura a lei em sites de órgão público | 4 de 23 leis conhecidas na prova da fonte escondida; achou a de Goiânia, que faltava |
| Metadados | Diz que lei é, de quem é e se está em vigor | Recusou 30 de 30 leis de outra cidade e 21 de 22 que só alteram outra; aceitou 24 das 28 que o projeto já tinha |

Contra o agente único, nos mesmos 254 pares, os dois no nível 2 e com a conferência daquele momento:

| | Agente único | Equipe | Diferença (IC de 95%) |
|---|---|---|---|
| Certos com evidência | 177 (69,7%) | 197 (77,6%) | +7,9 pontos (0,0 a +23,2) |
| Errados com evidência | 10 | 6 | -1,6 ponto (-4,7 a 0,0) |
| Sem resposta válida | 67 | 51 | -16 |

O intervalo reamostra municípios, e não pares, e por isso é largo: quase todo o ganho vem de uma cidade.

**E com o harness completo?** A equipe rodou também com o agente de alíquotas no nível 4, com votação entre 3 amostras e refinamento. Na primeira medida ela acertou mais e errou mais, o que não fazia sentido, e a causa estava na conferência:

| 254 pares | Certos | Errados | Precisão | Recall |
|---|---|---|---|---|
| Nível 2, conferência anterior | 197 | 6 | 97,0% | 77,6% |
| Nível 4, conferência anterior | 206 | 8 | 96,3% | 81,1% |
| Nível 2, conferência corrigida | 197 | 3 | 98,5% | 77,6% |
| Nível 4, conferência corrigida | 207 | 3 | 98,6% | 81,5% |

Os níveis 3 e 4 sorteiam três respostas e ficam com a que passa na conferência. Se a conferência tem uma brecha, três sorteios a encontram mais vezes que um. Havia duas: ela aceitava a regra geral ("5% para os demais serviços") mesmo quando outro inciso do mesmo artigo dava alíquota própria ao item, e aceitava o número de um parágrafo (`§ 5°`) como se fosse a alíquota. Fechá-las tirou 3 dos 6 erros da equipe em uso, sem recusar nenhuma das 1.222 alíquotas certas do treino.

Com a correção, o nível 4 ganha 10 pares (+3,9 pontos, IC de 95%: +0,8 a +7,8) e não acrescenta erro no gabarito. Fora dele há um erro novo, Manaus 7.02, numa lei que ainda usa a lista antiga de serviços. A equipe passou a usar o nível 4, e o Orquestrador, rodado de ponta a ponta com o Bonsai nos 30 municípios, deu a mesma alíquota dos agentes rodados um a um em todos os 600 pares. **A lição: amostrar mais só vale o quanto vale o verificador.**

**O modelo deve decidir a ordem do trabalho?** Aqui, não. Partindo só do nome dos 30 municípios, a ordem fixa em código e o Bonsai decidindo chegaram ao mesmo resultado no gabarito (60 certos, 9 errados). O Bonsai fez 81 buscas contra 35, em cerca de 3h05 contra 1h55. O que rendeu foi outra coisa: passar à busca seguinte o motivo da recusa. Com ele, a equipe saiu de códigos revogados para a lei em vigor em Fortaleza e Porto Velho.

**Partir só do nome ainda rende pouco.** A equipe achou lei em 9 das 30 cidades. As outras publicam a lei atrás de JavaScript, de formulário de busca ou de um robots.txt que proíbe o robô, e a equipe respeita os três.

**Cuidados ao ler os números.** A prova da fonte escondida foi cega. As medidas seguintes nos 30 municípios não foram, porque várias regras nasceram de erros vistos neles; cada regra assim está marcada na fase F8 do SPEC. As conferências no treino usam municípios que não entram no gabarito.

## Limites

- **Gabarito prata.** Ele vem do cadastro nacional, não da leitura da lei. Os 19 pares em DIVERGE foram conferidos na lei a partir da execução 8 (14B nível 2), o que pode favorecer um pouco essa configuração nesses pares.
- **Abstenção correta** ficou sem medida, pelo motivo acima.
- **Um extrato, uma semente.** Todas as células usam a mesma semente (42) e as mesmas fotografias; a variação entre rodadas não foi medida.
- **Tempos aproximados.** As durações vêm do início de cada execução e incluem pausas e retomadas; servem só como ordem de grandeza.

## Como reproduzir

```powershell
.venv\Scripts\agents-iss matriz
.venv\Scripts\agents-iss avaliar
.venv\Scripts\agents-iss avaliar --comparar 13 8
.venv\Scripts\python scripts\recusadas.py 12,15
.venv\Scripts\python scripts\perdas.py 19 perdas19.json
.venv\Scripts\agents-iss reconferir
.venv\Scripts\agents-iss avaliar --comparar 13 22
```

O eixo de treino, com o llama-swap sem modelos na GPU (`$b` é o banco com as execuções do agente único, e N os números delas):

```powershell
.venv\Scripts\python scripts\ponta_bonsai.py t30-n2.json --adaptador agents-iss-bonsai-27b-lora.gguf --nivel 2 --banco $b --execucao N
.venv\Scripts\python scripts\ponta_bonsai.py t30-n4.json --adaptador agents-iss-bonsai-27b-lora.gguf --nivel 4 --banco $b --execucao N
```

A equipe de agentes, a partir da execução N do agente de alíquotas:

```powershell
.venv\Scripts\agents-iss equipe orquestrar --modelo bonsai-27b --partir-de N
.venv\Scripts\python scripts\medir_excecoes.py dados\f8exc\treino.json --certas 9999 --erradas 9999
```

Os números das execuções criadas por `reconferir` dependem da ordem em que foram rodadas; os daqui são os do banco deste relatório.

`avaliar` sem `--execucao` pega a execução completa mais nova de cada configuração. `--comparar A B` dá B − A nos mesmos pares.
