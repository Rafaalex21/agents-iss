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
