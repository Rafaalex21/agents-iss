# Modos de falha da fase F0

Lista escrita antes do código. Cada item tem um teste de ponta a ponta com o mesmo identificador no nome.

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
