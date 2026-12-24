# Modos de falha

Lista escrita antes do código, fase a fase. Cada item tem um teste de ponta a ponta com o mesmo identificador no nome.

## Registro (RF-01)

| ID | Como pode falhar | Comportamento exigido |
|----|------------------|-----------------------|
| R01 | Arquivo do Registro não existe | Para com o nome do arquivo |
| R02 | Arquivo vazio | Para com arquivo e linha |
| R03 | Erro de sintaxe YAML | Para com arquivo e linha |
| R04 | Arquivo que não é UTF-8 | Para com arquivo e linha |
| R05 | Campo obrigatório ausente | Aponta a linha do item e o campo |
| R06 | Campo desconhecido (erro de digitação) | Aponta a linha e o campo |
| R07 | Tipo errado: código IBGE como texto | Aponta a linha e o campo |
| R08 | Subitem sem aspas vira número (10.05) | Aponta a linha e o campo |
| R09 | Código IBGE sem 7 dígitos | Aponta a linha e o campo |
| R10 | UF inexistente | Aponta a linha e o campo |
| R11 | Código de município repetido | Aponta a linha da repetição |
| R12 | Subitem repetido | Aponta a linha da repetição |
| R13 | Chave repetida no mesmo item (o YAML aceitaria calado) | Aponta a linha e a chave |
| R14 | Fonte com URL que não é http ou https | Aponta a linha e o campo |
| R15 | Mesma URL duas vezes no município | Aponta a linha da repetição |
| R16 | Lista vazia | Para com arquivo, linha e campo |
| R17 | Vários erros | Todos aparecem de uma vez |
| R18 | Fonte desativada sem dizer por quê | Aponta a linha e o campo motivo |

## Conferência no IBGE (RF-02)

| ID | Como pode falhar | Comportamento exigido |
|----|------------------|-----------------------|
| I01 | Código que não existe | Falha com código e linha |
| I02 | Nome divergente | Falha mostrando os dois nomes |
| I03 | UF divergente | Falha mostrando as duas UFs |
| I04 | API fora do ar ou com erro | Falha; nunca declara o Registro conferido |
| I05 | API responde algo que não é o esperado | Falha com mensagem clara |
| I06 | Um só município: a API devolve objeto em vez de lista | Valida normalmente |

## Banco

| ID | Como pode falhar | Comportamento exigido |
|----|------------------|-----------------------|
| B01 | Falta entidade ou campo da seção 6 | O banco tem as dez entidades com os campos |
| B02 | Registro inválido deixa banco pela metade | Nada é criado |
| B03 | Rodar de novo duplica ou apaga dados | Mesmo conteúdo; códigos já preenchidos ficam |
| B04 | Fonte retirada do Registro continua ativa | Fica inativa, sem ser apagada |
| B05 | Município trocado no Registro continua contando nos pares | Sem dados, sai do banco; com dados, é mantido e avisado |
| B06 | Banco de antes da reconferência não tem `execucao.origem_id`, e os comandos falham ou perdem as execuções | Os comandos pedem `agents-iss banco criar`, que acrescenta a coluna e mantém as execuções |
| B07 | Sem índice nos trechos do documento e nos documentos da fonte, cada busca varre todos os trechos do banco (5 s por consulta com 77 mil trechos: 20 min na partida do `extrair` e 5 s a cada par) | O esquema tem os dois índices; `banco criar` os acrescenta num banco antigo sem tocar nos dados; as consultas dos trechos do município e das partes do artigo não varrem a tabela de trechos |

## Comando de status (RF-18)

| ID | Como pode falhar | Comportamento exigido |
|----|------------------|-----------------------|
| S01 | Banco não existe e o comando zera o arquivo | Falha sem tocar no arquivo nem criar banco |
| S02 | Segunda execução altera o arquivo | Arquivo idêntico, sem regravar |
| S03 | Muda algo além de Situação e Valor | Só essas células mudam |
| S04 | Troca o fim de linha (CRLF ou LF) | Preserva |
| S05 | Situação avança sem as anteriores | A esteira é cumulativa |
| S06 | Coleta parcial conta como coletada | Exige trecho em toda fonte ativa |
| S07 | Evidência que não está no trecho conta como válida | Não conta |
| S08 | Decisão "adiar" conta como validada | Vale a última decisão; adiar não valida |
| S09 | Execução incompleta conta na matriz | Só conta com todos os pares |
| S10 | SPEC sem o bloco marcado | Falha sem gravar |
| S11 | Município do SPEC fora do banco | Linha preservada, com aviso |
| S12 | Milhar sem separador | Escreve 1.000 |
| S13 | Painel não mostra a mudança | Teste no navegador confirma antes e depois |
| S14 | A mesma célula conta duas vezes na matriz quando é rodada de novo com outra conferência ou reconferida | Conta células: modelo, quantização, nível de harness e adaptador |

## F1 · Download do extrato (RF-10)

| ID | Como pode falhar | Comportamento exigido |
|----|------------------|-----------------------|
| N01 | O servidor responde com erro (403, 404, 500) | Falha mostrando o código; nada é gravado |
| N02 | O download é cortado no meio | Falha; nada é gravado |
| N03 | Vem uma página HTML com código 200 no lugar do arquivo | Recusa; nada é gravado |
| N04 | Baixar de novo o mesmo conteúdo cria outra cópia | Não cria; fica a primeira data |
| N05 | Conteúdo novo com o mesmo nome apaga a fotografia antiga | As duas ficam |
| N06 | Servidor fora do ar | Falha com mensagem clara |
| N07 | O registro não corresponde ao arquivo | Traz URL, data com fuso, tamanho e SHA-256 do arquivo |
| N08 | URL com nome de arquivo que sai da pasta de destino | Recusa antes de baixar |
| N09 | Um dos dois arquivos falha e leva o outro junto | O que deu certo fica; o comando sai com erro |
| N10 | config/nfse.yaml ausente ou com erro | Falha apontando arquivo, linha e campo |
| N11 | O portal mostra uma página no endereço do arquivo e só o entrega em `/@@download/file` | Aceita o link direto e grava com o nome do arquivo |

## F1 · Leiaute e perfil do extrato (RF-10)

| ID | Como pode falhar | Comportamento exigido |
|----|------------------|-----------------------|
| P01 | Coluna renomeada, nova, ausente ou fora de ordem | Falha mostrando o esperado e o lido; banco intocado |
| P02 | Linha com número de campos errado | Falha com o número da linha |
| P03 | Valor fora do tipo: código, serviço, alíquota ou data | Falha com linha e coluna |
| P04 | ZIP sem o arquivo de texto esperado, ou com dois | Falha |
| P05 | Arquivo que não é UTF-8 | Falha com mensagem clara |
| P06 | Relatório sem colunas, tipos ou contagem por UF | Traz os três e aponta as UFs sem nenhuma linha |
| P07 | Duas extrações no mesmo banco ao mesmo tempo (um `extrair` e uma `matriz`, ou duas matrizes) gravam o mesmo par duas vezes | A segunda falha ao começar, dizendo qual processo está rodando, sem criar execução; a trava é do sistema operacional e some com o processo, então processo morto ou PC desligado não deixa trava presa |

## F1 · Carga de nfse_aliquota (T-08)

| ID | Como pode falhar | Comportamento exigido |
|----|------------------|-----------------------|
| C01 | Recarregar o mesmo extrato duplica linhas | Mesmas linhas |
| C02 | Extrato novo deixa alíquotas antigas | A tabela é substituída |
| C03 | Município que não está no extrato fica sem nada | Ausência registrada em todos os códigos; aparece no resumo |
| C04 | Código sem linha num município presente fica sem nada | Ausência registrada |
| C05 | Período encerrado conta como alíquota atual | Só vale o período que cobre a data do extrato |
| C06 | Período que começa depois da data do extrato conta como atual | Não conta |
| C07 | Linha vigente sem alíquota vira zero | Fica vazia, com a vigência |
| C08 | Duas linhas vigentes com a mesma data de início e alíquotas diferentes | Falha; banco intocado |
| C09 | Vírgula decimal lida errado | 2,5 é 2,5 |
| C10 | Município fora do Registro é carregado | Não é |
| C11 | Código de um subitem cai em outro (1.01, 10.05, 11.02) | Cada código no seu subitem, pela lista oficial |
| C12 | Lista oficial sem um subitem do Registro, ou com outro leiaute | Falha; banco intocado |
| C13 | Código do extrato que a lista oficial não tem | Aviso; não é carregado |
| C14 | Complemento municipal diferente de 000 sobrescreve o código nacional | Aviso; não é carregado |
| C15 | Banco não existe | Falha sem criar |
| C16 | Extrato alterado depois do download | Falha pelo hash |
| C17 | Nenhum extrato baixado | Falha ensinando o comando |
| C18 | Par com só parte dos códigos conta como carregado | Só conta com todos |
| C19 | Banco criado na fase F0 fica com o esquema velho | `banco criar` atualiza sem perder dados |
| C20 | Serviço retirado do Registro fica preso pelos códigos carregados | Sai junto com os códigos |

## F1 · Adaptador da API (RF-11)

| ID | Como pode falhar | Comportamento exigido |
|----|------------------|-----------------------|
| A01 | Sem certificado, o adaptador faz alguma chamada ou o comando falha | Nenhuma chamada; avisa que está desligado e termina bem |
| A02 | Certificado apontado não existe ou não é um certificado | Falha clara, sem nenhuma chamada |
| A03 | Chave cifrada sem senha deixa o comando parado esperando digitação | Falha sem perguntar nada |
| A04 | Com certificado, consulta errada ou resposta mexida | Consulta cada município e código com o certificado; guarda a resposta como veio, com data e hash; não altera nfse_aliquota |
| A05 | O servidor recusa várias consultas seguidas e o comando insiste | Para depois de cinco falhas seguidas |
| A06 | Códigos nacionais ainda não carregados | Falha ensinando o comando |
| A07 | Senha ou chave aparece na saída ou nos arquivos gravados | Nunca aparece |

## F2 · Coletor (RF-03, RF-04)

| ID | Como pode falhar | Comportamento exigido |
|----|------------------|-----------------------|
| K01 | robots.txt proíbe a URL | Não é pedida; a pendência diz robots |
| K02 | robots.txt responde erro do servidor ou não responde | Nada é pedido ao domínio |
| K03 | robots.txt ausente, recusado (4xx) ou uma página no lugar | A coleta segue (RFC 9309) |
| K04 | Dois pedidos ao mesmo domínio sem o intervalo, contando robots e redirecionamentos | O intervalo vale para todos |
| K05 | Crawl-delay do robots maior que o configurado é ignorado | Vale o maior |
| K06 | Redirecionamento leva a caminho proibido | Não é pedido |
| K07 | Redirecionamento em laço | Para e registra a pendência |
| K08 | Recoletar sem mudança cria documento novo | Não cria |
| K09 | Fonte já fotografada é pedida de novo | Só com --atualizar |
| K10 | Conteúdo novo apaga a fotografia antiga | As duas ficam, cada uma com sua linha |
| K11 | Fotografia apagada ou alterada no disco passa despercebida | Apagada é baixada de novo; alterada é acusada e não é sobrescrita |
| K12 | Erro HTTP grava algo ou derruba as outras fontes | Nada gravado, pendência com o código, as outras seguem, saída com erro |
| K13 | Download cortado vira fotografia | Nada gravado |
| K14 | Página de erro com código 200 no lugar do PDF ou DOC | Recusa; DOC salvo pelo Word como página é aceito |
| K15 | Servidor declara o tipo errado | O tipo vem do conteúdo |
| K16 | Resposta vazia ou de tipo não suportado | Recusa |
| K17 | Arquivo sem fim enche o disco | Interrompe no limite configurado |
| K18 | Certificado inválido | Pendência; a verificação nunca é desligada |
| K19 | Fonte inativa é pedida | Não é |
| K20 | Pendência velha continua depois do sucesso, ou some ao recriar o banco | Sucesso limpa; recriar o banco preserva |
| K21 | Pedido sem identificação | Todo pedido leva o agente do projeto |
| K22 | config/coleta.yaml ausente, errado ou com intervalo zero | Falha apontando arquivo e campo, sem pedir nada |
| K23 | Banco não existe | Falha sem criar |
| K24 | Filtro por um município que não está no banco | Falha sem pedir nada |
| K25 | Banco criado antes da F2 | Pede `banco criar`, que atualiza sem perder dados |
| K26 | Servidor que não responde trava a coleta | Tempo limite e pendência |
| K27 | O servidor fecha a conexão ociosa durante o intervalo e o pedido seguinte falha | Cada pedido abre a sua conexão |

## F2 · Normalizador (RF-05, RF-06)

| ID | Como pode falhar | Comportamento exigido |
|----|------------------|-----------------------|
| T01 | Uma forma de escrever o artigo não é reconhecida | Rótulo `art. N`; o que vem antes do primeiro é `preâmbulo` |
| T02 | Parágrafos, incisos e alíneas se soltam do artigo | Ficam no trecho do artigo |
| T03 | Item da lista de serviços sem rótulo próprio, ou número comum vira item | Um trecho `item N.NN` cada; depois dele o artigo continua |
| T04 | Linha de tabela perde rótulo ou cabeçalho; tabela de diagramação esconde artigos | `tabela N, linha M` com o cabeçalho |
| T05 | Referência a artigo ou citação entre aspas abre artigo novo | Não abre |
| T06 | Texto riscado (revogado) vai para os trechos | Fica de fora |
| T07 | Redação anterior entra como texto vigente | Fica de fora |
| T08 | Acentos quebrados por causa da codificação | Texto correto |
| T09 | Menu, script ou rodapé do site entram nos trechos | Só o conteúdo |
| T10 | Formatação ou caractere invisível impede a evidência literal de conferir | Texto limpo |
| T11 | Linha quebrada pelo PDF parte a frase, ou dois artigos ficam juntos | Frase unida e artigos separados |
| T12 | Cabeçalho de página repetido entra no meio dos artigos | Removido; `(Revogado)` fica |
| T13 | Artigo longo vira um trecho que não cabe no modelo | Partes de até 3.000 caracteres com o mesmo rótulo, sem perder texto |
| T14 | PDF digitalizado segue para a extração | Pendência de OCR, sem trechos, no relatório (RF-06) |
| T15 | Documento sem artigo, item nem tabela conta como coletado | Pendência |
| T16 | Um documento que não abre derruba os outros | Pendência nele; os outros seguem |
| T17 | Rodar de novo duplica trechos ou apaga os citados por achados | Não duplica; --refazer preserva os citados |
| T18 | Fotografia alterada ou apagada é normalizada | Recusa, com pendência e saída com erro |
| T19 | A posição no documento se perde | `ordem` segue o documento |
| T20 | Trechos saem de uma fotografia antiga | Só a mais nova de cada fonte |
| T21 | Documento é enviado a um serviço de OCR na nuvem | Nunca |
| T22 | Banco não existe | Falha sem criar |
| T23 | Artigo colado num título ou numa frase cortada do PDF, sem pontuação antes, fica dentro do anterior | Separado quando o texto dele começa com maiúscula; referência continua sem separar |
| T24 | Nota entre traços com a redação antiga (modelo de Salvador) entra como texto vigente | Fica de fora; o texto entre duas notas permanece, e nota sem traço de fecho acaba no artigo seguinte ao vigente |
| T25 | Fim de frase que o PDF marca como título vai para o trecho seguinte | Fica no trecho em que está |
| T26 | Item da lista de serviços no meio da linha fica dentro do anterior | Separado depois de fim de frase |
| T27 | Título de tabela ou texto solto depois dela recebe o rótulo do último artigo | `anexo` ou `após tabela N`; parágrafo, inciso e alínea seguem no artigo |
| T28 | Inciso, parágrafo ou alínea que o PDF marca como título vai para o artigo seguinte | Fica no artigo em que está |
| T29 | Subitem da lista de serviços com um só dígito depois do ponto fica dentro do item | Separado quando seguido de "Serviços" |
| T30 | Documento que é só um anexo sai como `preâmbulo` | Primeira linha "ANEXO N" abre `anexo`; citar anexo na abertura não muda |
| T31 | Lista de linhas curtas depois de um título é engolida pelo cabeçalho do trecho seguinte | No máximo 6 linhas de subtítulo; o resto vira trecho da seção |
| T32 | Documento baixado com texto montado para isso (colchetes, `<>` ou barras repetidas) trava a conversão por retrocesso exponencial da expressão regular | A conversão termina em tempo proporcional ao texto |
| T33 | Tabela de alíquotas com uma ou outra nota longa numa célula (Cuiabá, Salvador) é lida como texto corrido, e as linhas perdem o código e a alíquota ao lado | Continua tabela, com `tabela N, linha M`, enquanto as células longas forem menos da metade das linhas de dados; com metade ou mais, é diagramação e vira texto |
| T34 | Tabela que o PDF parte na virada da página vira outra tabela, sem cabeçalho, e as linhas da continuação (a regra geral de Salvador) perdem a unidade das colunas | Tabela logo depois de outra, com o mesmo número de colunas e sem cabeçalho próprio, continua a anterior: mesma numeração e o mesmo cabeçalho. Com texto no meio, ou com outro número de colunas, é outra tabela |
| T35 | Cabeçalho em duas linhas (a segunda diz `% sobre o preço do serviço`) vira linha de dados, e as linhas seguintes ficam sem a unidade | As linhas do começo da tabela em que nenhuma célula começa por número (um ano no meio do texto, como `BASE DE CÁLCULO 2026`, não conta), até três, formam o cabeçalho, com uma linha de dados ao menos |
| T36 | Linha de tabela longa (com as notas ao lado) é dividida pelo limite de tamanho e os pedaços ficam sem o cabeçalho, ou o cabeçalho fica sozinho num pedaço | Cada pedaço da linha leva o cabeçalho e cabe no limite (T13) |
| T37 | A conversão do PDF troca os títulos das colunas (Salvador: `ALÍQUOTA` em cima dos códigos e `CÓDIGO` em cima das alíquotas), e o modelo lê o código 28.0 como alíquota de 28% | Os dois títulos são destrocados só quando a tabela comprova a troca: o `%` do cabeçalho está na coluna `CÓDIGO` e não na `ALÍQUOTA`, e a coluna `ALÍQUOTA` traz códigos (`28.0`, `21.01`) que quase não se repetem. Sem essas provas, o cabeçalho fica como veio |
| T38 | A linha de um grupo (`21.01 Programação, 2`) fica sem a linha que abre o grupo e diz a condição (`21.0 Serviços de Informática, no âmbito do programa RENOVA CENTRO`), e o modelo toma o benefício por alíquota do subitem | A linha `N.M` leva, acima dela, a linha `N.0` da mesma tabela que abriu o grupo, se as linhas vieram em seguida; a linha de outro grupo, e a linha `N.0` de mais de 600 caracteres, não |

## F2 · OCR local (RF-06)

O RapidOCR lê; o Tesseract confere. Só páginas sem camada de texto passam pelo OCR, na CPU.

| ID | Como pode falhar | Comportamento exigido |
|----|------------------|-----------------------|
| O01 | PDF só de imagem continua pendente, ou os trechos não dizem que vieram de OCR | Trechos rotulados, cada um com as páginas lidas por OCR |
| O02 | PDF com páginas de texto e de imagem perde a ordem ou uma das partes | Texto e OCR na ordem das páginas; trechos da camada de texto sem página de OCR |
| O03 | Página em duas colunas mistura as colunas na mesma linha, inclusive quando um cabeçalho de diário atravessa o vão entre elas | Coluna da esquerda inteira antes da direita |
| O04 | Linha de tabela de alíquotas se parte ou junta o número de outra linha | Item e alíquota na mesma linha |
| O05 | Página que o RapidOCR leu mal (cobre bem menos texto que o Tesseract, ou confiança baixa) vira trecho | Pendência de revisão citando a página; as outras páginas viram trechos; o município não conta como coletado |
| O06 | Página em branco vira pendência ou trecho vazio | Nenhum dos dois; documento só com páginas em branco continua pendente de OCR |
| O07 | Tesseract ou dados do português ausentes derrubam a normalização, ou o RapidOCR segue sem conferência | Pendência "OCR local indisponível", com o motivo; os outros documentos seguem |
| O08 | Documento com pendência de OCR não é tentado de novo | Tentado a cada execução |
| O09 | Página digitalizada torta junta linhas vizinhas da tabela | Endireitada antes da leitura; linhas preservadas |
| O10 | A confiança de cada página se perde | Cada página lida por OCR fica no banco com confiança, cobertura e situação |
| O11 | config/ocr.yaml errado faz o OCR rodar com valores inválidos | Falha apontando arquivo e campo |
| O12 | O mesmo arquivo, já lido por OCR em outra fonte ou coleta, passa de novo pelo OCR, a uns 9 segundos por página | Os trechos, as páginas e a pendência da primeira leitura são copiados; com `--refazer`, lê de novo |

## F2 · Relatório de cobertura

| ID | Como pode falhar | Comportamento exigido |
|----|------------------|-----------------------|
| V01 | Município pendente aparece sem o motivo | Todos os municípios, cada pendência com o motivo |
| V02 | Município com uma fonte pendente aparece como coletado | Coletado só com trechos em todas as fontes ativas |
| V03 | Fonte ainda não coletada some do relatório | Aparece como não coletada |
| V04 | `status` e relatório discordam quando a fotografia nova não gera trechos | Os dois olham a fotografia mais nova |

## F3 · Índice de busca (RF-07)

Busca lexical (FTS5, BM25) e vetorial (Qwen3-Embedding) nos trechos do município, fundidas por RRF e reordenadas pelo reranker, como no projeto de Graph RAG. Os modelos rodam no llama-swap; nos testes, um servidor falso no lugar dele.

| ID | Como pode falhar | Comportamento exigido |
|----|------------------|-----------------------|
| I01 | Trecho de outro município, de fonte inativa ou de fotografia antiga aparece entre os candidatos | Só trechos do documento mais recente de cada fonte ativa do município |
| I02 | Tabela que cita o subitem só pelo número (`1.05`, `01.05`) e não pela descrição fica fora dos candidatos | A via lexical procura o número do subitem como expressão; o trecho aparece entre os 5 |
| I03 | Descrição com aspas, hífen, parênteses ou palavra reservada do FTS5 (`AND`, `OR`, `NOT`, `NEAR`) quebra a consulta | Termos escapados; a busca roda |
| I04 | Trecho sem vetor (indexação não rodou ou parou no meio) some da via vetorial em silêncio | A busca recusa com mensagem que manda indexar; a indexação retoma de onde parou |
| I05 | Vetores de outro modelo ou de outra dimensão se misturam no índice | O índice guarda modelo e dimensão; vetor com dimensão errada interrompe a indexação; trocar de modelo pede `--refazer` |
| I06 | Trecho refeito pela normalização fica com vetor ou texto antigo no índice | Índice lexical e vetores acompanham inclusão, troca e remoção de trechos |
| I07 | Servidor de embeddings ou reranker fora do ar, ou com erro HTTP, devolve candidatos sem reordenar | Falha com mensagem que nomeia o modelo e o erro; nada é gravado |
| I08 | Reranker devolve índice repetido, fora da faixa ou faltando, e o candidato errado é escolhido | Resposta conferida; resposta incoerente é erro |
| I09 | Mesma consulta devolve outra ordem em empate | Desempate pelo id do trecho |
| I10 | Município sem trechos derruba a busca | Lista vazia |
| I11 | Artigo longo partido em vários trechos: só a parte mais parecida com o subitem vira candidata, e a alíquota está na parte seguinte | As outras partes do mesmo artigo (mesmo documento e rótulo, em ordem contígua, até três de cada lado) entram junto da parte escolhida, na ordem do documento; um rótulo igual fora da sequência não entra |
| I12 | A regra geral (`demais serviços`, `demais atividades`) nunca chega aos candidatos, porque não se parece com a descrição do subitem | O trecho de regra geral com a melhor nota do reranker entra como candidato a mais, depois dos outros, sem repetir um que já esteja lá |
| I13 | O artigo que fixa as alíquotas do ISS remetendo à lista anexa (`a alíquota ... dos serviços constantes na lista do Anexo II ... é de: I – 2% ...`) nunca chega aos candidatos, porque não diz `demais serviços` nem cita o subitem (D-31: Vitória, art. 25; Palmas, art. 57) | O artigo de alíquota com a melhor nota do reranker entra como candidato a mais, com as outras partes dele (I11), depois dos outros e da regra geral, se nenhum artigo de alíquota já estiver lá |
| I14 | Artigo de alíquota de outro tributo (IPTU, ITBI, contribuição de iluminação ou de melhoria) que cita um anexo entra como se fosse do ISS | Não conta como artigo de alíquota o trecho que fala de valor venal, imóvel predial ou territorial, transmissão, ITBI, IPTU, iluminação ou contribuição de melhoria |
| I15 | Artigo que só cita a lista anexa sem fixar alíquota (definição da lista, local da incidência, responsável) entra e ocupa o contexto | Só conta o trecho que diz `alíquota`, cita um anexo e traz um percentual ou cita uma tabela |
| I16 | Município com vários artigos de alíquota (Salvador tem cinco) enche o pedido com todos | Entra um só, o de melhor nota; empate pelo id do trecho |
| I17 | O artigo a mais desvia a resposta de um par que já saía certo: a alíquota especial de um inciso (2% do transporte coletivo) vai para outro subitem | Medido de ponta a ponta antes de adotar: nos 600 pares, com o Bonsai no nível 2, nenhum par que conferia com o gabarito ou com o extrato da NFS-e deixa de conferir |
| I18 | O artigo a mais estoura o contexto do modelo | Ele vai no fim da lista, que é por onde o extrator corta quando o pedido não cabe (pedido maior que o contexto); o par não falha por causa dele |
| I19 | O llama-swap perde a conexão com um modelo e responde 502 uma vez, e uma rodada de uma hora cai (22/12/2026) | O 502 é tentado de novo, até 3 vezes no total; se continua, vale como servidor fora do ar |

## F3 · Agente extrator (RF-08, RF-09, RNF-04)

| ID | Como pode falhar | Comportamento exigido |
|----|------------------|-----------------------|
| A01 | Pedido vai ao modelo sem a gramática e ele responde em texto livre | Todo pedido leva o esquema da seção 6 em `response_format`, com temperatura e semente fixas e o raciocínio do Qwen3 desligado |
| A02 | Resposta fora do esquema (JSON inválido ou cortado, campo faltando, campo a mais, tipo errado, confiança fora da lista, alíquota acima de 100) vira achado | Achado `fora do esquema`, sem alíquota, com a resposta bruta guardada e contado no resumo |
| A03 | Evidência que não está no trecho citado é aceita | Achado `sem evidência` (RF-09); a alíquota proposta fica guardada só para a revisão |
| A04 | Evidência copiada com outra quebra de linha ou espaço duplo é recusada; ou diferença de número passa | Espaços são normalizados e a evidência é gravada como está no trecho; diferença de número recusa sempre. As outras diferenças toleradas estão em A29 a A31 |
| A05 | Trecho citado não estava entre os candidatos do par (inventado ou de outro município) | `sem evidência`, a menos que a evidência esteja num candidato enviado (A32) |
| A06 | Resposta contraditória: encontrou sem alíquota ou sem evidência, ou não encontrou com alíquota | `sem evidência` |
| A07 | Evidência curta demais (como `5%`) confere com qualquer trecho | Evidência com menos de 20 caracteres é recusada |
| A08 | Evidência literal que não contém a alíquota respondida (como 0,05 para 5%) | `sem evidência`; vale o número com vírgula ou ponto e por extenso de dois a cinco por cento |
| A09 | Par sem trechos candidatos chama o modelo e ele inventa | Achado `sem trechos`, sem chamar o modelo |
| A10 | Servidor do modelo fora do ar, com erro HTTP ou sem resposta no tempo limite grava achado vazio | A execução para com mensagem; os pares já feitos ficam gravados |
| A11 | Execução interrompida perde tudo ou refaz o que já fez | Cada par é gravado ao terminar; `--continuar` retoma a mesma execução só com os pares que faltam |
| A12 | Pedido maior que o contexto do modelo derruba a execução | Tenta de novo com menos candidatos, até um; depois, `fora do esquema` com o erro guardado |
| A13 | Execução sem modelo, quantização, técnicas ou versão do SPEC | Linha em `execucao` antes do primeiro par, com os valores de config/modelos.yaml e do SPEC.md |
| A14 | Modelo pedido não existe em config/modelos.yaml, ou o arquivo está errado | Falha antes de criar a execução, apontando arquivo e campo |
| A15 | Achados de execuções diferentes se misturam | Cada achado aponta a sua execução; o resumo conta só a dela |
| A16 | O modelo cita o trecho como aparece no pedido, `[123]`, `trecho 123` ou `[123] art. 16`, e o achado é recusado por trecho fora dos candidatos | Aceita o número com colchetes, espaços, a palavra trecho em volta ou o rótulo daquele candidato depois; qualquer outro texto não vale como número de trecho, e a evidência é procurada nos candidatos enviados (A32) |
| A17 | A lei fixa a alíquota pelo item (`subitens do item 1`) ou pela regra geral (`demais serviços`), sem citar o subitem, e o achado é recusado | Vale como evidência a frase literal do trecho que fixa a alíquota, mesmo sem o número do subitem; o pedido explica os três jeitos e a ordem de preferência |
| A18 | A evidência é literal, mas está em outra parte do mesmo pedido (a parte vizinha do artigo), e o achado é recusado ou fica apontando para o trecho errado | Se a evidência não está no trecho citado mas está, literal, em outro candidato enviado, o achado vale e aponta para o primeiro candidato que a contém; se não está em nenhum, `sem evidência` |
| A19 | O modelo entra em repetição num campo de texto livre até o limite de tokens, e o JSON sai cortado | O esquema limita o tamanho de `base_legal` (300), `evidencia` (1.500) e `observacao` (300), e a gramática não deixa passar disso; resposta acima do limite é `fora do esquema` |
| A20 | Valor fixo (ISS anual do autônomo em UFM, UFIR ou reais) passa como alíquota, porque o número está na evidência | Número seguido de `%` ou `por cento` sempre vale; número solto só vale se a evidência não fala em unidade fiscal, reais ou valor por ano ou mês |
| A21 | Número de subitem, item ou artigo (`2.01`, `itens 4 e 5`, `art. 3`) passa como a alíquota | Número solto não vale quando é código com ponto (`2.01`) ou vem depois de item, subitem, artigo, lei, inciso, nº, `e` ou vírgula; com `%` ou `por cento` vale |
| A22 | O piso de 2% (`a alíquota mínima é de 2%`, `alíquota de ISS mínima de dois por cento`, `não poderá ser inferior a 2%`) passa como a alíquota do serviço | Evidência que fixa piso (alíquota mínima, com até três palavras entre as duas, alíquota no mínimo, inferior a) é `sem evidência` |
| A23 | O modelo toma uma alíquota condicionada (a requerimento, com certificado, em certa região, para quem contrata com o município, por programa de incentivo) como a alíquota do subitem, ou erra o item a que o subitem pertence (lê o 14.01 como do item 01) | O pedido diz o item do subitem (`subitem 14.01, do item 14`) e o prompt manda usar a alíquota sem condição e dizer a condicionada em observacao |
| A24 | A evidência enumera subitens ou itens e o subitem pedido não está entre eles, mas a alíquota passa | Evidência com dois ou mais subitens ou com lista de itens só vale se cita o subitem pedido ou o item dele; os que vêm depois de `exceto` ou `salvo` não contam |
| A25 | O nível 0 vai com gramática, ou a resposta em texto livre (com cercas de código ou texto em volta do JSON) não é lida | Nível 0 sem `response_format` e com os campos descritos no pedido; o JSON é tirado do texto; sem JSON, `fora do esquema` |
| A26 | A execução não diz o nível de harness, ou `--continuar` mistura níveis | `tecnicas` começa com `nível N:`; `--continuar` de outro nível falha; nível fora de 0 a 4 é recusado |
| A27 | Nível 3: as amostras saem iguais (sem temperatura ou com a mesma semente), ou a votação conta resposta sem evidência | `amostras` pedidos com a temperatura de amostragem e sementes seguidas; vota só as `com evidência`, por alíquota; empate fica `sem evidência`; o motivo guarda os votos |
| A28 | Nível 4: o refinamento roda sempre, ou não diz ao modelo por que a resposta foi recusada | Só quando o nível 3 não deu evidência válida e alguma amostra deu alíquota: um pedido a mais, com a resposta recusada e o motivo, conferido de novo |
| A29 | O modelo copia o cabeçalho do pedido (`[123] art. 10`, `Trecho [123]:`) ou põe a base legal na frente da citação (`Art. 10, Lei 1.508/2003: '...'`), e a evidência, literal depois disso, é recusada | O cabeçalho do trecho e a base legal com dois-pontos são tirados antes de conferir; a evidência gravada é o texto do trecho |
| A30 | A cópia difere do trecho só em acento, maiúscula, pontuação ou hífen de quebra de linha, e é recusada | Confere sem essas diferenças e grava o pedaço do trecho como está na lei; diferença de número continua recusando |
| A31 | A cópia tem erros pequenos (letra trocada, erro de OCR corrigido, uma palavra a mais ou a menos) e é recusada; ou uma paráfrase, uma referência à lei (`art. 256, da LC 116/2003`) ou uma colagem de pedaços passa | Vale a cópia com pelo menos 40 caracteres, 90% igual a um pedaço do trecho e com os mesmos números, na mesma ordem; grava o pedaço do trecho, e é nele que a alíquota é procurada (A08). O motivo diz a tolerância usada. Abaixo disso, `sem evidência` |
| A32 | O número do trecho citado é inventado ou errado (`Not Found`, outro número), mas a evidência está num candidato enviado, e o achado é recusado | O número citado só indica onde procurar primeiro; a evidência é procurada em todos os candidatos enviados e o achado aponta para o que a contém. Fora dos enviados, `sem evidência` |
| A33 | Execuções com a conferência antiga e a tolerante se misturam na avaliação ou na matriz | `tecnicas` termina com a conferência usada; a matriz não conta como feita a célula com a conferência antiga |
| A34 | O modelo recebe a regra geral com a alíquota (`demais serviços: 5%`) e responde que não encontrou, porque ela não cita o subitem | O trecho que traz a regra geral vai marcado no pedido como `(regra geral)`; o prompt manda usá-la quando nenhum trecho dá alíquota própria ao subitem ou ao item dele, e copiar como evidência a frase da regra geral; `tecnicas` diz que o pedido marca a regra geral |
| A35 | Item da lista com `demais serviços relacionados` na descrição, ou regra geral sem percentual, é tratado como regra geral | Regra geral é só a cláusula (separada por `;`, ponto final ou inciso) que fala em demais serviços, atividades, itens ou subitens e traz um percentual |
| A36 | A evidência copiada identifica o subitem (a descrição dele na lista) mas não traz alíquota, que vem da regra geral, e o achado é recusado | Se a evidência é cópia de um trecho enviado, não traz percentual nenhum, e uma regra geral enviada traz exatamente a alíquota respondida, o achado vale: aponta para a regra geral, grava a cláusula dela como evidência e diz no motivo que a alíquota veio da regra geral e qual trecho o modelo citou. Regra geral com outra alíquota, evidência com outro percentual, que enumera subitens ou itens (sinal de alíquota própria) ou que não é cópia continuam recusadas |
| A37 | Reconferir uma execução já reconferida com uma conferência anterior mistura as conferências nas técnicas | `tecnicas` termina com a conferência usada; a reconferência troca a conferência anterior pela atual e parte das respostas da execução original |
| A38 | Regra geral em linha de tabela, com a alíquota sem `%` (`28.0 \| Demais serviços \| 5`) e o `%` só no cabeçalho da coluna, não é reconhecida: não vai marcada no pedido, não serve de fonte na evidência em duas partes, e o funil conta o par como lei sem a alíquota | Na linha de tabela, a célula que fala em demais serviços seguida de uma célula que começa por um número, numa coluna cujo cabeçalho tem `%`, é regra geral; a cláusula é o texto da linha da célula dos demais serviços até esse número. Número em coluna sem `%` no cabeçalho (UFIR, R$) não é |
| A39 | O modelo (Qwen 4) dá alíquota e evidência certas e deixa `trecho_id` nulo, e a resposta é recusada como contraditória | O número nulo vale como número errado (A32): a evidência é procurada em todos os candidatos enviados; se não está em nenhum, `sem evidência` |
| A40 | A cópia omite um pedaço do artigo com `[...]` (o caput e o inciso da alíquota) e é recusada; ou pedaços de trechos diferentes, fora de ordem, curtos ou que não são cópia passam como citação | Vale se cada pedaço tem pelo menos 20 caracteres e é cópia (A29 a A31) do mesmo trecho, na mesma ordem. A evidência gravada é o pedaço que traz a alíquota, e o motivo diz que a cópia omite texto. O piso, a unidade e a lista de subitens são conferidos no conjunto dos pedaços |
| A41 | Os subitens citados depois de `exceto` ou `salvo` contam como lista de subitens, e a evidência em duas partes (A36) é recusada | Só os citados antes de `exceto` ou `salvo` contam como lista |
| A42 | A linha de tabela que só vale num programa de incentivo (`no âmbito do programa RENOVA CENTRO`) é tomada por alíquota do subitem, embora o pedido diga que vale a alíquota sem condição | O trecho vai marcado no pedido como alíquota com condição, que não é a do subitem; o que traz a regra geral não é marcado, mesmo que cite o programa numa nota; `tecnicas` diz que o pedido marca a condição |
| A43 | O modelo entrega a alíquota do programa de incentivo mesmo com o trecho marcado (A42), com cópia literal, e ela passa na conferência | A evidência com alíquota que vem de um trecho marcado como alíquota com condição é recusada, e o motivo diz que ela só vale no programa. A da regra geral, mesmo citando o programa numa nota, continua valendo; e a evidência em duas partes (A36) também |
| A44 | A exceção escrita como `com exceção de` (Salvador: `item 4 [...], com exceção dos subitens 4.22 e 4.23`) não é reconhecida, e os subitens excluídos contam como a lista do trecho, que recusa o subitem pedido | `com exceção de` vale como `exceto` e `salvo` (A41): só os citados antes dela contam como lista |
| A45 | A alíquota que só vale para o contribuinte que cumpre uma condição, escrita em artigo (Vitória, art. 35: `será de 2,5% [...], observadas as seguintes condições: I - será concedida somente aos contribuintes que comprovarem [...] Certificados`), vai ao pedido sem marca e é tomada pela alíquota do subitem no lugar da regra geral | O trecho vai marcado no pedido como alíquota com condição do contribuinte, que não é a do subitem, quando a condição está na mesma frase da alíquota ou a lista de condições começa pela alíquota (`observadas as seguintes condições: I – a alíquota [...]`). Não marca parcelamento de dívida, desconto de multa nem `mediante requerimento` solto, nem o trecho da regra geral; `tecnicas` diz que o pedido marca a condição do contribuinte |
| A46 | O modelo chuta a alíquota e copia uma frase em que o mesmo número é prazo (Salvador, nota 10: 5% com a cópia de `redução da alíquota do ISS para 2% [...] terá vigência por 05 (cinco) anos`), e a conferência aceita o número do prazo como alíquota | Número seguido de dia, mês, ano ou hora, com ou sem o extenso entre parênteses, não conta como a alíquota da evidência; a alíquota que a frase traz com `%` continua valendo, e o número solto da linha de tabela também; `tecnicas` diz isso, para `reconferir` achar as execuções antigas |
| A47 | A alíquota de uma redução que só vale sob condição (Salvador, notas 9 e 10: `redução da alíquota do ISS para 2% [...] prevista no Código 26-C terá vigência por 05 (cinco) anos`; Água Boa: `benefício fiscal consistirá na redução da alíquota [...] para 2,4%` a uma só empresa) é tomada pela alíquota do subitem, com cópia literal | O trecho vai marcado no pedido e a evidência cuja alíquota só está na frase da redução é recusada, com o motivo. A alíquota dada em outra frase do mesmo trecho continua valendo, a redução sem condição (`fica reduzida de 5% para 3%`, ou que só diz quando entra em vigor) também, e o trecho da regra geral não é marcado; `tecnicas` diz que o pedido e a conferência tratam a redução |
| A48 | A evidência que enumera subitens cita o item pedido no singular (Belo Horizonte: `2,5% [...] inseridos no item 1 e nos subitens 7.01, 7.03 [...]`) e é recusada para o 1.01, porque a conferência só entende `itens`, no plural | `item N` conta como citação do item, e o subitem dele passa. Sozinho ele não faz da evidência uma lista: `item 4` não recusa o 1.05 por si só. `item 1.03` cita o subitem, e não o item 1 |
| A49 | A lei escreve o subitem com um dígito depois do ponto (Fortaleza: `subitens 8.1, 11.2, 11.3 [...]`, com 7.1 e 7.10 distintos): a conferência recusa o 11.02, que está na lista, e aceita outro subitem quando todos os códigos da lista são assim | Depois de `subitem` ou `subitens`, `11.2` vale por 11.02 e nunca por 11.20, para achar o subitem e para contar a lista; fora dali o número com uma casa continua não sendo código (`2.5%`); `tecnicas` diz que a conferência lê os dois casos (A48, A49), para `reconferir` achar as execuções antigas |
| A50 | O modelo chuta a alíquota e copia uma frase em que o mesmo número é o do parágrafo (Vitória, 15.01: 5% com a cópia de `§ 5° No caso dos serviços prestados pelas administradoras de cartão`; Goiânia, 7.02: 2% com `§ 2º Na prestação de serviços`), e a conferência aceita | O número logo depois de `§`, `§§`, `parágrafo` ou `par.` não conta como a alíquota da evidência; a alíquota que a frase traz com `%` ou por extenso continua valendo; `tecnicas` diz isso, para `reconferir` achar as execuções antigas |
| A51 | O modelo entrega a regra geral (`5% para os demais serviços`) a um subitem que outro inciso do mesmo trecho lista com alíquota própria (Florianópolis, art. 256: `dois por cento para os serviços previstos nos itens 01, 04, 12 e 16`), e a conferência aceita, porque só olha a frase citada | A regra geral é recusada quando outra cláusula do trecho dela dá outra alíquota aos `serviços` listados e a lista traz o subitem ou o item dele; o motivo copia a cláusula, que chega ao modelo no refinamento. Não recusa quando a cláusula vale só para parte do serviço (`exclusivamente`, `quando prestados`, `relacionados a`, `atividades de tele-atendimento relacionados nos subitens`), quando o subitem está na exceção dela, nem quando a alíquota é a mesma, nem quando um parágrafo do trecho condiciona a alíquota do contribuinte (Vitória, art. 25, § 1º: `só será aplicada aos contribuintes que não possuam débitos [...] mediante requerimento`), porque aí a regra geral é a que vale sem a condição; `tecnicas` diz isso |

## F4 · Conciliador (RF-12, RN-01, RN-02)

Compara, para cada par, a alíquota que o Agente achou na lei com a do cadastro nacional (`nfse_aliquota`) e põe o par numa das cinco situações da seção 6.

| ID | Como pode falhar | Comportamento exigido |
|----|------------------|-----------------------|
| C01 | Par fica sem situação (município sem linha no extrato, subitem sem achado utilizável) | Todos os pares do Registro recebem situação |
| C02 | Tolerância aplicada errado ou vítima do ponto flutuante (5,00 contra 5,01 diverge; 5,00 contra 5,02 confere) | Diferença de até 0,01 ponto confere; acima diverge |
| C03 | Alíquota da lei fora de 2% a 5% descartada, ou tratada como CONFERE porque o cadastro tem a mesma | FORA_DA_FAIXA, na fila; DIVERGE tem precedência quando o cadastro difere |
| C04 | Subitem com vários códigos nacionais: um código diverge e o par passa como CONFERE | DIVERGE se qualquer código com alíquota difere; `aliquota_nfse` é a mais distante da lei |
| C05 | Código sem alíquota vigente, ou sem linha no extrato, conta como alíquota zero e gera DIVERGE | É ignorado; sem nenhum código com alíquota, AUSENTE_NA_BASE |
| C06 | Achado `sem evidência`, `não encontrou`, `sem trechos` ou `fora do esquema` entra com a alíquota proposta | SEM_EVIDENCIA, sem alíquota da lei, ligado ao achado |
| C07 | Achados de execuções diferentes se misturam, ou uma execução incompleta é conciliada | Usa a execução mais recente com achado em todos os pares, ou a pedida em `--execucao`; execução incompleta é recusada com quantos pares faltam |
| C08 | A amostra de CONFERE muda a cada rodada ou não é de 10% | Amostra fixa, sorteada pelo hash do par: 10% arredondado para cima |
| C09 | Rodar de novo duplica linhas, deixa as de antes ou apaga decisões | A tabela inteira é substituída numa transação; `validacao` fica intacta |
| C10 | Extrato não carregado faz todo par com alíquota virar AUSENTE_NA_BASE | Recusa, mandando rodar `nfse carregar` |
| C11 | `status` não reconhece os municípios conciliados | Município com todos os pares conciliados passa a Conciliado |

## F4 · Gabarito prata (D-27, T-20)

O gabarito que mede o agente na F5. Para cada par de município com lei coletada, vale a alíquota do cadastro nacional quando todos os códigos do subitem têm a mesma; a conferência na lei (`config/gabarito.yaml`) passa por cima do cadastro, e a decisão da tela passa por cima das duas.

| Modo | Falha | O que se espera |
|------|-------|-----------------|
| G01 | `config/gabarito.yaml` com campo faltando, campo a mais, alíquota fora de 0 a 100, par fora do Registro ou par repetido vira gabarito | Falha apontando o arquivo e o campo; a tabela `gabarito` fica como estava |
| G02 | Subitem com códigos nacionais de alíquotas diferentes, ou com código sem alíquota, entra com uma delas | Fica fora, a menos que a conferência dê a alíquota |
| G03 | Par de município sem lei coletada entra pelo cadastro, ou conferência de município sem lei é aceita | Fica fora; conferência de município sem lei coletada é recusada como G01 |
| G04 | A conferência não passa por cima do cadastro, ou a tela não passa por cima da conferência; adiar ou rejeitar na tela muda o gabarito | Tela (confirmar ou corrigir, a última decisão do par) > conferência > cadastro; a origem fica gravada |
| G05 | Par em DIVERGE sem conferência entra no gabarito com a alíquota do cadastro, sem aviso | Fica fora e aparece no resumo como DIVERGE sem conferência |
| G06 | Conferência com alíquota vazia (a alíquota muda dentro do subitem) deixa o par com a do cadastro | O par sai do gabarito; o resumo conta os excluídos na conferência |
| G07 | Rodar de novo duplica pares ou mantém os que deixaram de valer | A tabela é refeita inteira a cada rodada |
| G08 | Sem banco, banco antigo ou extrato não carregado gera gabarito vazio sem explicar | Falha ensinando o comando: `banco criar` ou `nfse carregar` |

## F4 · Tela de validação (RF-13, RF-14, RF-15)

Aplicação local (`agents-iss tela`), servida só em 127.0.0.1. Os testes abrem a tela no Microsoft Edge.

| ID | Como pode falhar | Comportamento exigido |
|----|------------------|-----------------------|
| U01 | Tela aberta antes da conciliação mostra erro ou fila vazia sem explicação | Aviso que manda rodar `agents-iss conciliar` |
| U02 | Fila fora da ordem de prioridade, com CONFERE fora da amostra, ou setas do teclado que não andam | Só pares com prioridade, na ordem prioridade, município, subitem; setas andam na fila |
| U03 | Filtros de município, serviço e situação não combinam entre si | Combinam; sem resultado, a fila diz que não há par |
| U04 | Evidência mostrada sem o entorno, ou texto da lei (baixado da internet) vira HTML na tela | Evidência destacada dentro do trecho; todo texto escapado |
| U05 | Sem link para a fonte ou para a fotografia; ou a rota da fotografia serve arquivo fora de `dados/fotografias` | Links para a URL de origem e para a fotografia; caminho fora da pasta ou documento inexistente dá 404 |
| U06 | Nova decisão sobrescreve a anterior | Cada decisão grava uma linha em `validacao` com data e hora; o histórico do par aparece na tela |
| U07 | Correção sem valor, com valor inválido ou sem base legal é gravada; confirmar par sem alíquota da lei grava vazio | Recusa com mensagem; vírgula decimal aceita; confirmar exige alíquota da lei |
| U08 | Atalho de teclado dispara enquanto se digita a nota | Atalhos só fora dos campos de texto |
| U09 | Decisão para par fora da fila ou inexistente é gravada | 409 para par fora da fila, 404 para par inexistente; nada gravado |
| U10 | Outro site no navegador (ou DNS rebinding) lê a fila ou grava decisões | Escuta só em 127.0.0.1; `Host` diferente ou `Origin` de fora dá 403; decisão só por JSON |
| U11 | Adiar conta como decidido, ou par decidido some da fila | Adiar não conta no progresso; par decidido fica na fila com a última decisão |

## F5 · Métricas (RF-17, T-21)

Mede cada execução completa contra o gabarito prata, com intervalo de confiança por bootstrap. A resposta que conta depende do nível de harness da execução: nos níveis 0 e 1 vale qualquer alíquota que o modelo deu; do nível 2 em diante, só a que passou na conferência da evidência.

| Modo | Falha | O que se espera |
|------|-------|-----------------|
| M01 | Sem gabarito montado, as métricas saem zeradas | Falha ensinando `agents-iss gabarito` |
| M02 | Execução incompleta entra na comparação, ou várias execuções da mesma configuração aparecem como células diferentes | Só execuções com achado nos 600 pares; por padrão, a mais nova de cada configuração (modelo, quantização, técnicas, adaptador); `--execucao` incompleta falha dizendo quantos pares faltam |
| M03 | O nível de harness é ignorado: o nível 1 descarta respostas sem evidência, ou o nível 2 conta respostas sem evidência | Nível lido de `tecnicas`; níveis 0 e 1 entregam toda alíquota respondida; nível 2 em diante, só as `com evidência` |
| M04 | Diferença de ponto flutuante vira erro (2,07 contra 2,08) | Acerto com a tolerância de RN-01 (0,01 ponto) |
| M05 | O intervalo muda a cada rodada ou não contém o valor medido | Bootstrap com semente fixa: a mesma saída sempre; o intervalo contém o valor |
| M06 | Evidência que não está no trecho conta como válida (níveis 0 e 1) | Evidência válida só se aparece literalmente no trecho citado, com diferença só nos espaços |
| M07 | Par fora do gabarito entra no denominador | Acurácia e cobertura dividem pelos pares do gabarito; precisão e evidência válida, pelas respostas entregues nesses pares; recuperação, pelos pares do gabarito em que alguma execução achou o trecho com a alíquota certa |
| M08 | Diferença entre duas execuções sem intervalo, ou com reamostragem não pareada | `--comparar A B` dá B − A em acurácia e cobertura, com bootstrap pareado sobre os mesmos pares |
| M09 | Abstenção correta sai como número sem base: o gabarito prata não diz quais pares não têm alíquota na lei | Sai como não medida, com o motivo |
| M10 | Não se sabe em que etapa um par do gabarito se perde, ou o funil conta como perdido na lei um par que o modelo acertou | O par com a alíquota certa respondida fica em entregue ou recusada na conferência; `avaliar --funil` põe cada um dos outros na primeira etapa em que ele se perde: lei não coletada; lei coletada sem a alíquota certa; alíquota na lei, mas fora dos candidatos; modelo sem alíquota; alíquota errada; alíquota certa recusada na conferência; alíquota certa entregue. As etapas somam os pares do gabarito, e o recall é a última sobre o total |
| M11 | A alíquota parece ter chegado ao modelo porque a recuperação só olha os pares em que alguma execução acertou, ou porque o número aparece em qualquer lugar (5% de retenção, de multa) | O funil procura, no texto dos candidatos de cada par e sem depender de outra execução, uma cláusula que traga a alíquota certa e cite o subitem, o item dele ou a regra geral; o piso (`alíquota mínima`) numa cláusula não esconde a alíquota de outra |
| M12 | O recall agregado esconde município zerado | O funil sai também por município, com o recall de cada um, e conta quantos municípios chegam a 50% |
| M13 | Nos níveis 0 e 1, a alíquota certa sem evidência conta como recusada | Nos níveis 0 e 1 não há etapa de conferência: a alíquota certa respondida conta como entregue (M03) |

## F5 · Reconferência (A29 a A33)

Aplica a conferência atual às respostas já gravadas, sem chamar o modelo. Serve para medir a conferência tolerante nas execuções da matriz sem rodar tudo de novo.

| Modo | Falha | O que se espera |
|------|-------|-----------------|
| E01 | Reconferir chama o modelo ou altera a execução original | Cria uma execução nova, com as mesmas respostas e candidatos, as técnicas da conferência atual e `origem_id` apontando para a original, que fica intacta; nenhum pedido ao modelo |
| E02 | Reconferir os níveis 3 e 4, que guardam só a amostra escolhida, dá um número que parece exato | Recusa a execução de nível 3 ou 4 dizendo que ela precisa rodar de novo (`agents-iss matriz`) |
| E03 | Rodar de novo duplica a reconferência, ou reconfere uma execução que já usa a conferência atual | Pula a execução que já tem reconferida ou que já usa a conferência atual, dizendo qual |
| E04 | Interrompida no meio, deixa execução pela metade | Cada execução é reconferida numa só transação |
| E05 | Respostas sem JSON, fora do esquema, sem trechos ou com erro do servidor mudam de situação | São copiadas como estão; só as respostas lidas passam de novo pela conferência |
| E06 | Sem `--execucao`, não fica claro o que é reconferido | Reconfere as execuções dos níveis 0 a 2 com conferência antiga e diz, para cada uma, a nova e quantos pares mudaram de situação |
| E07 | Reconferir junto com uma extração em curso | Usa a mesma trava de `extrair` e `matriz` (P07) |

## F5 · Pausa e retomada (RNF-03, T-22)

As etapas longas (a extração e a matriz de experimentos, que levam horas) precisam parar quando o dono do PC quer usá-lo ou desligá-lo, e retomar depois sem perder nem duplicar nada.

| Modo | Falha | O que se espera |
|------|-------|-----------------|
| P01 | Não há como pausar sem matar o processo, ou a pausa corta o par no meio | `agents-iss pausar` deixa um pedido ao lado do banco; o `extrair` e a `matriz` terminam e gravam o par em curso, param antes do próximo, saem com 0 e dizem como retomar |
| P02 | Depois da pausa os modelos continuam ocupando a GPU e a RAM, ou uma falha ao descarregar vira erro | A pausa pede ao llama-swap que descarregue os modelos (`/unload`); se ele não responder, é só um aviso |
| P03 | Retomar a matriz refaz células prontas, começa de novo a célula interrompida ou mistura configurações | `agents-iss matriz` pula a célula que já tem execução completa da mesma configuração (modelo e técnicas), continua a incompleta mais nova e cria só as que faltam |
| P04 | Um pedido de pausa antigo faz a próxima rodada parar logo no começo | `extrair` e `matriz` apagam o pedido de pausa ao começar |
| P05 | Interrupção brusca (processo morto, PC desligado) deixa par gravado pela metade ou duplicado na retomada | Cada par é gravado numa transação ao terminar; a retomada refaz só o par que estava em curso |
| P06 | A matriz começa com célula inválida (modelo desconhecido, nível fora de 0 a 4) ou sem células e só falha horas depois | Erro antes de criar qualquer execução |

## F6 · Pesos do Bonsai para o treino (T-47)

O GGUF do Bonsai guarda os pesos girados (`prism.hadamard`): um peso dobrado é `W_f = W·D·H`, com os sinais `D` e a Hadamard normalizada `H` em blocos de 1.024, e o llama.cpp calcula `W·x = W_f·(H·(D·x))`. O delta do LoRA lê a entrada sem giro. A conversão para o formato do Hugging Face mantém os pesos ternários como estão e gira só a entrada do peso base, para o adaptador valer no llama.cpp do mesmo jeito.

| ID | Como pode falhar | Comportamento exigido |
|----|------------------|-----------------------|
| B01 | Giro da entrada na ordem errada (Hadamard antes dos sinais) ou sem normalizar | `W_f` girado com a entrada dá o mesmo que `W·x`, com tolerância de ponto flutuante |
| B02 | Largura de entrada sem vetor de sinais, ou que não é múltipla do bloco | Erro com a largura e o nome do tensor |
| B03 | Embedding desgirado na ordem do giro direto | A linha guardada volta à original pela regra do llama.cpp, `h = s·(H·z)` |
| B04 | Cabeças V da atenção linear deixadas na ordem do llama.cpp (lado a lado) em vez da ordem do Hugging Face (agrupada por cabeça K) | Desfazer a reordenação devolve o tensor original; a volta não é a identidade quando há mais cabeças V que K |
| B05 | `ssm_a` convertido sem desfazer `-exp(A_log)`, ou com valor que não é negativo | `A_log = log(-ssm_a)`; valor zero ou positivo é erro com o nome do tensor |
| B06 | O `+1` das normas desfeito também na norma da atenção linear, ou não desfeito nas outras | Só `linear_attn.norm` fica como está; as outras perdem o `+1` quando a norma do modelo é centrada em zero |
| B07 | `conv1d` com a forma errada ou com os canais Q e K reordenados | Forma `[canais, 1, núcleo]`; só a parte V é reordenada |
| B08 | Tensor do GGUF sem destino no modelo, ou parâmetro do modelo sem origem | Erro com as duas listas antes de carregar qualquer peso |
| B09 | Peso de visão ou de MTP entra no modelo de texto | Fica de fora e é contado no relatório da conversão |
| B10 | O LoRA lê a entrada girada, e o adaptador não vale no llama.cpp | O giro fica num gancho do peso base; base mais LoRA dá `(W + B·A)·x` |

## F6 · Leis de treino pelo SAPL das câmaras (T-24, RF-19)

`agents-iss treino descobrir` sorteia municípios fora dos 30 que têm alíquota vigente no extrato, procura o SAPL da câmara pelo endereço `sapl.<cidade>.<uf>.leg.br`, busca as leis tributárias na API do SAPL e grava `config/treino/municipios.yaml` no mesmo formato do Registro. A coleta, a normalização e o resto seguem pelos comandos de sempre, com `--config config/treino --banco dados/treino.db`.

| ID | Como pode falhar | Comportamento exigido |
|----|------------------|-----------------------|
| L01 | Município dos 30 entra no treino | Nenhum código da seção 10 nem do Registro principal aparece no arquivo gerado (RF-19) |
| L02 | Município sem alíquota vigente no extrato para os serviços vira candidato, e depois não há com que filtrar o rótulo | Só entram municípios com ao menos 10 dos serviços do Registro vigentes no extrato |
| L03 | Nome com acento, espaço, apóstrofo ou hífen vira um endereço que não existe | `Santa Bárbara d'Oeste`/SP vira `sapl.santabarbaradoeste.sp.leg.br`; `Embu-Guaçu`/SP vira `sapl.embuguacu.sp.leg.br` |
| L04 | Endereço sem DNS recebe pedido HTTP | Descartado sem pedido, com o motivo `sem SAPL` |
| L05 | O robots.txt proíbe o coletor ou declara `ai-train=no` e a lei vira exemplo de treino | Município descartado com o motivo; nenhuma busca na API |
| L06 | O `Crawl-delay` do SAPL não é respeitado | Entre dois pedidos ao mesmo SAPL passa ao menos o intervalo que o robots.txt pede |
| L07 | A API responde erro, página HTML ou JSON fora do formato e a descoberta para | Município descartado com o motivo; os outros seguem |
| L08 | Norma sem texto integral ou de outra esfera vira fonte | Só normas municipais com `texto_integral` |
| L09 | Ementa que só contém as letras "iss" (comissão, permissão) vira fonte, ou um município vira dezenas de fontes | Só ementas que citam código tributário, ISS, ISSQN ou imposto sobre serviços; no máximo o código tributário mais recente, as 3 leis do ISS e as 2 alterações do código mais recentes |
| L10 | A lei certa está na segunda página da busca e fica de fora | A busca segue as páginas até o fim, com limite de 5 |
| L11 | Link do texto integral relativo, ou em `http` quando o SAPL responde em `https` | URL absoluta, no esquema e no endereço de onde veio a resposta |
| L12 | Rodar de novo sorteia outros municípios ou pede de novo o que já foi descoberto | Sorteio com semente fixa; o estado fica em `dados/treino/descoberta.json` e o que já tem resultado não é pedido de novo |
| L13 | O arquivo gerado não passa no Registro | O YAML gerado é validado pelo mesmo esquema antes de ser gravado; os outros arquivos de `config/` que a coleta usa são copiados junto |
| L14 | A descoberta passa do alvo e ocupa a cota do SAPL à toa | Para de abrir municípios novos quando o alvo de municípios com fonte é atingido |

## F6 · Rótulos prata e exemplos de abstenção (T-25, RF-19, RF-20)

`agents-iss treino rotular --execucao N` lê os achados de uma execução do Bonsai no nível 4 em `dados/treino.db` e refaz a tabela `exemplo_treino`: os rótulos prata que passam nos três filtros de RF-20 e os exemplos de abstenção montados a partir dos candidatos gravados. Também grava os exemplos em JSONL, no formato de conversa do treino.

| ID | Como pode falhar | Comportamento exigido |
|----|------------------|-----------------------|
| P01 | Execução que não é do nível 4, que não terminou ou que não existe vira fonte de rótulos | Erro com o motivo; a tabela fica como estava |
| P02 | Achado sem evidência conferida no trecho vira prata | Só entra achado `com evidência`, que guarda o texto da própria lei (D-28) |
| P03 | Achado em que as amostras não concordam vira prata: empate, alíquotas diferentes entre as amostras válidas, só uma amostra válida, ou resposta que só veio do refinamento | Só entra o achado cujo placar tem uma só alíquota e ao menos 2 votos |
| P04 | A alíquota não bate com o extrato, ou o subitem tem códigos nacionais com alíquotas diferentes, ou falta código no extrato | Só entra quando todos os códigos nacionais do subitem têm a mesma alíquota vigente no extrato e ela é a do achado, com a tolerância de RN-01 (0,01 ponto percentual) |
| P05 | A resposta do exemplo traz a evidência como o modelo escreveu (com cabeçalho, acento trocado) | A evidência da resposta é a gravada no achado, que é o texto da lei; o trecho citado é o do achado |
| P06 | O pedido do exemplo não é o que o modelo viu | O pedido é remontado com as mesmas mensagens do extrator, o nome do município e os candidatos gravados no achado, na ordem |
| P07 | Exemplo de abstenção com um candidato que dá alíquota: percentual, a palavra alíquota, regra geral ou o número do subitem | Candidato assim sai; o exemplo só é montado com ao menos 2 candidatos que sobram |
| P08 | A abstenção domina o conjunto, ou muda a cada rodada | No máximo 1 negativo para cada 4 prata, sorteados com semente fixa; o mesmo par nunca é prata e negativo |
| P09 | A resposta de abstenção foge do esquema do extrator | `encontrou` false, alíquota, evidência e trecho nulos; passa em `fora_do_esquema` |
| P10 | Município dos 30 vira exemplo | Erro antes de gravar, com os códigos (RF-19) |
| P11 | Rodar de novo duplica exemplos | A tabela é refeita inteira numa transação; o JSONL é reescrito |
| P12 | Cada exemplo não diz por que entrou | `filtros` guarda, em JSON, o placar, a alíquota do extrato e os códigos conferidos (prata) ou os candidatos removidos (negativo) |

## F6 · Ajuste do reranker (T-27, RF-21)

`agents-iss treino grupos` guarda, para cada par, o grupo de trechos que a busca manda ao reranker, as notas dele e quais trechos trazem a alíquota certa. O mesmo comando serve aos municípios de treino (alíquota do extrato) e aos 30 (gabarito, só para medir), e `agents-iss treino comparar-reranker` compara dois rerankers na recuperação nos 5 primeiros. O treino (`scripts/treinar_reranker.py`) parte dos pesos do GGUF local e grava outro GGUF do mesmo formato.

| ID | Como pode falhar | Comportamento exigido |
|----|------------------|-----------------------|
| Q01 | Município dos 30 entra nos grupos de treino | Com a alíquota do extrato, erro antes de chamar o reranker, com os códigos (RF-19) |
| Q02 | O grupo guardado não é o que a busca usa, e o treino aprende outra tarefa | A busca e o comando usam a mesma função; a ordem das notas dá os mesmos primeiros candidatos que `agents-iss buscar` |
| Q03 | O par sem trecho certo no grupo conta como erro do reranker, que não tinha o que achar | A recuperação divide só pelos pares com algum trecho certo no grupo; os outros são contados à parte |
| Q04 | A comparação usa pares ou grupos diferentes em cada lado | Erro dizendo o primeiro par que difere |
| Q05 | Ganho por acaso passa por ganho | Intervalo de 95% por bootstrap pareado, por par e por município; os pares do mesmo município não são independentes |
| Q06 | Queda do servidor no meio deixa arquivo pela metade que parece completo | O arquivo só aparece no destino quando termina |
| Q07 | Treino e validação dividem o mesmo município, e a validação mede memória | A divisão é por município, com semente fixa |
| Q08 | O GGUF ajustado sai com tensor trocado, forma errada ou cabeçalho mudado | O arquivo novo tem o mesmo tamanho e cabeçalho; só mudam os tensores pedidos; forma diferente ou nome desconhecido é erro, sem gravar |
| Q09 | Quantizar de volta em Q8_0 estraga os pesos | Ida e volta com erro de no máximo meio passo por bloco; bloco de zeros continua zero |
| Q10 | O GGUF ajustado sobrescreve o original, que o Graph RAG também usa | Origem igual ao destino é erro |

## F6 · Ajuste do Bonsai (T-28, RF-22, RNF-06)

`agents-iss treino preparar` transforma os exemplos de `dados/treino/exemplos.jsonl` no que o treino lê: o pedido com o modelo de conversa do próprio llama.cpp, já em fichas, e a resposta no formato que o Bonsai escreve. O treino (`scripts/treinar_bonsai.py`) roda na GPU local com os pesos em 2 bits do GGUF e grava o adaptador em GGUF, que o llama.cpp carrega com `--lora` sobre o mesmo arquivo da matriz.

| ID | Como pode falhar | Comportamento exigido |
|----|------------------|-----------------------|
| X01 | Exemplo maior que o teto de fichas estoura a memória da GPU, ou é cortado no meio do texto e o modelo aprende com um trecho truncado | Saem candidatos inteiros do fim, como o extrator faz quando o pedido estoura o contexto, até caber; o trecho citado nunca sai; se nem assim couber, o exemplo fica de fora e é contado |
| X02 | O corte tira o trecho que sustenta a resposta, e o exemplo ensina a citar o que não foi mostrado | Depois do corte a resposta é conferida de novo com `conferir` do extrator nos candidatos que ficaram; se não der `com evidência` com a mesma alíquota, o exemplo fica de fora |
| X03 | A base legal ensina a inventar a lei (LC 116/2003 no lugar da municipal, número do trecho, comentário em inglês) | Fica a base legal cujos números estão todos no texto ou nos rótulos dos candidatos enviados, sem contar os números dos trechos entre colchetes; senão, o rótulo do trecho citado (art., item, anexo), ou nulo |
| X04 | A observação cortada no limite do esquema ensina a parar no meio da palavra | Observação com o tamanho do limite fica até o fim da última frase completa; sem frase completa, nula |
| X05 | A resposta de treino não tem o formato que o Bonsai escreve sob a gramática, e o ajuste muda o formato em vez da leitura | JSON com recuo de 2 espaços, os campos na ordem do esquema e o texto sem escape de acentos |
| X06 | O pedido de treino não é o que o llama.cpp monta, e o adaptador aprende outro modelo de conversa | O pedido sai do `/apply-template` e as fichas do `/tokenize` do próprio servidor, com `enable_thinking` desligado como no extrator; a resposta é seguida do fim de turno |
| X07 | Um município de 20 subitens com a mesma regra geral domina o treino, ou o corte das prata faz a abstenção passar de 1 para cada 4 (P08) | No máximo 4 exemplos prata por município com o mesmo trecho citado e no máximo 1 de abstenção para cada 4 prata, escolhidos com semente fixa |
| X08 | Treino e validação dividem o mesmo município | Divisão por município, com semente fixa |
| X09 | Município dos 30 entra no treino | Erro antes de gravar, com os códigos (RF-19) |
| X10 | Queda do servidor no meio deixa arquivo pela metade que parece completo | O arquivo só aparece no destino quando termina |
| Z01 | O treino interrompido recomeça do zero ou repete exemplos | Checkpoint a cada 4 passos de otimização (32 exemplos), no fim de cada época e ao pedir pausa (arquivo `PAUSAR` na pasta do treino), com adaptador, otimizador, agenda, época e posição; a ordem de cada época sai da semente; o mesmo comando continua dali (RNF-06) |
| Z02 | O adaptador exportado lê as cabeças V da atenção linear em outra ordem ou a entrada girada, e o llama.cpp dá outra resposta | Linhas do B de `attn_qkv` e `attn_gate` voltam à ordem do GGUF; o A lê a entrada sem giro; as log-probabilidades do llama.cpp com `--lora` batem com as do modelo do treino |
| Z03 | O adaptador sai com nome de tensor, forma ou arquitetura que o llama.cpp não reconhece | Nomes `blk.N.<tensor>.weight.lora_a` e `.lora_b` do GGUF base, arquitetura `qwen35`, tipo `adapter`, `adapter.lora.alpha`; forma ou nome desconhecido é erro, sem gravar |
| Z04 | A execução com adaptador se mistura com a sem adaptador na matriz e nas métricas | O modelo com adaptador tem nome próprio em `config/modelos.yaml`, com o arquivo e o SHA-256 do adaptador, e a execução grava `adaptador_sha256` |

## F6 · Treino por preferência do Bonsai (DPO, RF-22, RNF-06)

`agents-iss treino contrastes` monta pares de resposta certa e errada para o mesmo pedido: um artigo de lei escrito para o treino entra entre os trechos reais de um município de treino. No tipo `condicao`, o artigo dá uma alíquota que só vale sob condição, e a resposta certa é a que já estava certa sem ele (ou `não encontrou`). No tipo `especifica`, o artigo dá a alíquota do subitem sem condição, e a resposta certa é a dele. `scripts/treinar_bonsai.py preferir` treina a partir do adaptador da T-28.

| ID | Como pode falhar | Comportamento exigido |
|----|------------------|-----------------------|
| D01 | Município dos 30 entra nos pares | Erro antes de gravar, com os códigos (RF-19) |
| D02 | O artigo escrito repete a redação de uma lei dos 30, e o gabarito passa a medir memória | Erro se algum artigo tiver 8 palavras seguidas iguais às de um trecho dos 30 municípios, sem contar números |
| D03 | A resposta marcada como errada está certa (mesma alíquota da certa), ou a certa não confere com os trechos enviados | A alíquota condicionada é menor que a certa e nunca igual; a certa passa por `conferir` do extrator depois da inserção e do corte; se não, o par fica de fora e é contado |
| D04 | O artigo sem condição contradiz uma alíquota própria que a lei já dá ao subitem, e o par ensina uma escolha arbitrária | O tipo `especifica` só entra onde a resposta era a regra geral do município ou `não encontrou` |
| D05 | Todo artigo inserido é armadilha, e o modelo aprende a rejeitar o que destoa em vez de ler a condição | Pelo menos 1 par `especifica` para cada 3 `condicao` em cada parte; posição sorteada; número do trecho na faixa dos vizinhos e sem repetir nenhum enviado |
| D06 | Treino e validação dividem município ou redação, e a validação mede memória | A divisão por município é a mesma do ajuste; cada redação pertence a uma só parte |
| D07 | O par passa do teto de fichas da GPU | Saem trechos reais do fim, nunca o citado nem o inserido, até o pedido com a maior das duas respostas caber; se não couber, fica de fora e é contado |
| D08 | A errada é um texto que o modelo nunca escreveria, e a preferência só ensina o formato | A resposta errada do próprio modelo, quando existe, substitui a escrita; ela precisa ser legível e ter alíquota diferente da certa |
| D09 | A referência do DPO vem de outro adaptador que não o de partida, ou o treino retoma com outra referência | A log-probabilidade de referência é calculada com o adaptador de partida, gravada com o SHA-256 dele e do arquivo de pares, e conferida ao retomar |
| D10 | O gradiente feito em duas passadas, para caber na memória, não é o da perda do DPO | As duas passadas dão o mesmo gradiente que a perda calculada de uma vez, conferido num modelo pequeno |
| D11 | O treino aumenta a margem derrubando a probabilidade das duas respostas, e a saída degenera | A validação mede também a log-probabilidade da certa; o melhor ponto é o de menor perda de validação entre os que não derrubam a certa além do limite |
| D12 | A reserva de memória cresce até o Windows paginar a GPU, e o par passa de 30 s para 90 s; ou o teto que evita isso faz faltar memória no meio de um grupo de pares | A reserva tem teto; se faltar memória, o grupo recomeça do primeiro par com o gradiente zerado e o teto 0,2 GB maior, até o que cabe na placa; terminado o grupo, o teto volta ao inicial, senão um par longo deixa todos os seguintes lentos |
| D13 | Nenhum par mostra a regra geral vencendo `não encontrou`; o modelo passa a se abster onde a regra geral responde, e a validação só de contrastes não vê | Antes de escolher um adaptador, `scripts/medir_adaptadores.py` gera as respostas também na validação do ajuste, separadas por tipo de alíquota, e compara com as do base e do adaptador de partida |

## F8 · Agente de tabela de serviços (RF-24, RF-27, RF-29, RNF-07, T-50, T-51)

`agents-iss equipe tabela --execucao N` parte de uma execução pronta do agente de alíquotas e cria outra (`origem_id` = N). Onde o par já tem evidência, copia. Onde não tem, e a lei do município traz a tabela do ISS num anexo, o agente de tabela lê a tabela inteira de uma vez e diz a linha própria de cada subitem e a linha geral, a que vale para o serviço que a tabela não cita.

| ID | Como pode falhar | Comportamento exigido |
|----|------------------|-----------------------|
| EQ01 | O agente troca uma resposta que já estava certa | O par `com evidência` na execução de origem é copiado como está, e o modelo nem é chamado para o município em que todos têm evidência |
| EQ02 | A tabela de outra coisa (taxa de licença, IPTU, publicidade) entra no pedido, e a taxa vira alíquota | Só vão ao pedido os trechos de anexo ou tabela a partir do título do ISS, até o título de outro tributo ou um artigo; sem tabela do ISS, o município é copiado sem chamar o modelo |
| EQ03 | O modelo inventa a linha, ou copia uma evidência que não está na tabela | A evidência passa pela mesma conferência do agente de alíquotas; se não confere, o par fica como estava |
| EQ04 | A linha geral que o modelo aponta é de outra coisa (autônomo, transporte), e a alíquota errada vale para todos os subitens | A linha geral só vale se a evidência diz que é geral (`demais serviços`, `serviços em geral`, `de qualquer natureza`, `não especificados`, `outros serviços`) |
| EQ05 | O subitem tem linha própria só sob condição (programa, localização, porte), e a alíquota reduzida vale para todos | A linha com condição não entra; o par fica com a linha geral |
| EQ06 | O subitem tem linha própria sem condição, mas a evidência dela não confere, e a linha geral entra no lugar | O par fica como estava: há alíquota própria, e a geral estaria errada |
| EQ07 | A tabela é maior que o contexto do modelo | A tabela é partida em pedaços por trecho inteiro; a linha própria vale de qualquer pedaço, e a geral é a do último que trouxer uma válida, porque a redação mais nova vem por último |
| EQ08 | O contexto de um agente vaza para outro | O pedido leva só a tabela e a lista de subitens: nenhum candidato, resposta ou observação do agente de alíquotas (RF-24) |
| EQ09 | Não dá para saber de onde veio a alíquota, nem refazer a conta | Cada chamada grava um passo (agente, município, entrada, saída, segundos), e o motivo do achado diz que veio do agente de tabela e se foi linha própria ou geral (RF-29) |
| EQ10 | O servidor cai no meio, e fica uma execução pela metade que parece completa | Nada é gravado: a execução nova entra numa transação só |
| EQ11 | A lei traz uma ordem escondida para o modelo | O pedido diz que a tabela é dado; e, mesmo obedecida, a ordem não cria evidência que não está na tabela (RNF-07) |
| EQ12 | A resposta vem fora do esquema ou cortada | Os pares do município ficam como estavam, e o passo guarda a resposta |
| EQ13 | O anexo do ISS traz junto a tabela de uma taxa em reais, e o valor vira alíquota (Itaberaba/BA: `Desenvolvimento de programas de computador sob encomenda \| 300,00`) | Alíquota acima de 10% não entra: o teto da LC 116 é 5%, e o maior da legislação anterior era 10% |
| EQ14 | Uma linha sem descrição, a dos outros autônomos (Cuiabá: `01.3 \| Outros \| 48,58 \| 3%`), é tomada por linha própria de um subitem | A linha própria precisa descrever algum serviço ou citar um item: a que só diz `Outros` ou `Demais` não entra, e o par fica como estava |

## F8 · Investigador (RF-24, RF-25, RF-29, RNF-07, T-50, T-53)

`agents-iss equipe investigar --municipio N` procura na internet a lei do ISS de um município. A cada passo o modelo escolhe uma ferramenta (buscar, listar_links, abrir, propor_fonte ou desistir), o código a executa e devolve um texto curto. O resultado é uma fonte proposta, que ainda não entra no Registro.

| ID | Como pode falhar | Comportamento exigido |
|----|------------------|-----------------------|
| IV01 | O modelo inventa um endereço, ou monta um parecido com o que viu | Só abre ou lista endereço que apareceu num resultado ou nas páginas de partida; o inventado volta com o motivo, sem pedido na rede |
| IV02 | Um link, ou um redirecionamento, leva para fora de órgão público | O pedido não sai: a regra vale para cada salto e para o robots.txt; o resultado diz por quê, e o link não aparece na lista |
| IV03 | O robots.txt proíbe, o certificado não confere ou o site cai | A pendência do Coletor volta como resultado do passo, e o modelo segue por outro caminho |
| IV04 | O modelo desiste cedo, com passos sobrando (visto na T-49) | A 1ª desistência com passos sobrando volta com o aviso; a 2ª é aceita |
| IV05 | O modelo gira em falso, repetindo a mesma ação | A ação repetida não é executada de novo e volta com o aviso; a escolha seguinte sai com temperatura, para não repetir a mesma resposta; o limite de passos encerra a busca |
| IV06 | O modelo propõe documento que não abriu, ou que não deu para ler | A proposta é recusada com o motivo, e a busca continua |
| IV07 | O documento é uma imagem, sem texto (Muqui/ES, a consolidação tributária) | As 3 primeiras páginas passam pelo OCR local, e o resultado diz que só o começo foi lido; se nem o OCR lê, o documento não pode ser proposto |
| IV08 | A página traz uma ordem para o modelo | A ordem não abre endereço fora das listas, nem vira proposta de documento não aberto; o pedido diz que o texto é dado |
| IV09 | Os resultados enchem o contexto | Cada resultado tem tamanho máximo, os antigos encolhem, e o pedido cabe no contexto com o limite de passos cheio |
| IV10 | Não dá para saber por que a fonte foi proposta | Cada passo grava o pedido, a resposta do modelo e o resultado da ferramenta; o documento aberto fica como fotografia, com o SHA-256; a proposta aponta para ela |
| IV11 | O município não tem SAPL ou o site não existe no DNS | As páginas de partida só trazem o que existe; buscar diz que a câmara não tem busca, sem pedido na rede; o pedido já avisa que não há busca |
| IV12 | A resposta do modelo vem fora do esquema | Conta como passo, volta com o aviso, e nada é executado |
| IV13 | O servidor do modelo cai no meio | Erro claro; o que os municípios já terminados acharam fica gravado |
| IV14 | O modelo propõe a página que lista a lei, e não a lei (Cidelândia/MA, Aurora do Tocantins/TO) | Só vale proposta de documento com artigos; a página curta volta com os links dela, e a proposta, com o motivo |
| IV15 | O menu do site se repete em toda página, enche a lista e esconde os links próprios da página (Muqui/ES, São Bento do Norte/RN) | O link já listado numa página anterior não se repete; a lista mostra só o que é novo |
| IV16 | A lei que falta é conhecida pelo número (`Lei 1.829/93`), e a busca por ementa não acha (Caconde/SP, Santa Mônica/PR) | Número com ano no termo busca pelo número e pelo ano; ano com dois dígitos vale pelo século mais próximo |
| IV17 | A página tem mais links do que cabem num resultado, e o resto some (Santa Fé do Araguaia/TO, a lista de leis da câmara) | O resultado diz quantos faltam, e listar a mesma página de novo mostra os seguintes |
| IV18 | A cidade foge do endereço padrão, e a busca não tem por onde começar (Rio de Janeiro, Belo Horizonte) | O Registro traz as páginas oficiais da cidade em `paginas`, e elas vêm antes das do padrão; página fora de `.gov.br` e `.leg.br` é recusada na leitura do Registro |
| IV19 | A câmara pede 60 segundos entre pedidos, e um município segura a equipe por tempo sem fim | Cada busca tem limite de tempo; ao passar dele, termina sem proposta |
| IV20 | O endereço pedido antes de aparecer é recusado e fica marcado como já feito; quando aparece na lista, é bloqueado, e a busca gira em falso (Argirita/MG, Aurora do Tocantins/TO) | A recusa por endereço que não apareceu não conta como ação feita |
| IV21 | O site responde 502 ou 503 por um momento, a tentativa fica marcada como já feita, e o endereço certo não pode mais ser aberto (Fortaleza, LC 159/2013) | A falha passageira do servidor pode ser tentada de novo, até 3 vezes por endereço ou termo, e o resultado diz isso; o robots.txt que falhou é lido de novo antes, e sem ele nada é pedido |

## F8 · Agente de metadados (RF-24, RF-26, RNF-07, T-50, T-54)

`agents-iss equipe metadados --execucao N` confere as fontes que o Investigador propôs na execução N. O modelo recebe o começo, o fim e as notas de alteração do documento, e as ementas da câmara sobre código tributário; diz que lei é, de onde e se está em vigor. O código decide: `aceita` ou `recusada`, com o motivo. A aceita ainda é escrita no Registro por uma pessoa.

| ID | Como pode falhar | Comportamento exigido |
|----|------------------|-----------------------|
| MT01 | A lei é de outro município e entra no projeto | Recusada se o município lido no documento não é o pedido, sem contar acento, maiúscula e "município de" |
| MT02 | Lei que só altera artigos, ou de outro assunto, entra como a lei do ISS | Só passam código tributário, lei do ISS e tabela de alíquotas |
| MT03 | O código foi trocado por outro, e o texto antigo não diz (Natal, 1968; Fortaleza, 1972) | As ementas da câmara vão ao pedido; revogada ou substituída é recusada, com o que a substituiu. Se o modelo não diz qual lei tomou o lugar, não vale como prova (Campinas, Lei 12.392/2005) |
| MT04 | O modelo inventa o que o documento é | A evidência tem de estar no texto do documento, pela conferência tolerante; se não está, recusada |
| MT05 | Texto original anterior à LC 116/2003, sem alteração posterior, passa por atual | Lei de antes de 2003 só passa se o texto cita lei de 2003 em diante: a lista de serviços de hoje nasceu ali |
| MT06 | O documento é digitalizado | Usa as mesmas 3 primeiras páginas por OCR do Investigador; sem texto, recusada com o motivo |
| MT07 | A resposta vem fora do esquema, ou o modelo cai | Fora do esquema, a proposta continua `proposta`; servidor fora do ar dá erro claro, e as já conferidas ficam gravadas |
| MT08 | A conferência não deixa rastro | O pedido e a resposta ficam em `passo`, e a decisão com o motivo, na proposta; rodar de novo só confere as que faltam |
| MT09 | Uma tabela ou um regulamento solto, sem número nem ano, passa por lei em vigor, e as alíquotas velhas saem erradas (Florianópolis: 9 de 20) | Tabela de alíquotas sem número e sem ano é recusada: não dá para saber de que lei é nem se vale |
| MT10 | A câmara sai do ar bem na conferência, as ementas não chegam, e a lei velha é recusada sem dizer qual a substituiu (Fortaleza, 502) | A busca das ementas é tentada até 3 vezes, com espera; se continua fora do ar, a conferência segue sem elas |

## F8 · Orquestrador (RF-24, RF-29, RNF-07, T-50, T-55)

`agents-iss equipe orquestrar --modelo M --decisao fixa|modelo` leva cada município do que ele tem até a alíquota: chama o Investigador, o agente de metadados, o de alíquotas, o de tabela e o de exceções, em rodadas. Na decisão `fixa`, a ordem está no código; na `modelo`, o Bonsai escolhe entre os agentes que cabem no estado do município e escreve a pista para o Investigador.

| ID | Como pode falhar | Comportamento exigido |
|----|------------------|-----------------------|
| OR01 | Um agente troca ou apaga uma alíquota que já tinha evidência | Só entra resposta em par sem evidência; o que já tinha é copiado sem mudança |
| OR02 | O documento proposto é lido antes de conferido, ou depois de recusado | Só a proposta aceita pelo agente de metadados vira fonte do município no banco; com proposta por conferir, o próximo agente é sempre o de metadados |
| OR03 | O Investigador volta à internet sem saber por que a lei anterior foi recusada, e acha a mesma (Fortaleza, Natal, Porto Velho) | O pedido dele leva a pista, com a lei que substituiu a recusada, e os endereços recusados com o motivo; propor um deles de novo é recusado pelo código |
| OR04 | O Orquestrador encerra com trabalho por fazer (visto na T-49) | Encerrar só é oferecido depois de ler o que há para ler e de ao menos uma busca ou uma lei aceita |
| OR05 | O Orquestrador chama um agente que não cabe: tabela onde não há tabela, alíquotas sem lei nova (T-49, 14 de 88) | A lista de escolhas só traz os agentes que cabem no estado; com um só, o modelo nem é chamado |
| OR06 | A equipe gira em falso | No máximo 3 buscas por município e um limite de rodadas; a ordem fixa não repete busca sem novidade; o limite atingido vira pendência com o motivo |
| OR07 | O texto lido por um agente vaza para outro | O pedido do Orquestrador só traz contagens e as respostas dos agentes, nunca trecho de lei ou de página; o do Investigador, só a pista e os endereços que não servem |
| OR08 | A decisão do modelo vem fora do esquema ou fora da lista | Vale a escolha da ordem fixa, e o passo guarda a resposta |
| OR09 | O servidor cai no meio | Erro claro, nenhuma execução final pela metade; as buscas feitas ficam gravadas e servem a outra rodada com `--aproveitar` |
| OR10 | Não dá para saber quem decidiu o quê | Cada decisão e cada resultado vira um passo; a execução final traz um achado para todo par, com ou sem alíquota |
| OR11 | O Investigador traz de volta a lei que o município já tem | Nenhuma fonte nova; o endereço conta como já lido, e a lei não é lida outra vez |
| OR12 | A lei aceita não rende texto na leitura completa | Vira pendência, e a equipe segue |
| OR13 | Ninguém conta o que a busca anterior tentou: a pista sai genérica e a nova busca repete a primeira (ensaio de 22/12/2026) | O resultado do Investigador diz os termos buscados, quantas páginas viu e por que parou; a busca seguinte recebe a lista do que já foi feito |
| OR14 | A lista do que já foi feito esconde a lei que a busca anterior abriu e não propôs (Aurora do Tocantins/TO), ou traz endereços que a nova busca é proibida de abrir | O documento com artigos de lei vem marcado na lista; os endereços da lista contam como já vistos |
| OR15 | A alíquota que só vale sob condição passa direto pela equipe | Toda alíquota nova passa pelo agente de exceções antes de qualquer outro passo; a tirada volta a ser pendente, e a que já existia antes da rodada não é mexida (OR01) |
| OR16 | A equipe passa ao nível 4, mas a que parte de uma execução de nível menor não relê nada, porque os pares sem resposta contam como lidos | O agente de alíquotas lê no nível 4 (3 amostras, votação e refinamento); com `--partir-de` de nível menor, ou sem nível gravado, os pares sem evidência são lidos de novo, e os que têm evidência não mudam (OR01); de mesmo nível, nada é relido; `tecnicas` diz o nível |

## F8 · Agente de exceções (RF-24, RF-28, RF-29, RNF-07, T-50, T-52)

`agents-iss equipe excecoes --execucao N` relê o dispositivo inteiro de onde saiu cada alíquota com evidência e procura a frase que a limita. A alíquota que só vale sob condição sai, e entra a que o dispositivo manda aplicar sem a condição, quando ela confere. Grava uma execução nova.

| ID | Como pode falhar | Comportamento exigido |
|----|------------------|-----------------------|
| EX01 | O agente vê exceção onde não há e derruba uma alíquota certa | Sem restrição, nada muda; medido no treino antes de usar |
| EX02 | A restrição é inventada, ou está em outra lei | A frase tem de estar no dispositivo, pela conferência tolerante; se não está, nada muda |
| EX03 | A "exceção" é a própria frase da alíquota, ou um pedaço curto que serve para tudo | Frase contida na evidência ou com menos de 25 letras não vale |
| EX04 | A alíquota vale só para parte do serviço | Fica no passo, sem mudar o achado: no treino não apareceu nenhum caso com frase da lei para medir |
| EX05 | A alíquota que entra no lugar é inventada | Passa pela mesma conferência do agente de alíquotas; se não confere, a condicionada sai e o par fica sem evidência |
| EX06 | A condição está num parágrafo que virou outro trecho (Vitória, art. 25, § 1º), ou o texto de outro agente vaza | O pedido leva todas as partes do artigo, e nada da resposta do agente de alíquotas além da alíquota e da evidência |
| EX07 | A resposta vem fora do esquema | Nada muda, e o passo guarda a resposta |
| EX08 | Par sem evidência entra na conta | É copiado sem chamar o modelo |
| EX09 | O servidor cai no meio, ou não há rastro | Nada é gravado; cada chamada vira um passo, e o motivo do achado traz a frase da lei |
| EX10 | A frase dá outra alíquota a um caso à parte (Recife: 2% para clínicas com até cinco leitos; Campinas: 3,5% nas obras da prefeitura), e o agente derruba a alíquota geral, que está certa | A frase que traz percentual, mas não o da alíquota conferida, não a limita: nada muda |
| EX11 | A regra geral que entra no lugar da alíquota condicionada é recusada pela conferência (A51), porque o artigo ainda lista o subitem no inciso que acabou de ser descartado | A cláusula da alíquota condicionada não conta como alíquota própria do subitem; outra cláusula, com outra alíquota, continua contando |
