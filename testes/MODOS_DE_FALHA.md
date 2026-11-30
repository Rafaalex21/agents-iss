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

## F1 · Leiaute e perfil do extrato (RF-10)

| ID | Como pode falhar | Comportamento exigido |
|----|------------------|-----------------------|
| P01 | Coluna renomeada, nova, ausente ou fora de ordem | Falha mostrando o esperado e o lido; banco intocado |
| P02 | Linha com número de campos errado | Falha com o número da linha |
| P03 | Valor fora do tipo: código, serviço, alíquota ou data | Falha com linha e coluna |
| P04 | ZIP sem o arquivo de texto esperado, ou com dois | Falha |
| P05 | Arquivo que não é UTF-8 | Falha com mensagem clara |
| P06 | Relatório sem colunas, tipos ou contagem por UF | Traz os três e aponta as UFs sem nenhuma linha |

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

## F2 · Relatório de cobertura

| ID | Como pode falhar | Comportamento exigido |
|----|------------------|-----------------------|
| V01 | Município pendente aparece sem o motivo | Todos os municípios, cada pendência com o motivo |
| V02 | Município com uma fonte pendente aparece como coletado | Coletado só com trechos em todas as fontes ativas |
| V03 | Fonte ainda não coletada some do relatório | Aparece como não coletada |
| V04 | `status` e relatório discordam quando a fotografia nova não gera trechos | Os dois olham a fotografia mais nova |
