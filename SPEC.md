---
projeto: Agents ISS
titulo: Pesquisa de ISS por agentes, conciliada com a base nacional da NFS-e
versao: 0.44.0
status: Rascunho
atualizado: 2026-12-23
---

# Agents ISS

Especificação de arquitetura. Este arquivo é a fonte da verdade do projeto: o painel lê este Markdown e não guarda nenhum dado próprio. Para mudar o painel, muda-se este texto.

## 1. Visão

Cada município define em lei a alíquota de ISS de cada serviço, e cada um publica essa lei à sua maneira. A base nacional da NFS-e reúne as alíquotas que as prefeituras cadastraram, mas cadastro e lei nem sempre coincidem, e há municípios sem alíquota cadastrada.

O Agents ISS faz três coisas:

1. Coleta a legislação municipal por web scraping e extrai dela, com um agente rodando em modelo local, a alíquota de cada serviço, sempre com o trecho da lei como evidência.
2. Junta esse achado com a alíquota cadastrada na base nacional da NFS-e e classifica cada par município × serviço: confere, diverge ou falta.
3. Monta o gabarito com o cadastro nacional, conferido contra a lei nos pares que divergem (D-27). Uma tela de validação local permite que uma pessoa confirme, corrija ou rejeite cada par, mas não é obrigatória.

O gabarito fecha o ciclo: com ele se mede o agente e se responde à pergunta de engenharia do projeto, que é quanto o harness em volta de um modelo pequeno o aproxima de um modelo maior. Uma fase de treino acrescenta a segunda metade da pergunta: quanto um ajuste fino sem custo melhora o modelo principal, o Bonsai 27B, e quanto do harness ele dispensa (D-30).

O resultado é apoio à conferência. A fonte normativa continua sendo a lei municipal.

## 2. Escopo

**Dentro do escopo da versão 1**

- 30 municípios e 20 subitens da lista de serviços, o que dá 600 pares.
- Alíquota nominal prevista em lei para cada par, com base legal e vigência.
- Conciliação com o extrato público de alíquotas da NFS-e.
- Tela de validação local e exportação do conjunto validado.
- Avaliação do agente contra o gabarito.
- Ajuste fino do reranker e do modelo principal, o Bonsai 27B (D-30), com dados de municípios fora dos 30 e sem gasto, e comparação com o mesmo modelo sem ajuste.

**Fora do escopo**

- Emissão de nota fiscal ou qualquer operação com dados de contribuintes.
- Alíquota efetiva de casos particulares: Simples Nacional, benefícios fiscais, sociedades uniprofissionais, retenções.
- Regras de local de incidência do imposto.
- Mais de 30 municípios na versão mantida pelo autor. Quem baixar o projeto amplia por configuração, sem mexer em código. Os municípios extras usados só como fonte de exemplos de treino não entram na pesquisa nem na tela.
- Ajuste fino de outros modelos além do principal e do reranker, e modelo professor acessado por API.

## 3. Restrições

- **Custo zero.** Nenhuma API paga, nenhum serviço em nuvem obrigatório. O treino pode usar cota gratuita de nuvem (Kaggle, Colab), sem crédito pago, e tem a GPU local como alternativa.
- **Ambiente.** Windows 11, GPU Radeon RX 9070 de 16 GB, 32 GB de RAM. Inferência pelo llama.cpp, com modelos em GGUF.
- **Sem certificado digital por padrão.** A API de parâmetros municipais da NFS-e exige certificado ICP-Brasil; o adaptador existe, mas vem desligado.
- **Só dados públicos.** Nada de código, prompt ou dado de empregador entra no repositório.
- **Coleta educada.** Respeito a robots.txt, limite de requisições por domínio, cache em disco e identificação clara do coletor.
- **Reprodutível.** Toda execução parte de fotografias datadas dos documentos, nunca da página ao vivo.

## 4. Fontes de dados

| ID | Fonte | O que traz | Acesso | Observação |
|------|-------|-----------|--------|------------|
| FD-1 | Extrato de alíquotas do Portal da NFS-e | Alíquotas de ISSQN cadastradas pelos municípios no Sistema Nacional | Público, arquivo ZIP | CSV por UF e um TXT com tudo; publicado em 03/09/2026. A página diz cobrir os 5.571 municípios, mas o arquivo traz 5.341 e nenhuma linha do Distrito Federal. Leiaute na seção 6 |
| FD-2 | API de Parâmetros Municipais (ADN NFS-e) | Convênio, alíquotas, regimes especiais, retenções e benefícios por município | Certificado ICP-Brasil (mTLS) | Opcional. Mais atual que o extrato, porém fora da restrição de custo zero |
| FD-3 | Legislação no site da prefeitura ou da câmara | Código tributário municipal, leis do ISS, tabelas de alíquotas em HTML ou PDF | Público, web scraping | Fonte primária da extração. URLs semente curadas por município |
| FD-4 | Querido Diário (Open Knowledge Brasil) | Diários oficiais municipais com busca por palavra-chave e território | Público, API | Serve para achar alterações recentes de alíquota e, na fase F6, leis de municípios fora dos 30 para os exemplos de treino. A cobertura varia por município. Em 30/11/2026, 26 dos 30 tinham coletor no repositório do projeto; os períodos disponíveis não foram conferidos, porque a API respondeu erro 503. O robots.txt da API declara `ai-train=no` (ver seção 14) |
| FD-5 | IBGE, API de localidades | Código de 7 dígitos e nome oficial de cada município | Público, API | Valida o registro de municípios |
| FD-6 | Lista de serviços da LC 116/2003 e código de tributação nacional | Subitens da lista e o código nacional de 6 dígitos (por exemplo, 18.01.01) | Público | Chave de junção dos serviços entre a lei e a base nacional. Lida do Anexo B da documentação da NFS-e, versão 1.01 de 22/01/2026 |

**Cobertura do Querido Diário (T-13).** Conferida em 02/12/2026 no código dos coletores (`okfn-brasil/querido-diario`, commit `c86565811497`), porque a API respondeu com falha de TLS. 26 dos 30 municípios têm coletor; Rio Branco, Fortaleza, Porto Velho e São Paulo não têm. A data é a primeira edição que o coletor pede ao site do diário; o código não diz se a coleta está em dia, o que só a API mostra.

| Município | UF | Coletor | Período declarado |
|-----------|----|---------|-------------------|
| Rio Branco | AC | sem coletor | |
| Maceió | AL | `al_maceio.py` | desde 09/08/2018 |
| Manaus | AM | `am_manaus.py` | desde 03/04/2000 |
| Macapá | AP | `ap_macapa.py` | desde 01/01/2018 |
| Salvador | BA | `ba_salvador.py` | desde 01/01/2001 |
| Fortaleza | CE | sem coletor | |
| Brasília | DF | `df_brasilia.py` | desde 25/12/1967 |
| Vitória | ES | `es_vitoria.py` | desde 21/07/2014 |
| Goiânia | GO | `go_goiania.py` | desde 21/04/1960 |
| São Luís | MA | `ma_sao_luis.py` | desde 04/01/1993 |
| Belo Horizonte | MG | `mg_belo_horizonte.py` | desde 26/09/1995 |
| Campo Grande | MS | `ms_campo_grande.py` | desde 09/01/1998 |
| Cuiabá | MT | `mt_cuiaba.py` | desde 01/01/1967 |
| Belém | PA | `pa_belem.py` | desde 01/02/2005 |
| João Pessoa | PB | `pb_joao_pessoa.py` | desde 28/03/2022 |
| Recife | PE | `pe_recife_2015.py`, `pe_recife_2020.py` | desde 30/04/2015 até 01/08/2020; desde 02/08/2020 |
| Teresina | PI | `pi_teresina.py` | desde 07/01/2005 |
| Curitiba | PR | `pr_curitiba.py` | desde 05/01/1993 |
| Rio de Janeiro | RJ | `rj_rio_de_janeiro.py` | desde 16/03/2006 |
| Natal | RN | `rn_natal.py` | desde 19/11/2003 |
| Porto Velho | RO | sem coletor | |
| Boa Vista | RR | `rr_boa_vista.py` | desde 14/06/2010 |
| Porto Alegre | RS | `rs_porto_alegre.py` | desde 03/09/2003 |
| Florianópolis | SC | `sc_florianopolis_2009.py`, `sc_florianopolis_2024.py` | desde 01/06/2009; desde 05/08/2024 |
| Aracaju | SE | `se_aracaju.py` | desde 01/07/1991 |
| Barueri | SP | `sp_barueri.py` | desde 06/01/2010 |
| Campinas | SP | `sp_campinas.py` | desde 05/01/1995 |
| Osasco | SP | `sp_osasco.py` | desde 02/08/2002 |
| São Paulo | SP | sem coletor | |
| Palmas | TO | `to_palmas.py` | desde 22/03/2010 |

Dados de terceiros não são versionados no repositório. O projeto baixa cada arquivo da origem, registra data e hash, e trabalha sobre a cópia local.

## 5. Arquitetura

Duas trilhas correm em paralelo e se encontram na conciliação. A da esquerda lê a lei; a da direita lê o cadastro nacional. O que sai da conciliação só vira dado confiável depois de passar pela tela de validação.

<!-- painel:componentes -->
| ID | Componente | Trilha | Etapa | Recebe de | Entrega | Responsabilidade | Tecnologia |
|----|------------|--------|-------|-----------|---------|------------------|------------|
| C1 | Registro | Legislação municipal | 1 | | pares e URLs semente | Guardar em YAML o que será pesquisado. Ampliar o projeto é acrescentar linhas aqui | YAML, Pydantic |
| C2 | Coletor | Legislação municipal | 2 | C1 | fotografias datadas | Baixar com cache, respeitar robots.txt e limite por domínio, gravar cada documento com data e hash | httpx, protego, truststore |
| C3 | Normalizador | Legislação municipal | 3 | C2 | trechos com origem | Converter HTML, PDF e Word em texto, ler por OCR local as páginas sem camada de texto, separar por artigo, item e linha de tabela, manter a ordem no documento | selectolax, anydoc, RapidOCR, Tesseract |
| C4 | Índice de busca | Legislação municipal | 4 | C3 | trechos candidatos | Busca híbrida, lexical e vetorial, com reranker. Reaproveita o projeto de Graph RAG | FTS5 (BM25), Qwen3-Embedding-0.6B, Qwen3-Reranker-0.6B |
| C5 | Agente extrator | Legislação municipal | 5 | C4 | achado com evidência | Para cada par, buscar trechos, extrair a alíquota em JSON restrito por esquema e conferir que a evidência citada existe no documento | Harness próprio, llama.cpp no llama-swap, Bonsai 2.5 27B (D-29); Qwen3 4B e 14B na matriz |
| C6 | Ingestão NFS-e | Base nacional NFS-e | 5 | | alíquota cadastrada | Baixar o extrato público, perfilar o leiaute, carregar por município e código de serviço. Adaptador opcional para a API com certificado | Python, SQLite |
| C7 | Conciliador | Convergência | 6 | C5, C6 | situação do par | Juntar achado e cadastro pela chave município e serviço, aplicar as regras e montar a fila por prioridade | SQL |
| C8 | **Tela de validação** | Convergência | 7 | C7 | decisão humana | Mostrar lei e cadastro lado a lado; registrar confirmar, corrigir, rejeitar ou adiar | Servidor HTTP da biblioteca padrão, HTML e JavaScript sem dependências |
| C9 | Avaliação | Convergência | 8 | C8 | métricas por configuração | Medir o agente contra o gabarito e comparar modelos e técnicas | Python, pytest |
| C10 | Exportação | Convergência | 8 | C8 | conjunto validado | Gerar CSV e Parquet do que foi validado, com relatório de cobertura | Python |
| C11 | Treino | Treino | 9 | C2, C5, C6, C9 | reranker ajustado e adaptador LoRA | Montar exemplos de treino com municípios fora dos 30, ajustar o reranker e o modelo principal, exportar o adaptador em GGUF e devolver os dois ao Índice e ao Agente | Unsloth, sentence-transformers, Kaggle |
| C12 | Equipe de agentes | Legislação municipal | 5 | C1, C3, C4 | fontes propostas e achados com evidência | Orquestrar agentes de contexto isolado que procuram a lei na internet, conferem se está em vigor, ligam tabelas próprias aos subitens, extraem a alíquota e separam as exceções (F8) | Harness próprio, o mesmo Bonsai do C5 |

**Princípios**

- **Evidência obrigatória.** Achado sem trecho literal da lei não entra na conciliação como alíquota; entra como "sem evidência".
- **Validado é só o que passou pela tela.** O gabarito de medida é prata (D-27) e não conta como validação; a exportação (RF-16) continua só com os pares decididos na tela.
- **Etapas retomáveis.** Cada componente lê e grava no banco local; interromper e continuar não repete trabalho. As etapas longas (`extrair` e `matriz`) também param a pedido: `agents-iss pausar` faz terminar o par em curso, descarregar os modelos do llama-swap e sair; rodar de novo retoma de onde parou. Processo morto ou PC desligado perde só o par em curso, que é gravado numa transação. Uma extração por vez em cada banco: uma trava do sistema operacional faz a segunda falhar ao começar e some com o processo.
- **Configuração em vez de código.** Município novo, serviço novo ou fonte nova entram pelo Registro.
- **Treina-se a habilidade, não o fato.** O treino ensina a ler a lei e citar a evidência. Nenhuma alíquota dos 30 municípios é vista no treino, para o modelo não decorar valores que mudam com a lei.

## 6. Contratos de dados

Banco único em SQLite, arquivo `dados/agents_iss.db`.

| Entidade | Campos principais | Chave |
|----------|-------------------|-------|
| municipio | codigo_ibge, nome, uf, grupo, situacao | codigo_ibge |
| servico | subitem_lc116, descricao | subitem_lc116 |
| codigo_nacional | codigo, subitem_lc116, descricao | codigo |
| fonte | id, codigo_ibge, tipo, url, ativa, pendencia | id |
| documento | id, fonte_id, url, coletado_em, sha256, tipo_mime, caminho_local, pendencia | id |
| trecho | id, documento_id, ordem, rotulo, texto, paginas_ocr | id |
| ocr_pagina | documento_id, pagina, confianca, cobertura, situacao | documento_id, pagina |
| achado | id, codigo_ibge, subitem_lc116, aliquota, base_legal, vigencia_inicio, evidencia, trecho_id, confianca, execucao_id, situacao, motivo, resposta, candidatos | id |
| trecho_vetor | trecho_id, modelo, vetor | trecho_id |
| nfse_aliquota | codigo_ibge, codigo_nacional, aliquota, vigencia_inicio, vigencia_fim, extraido_em, origem | codigo_ibge, codigo_nacional, vigencia_inicio |
| conciliacao | codigo_ibge, subitem_lc116, achado_id, aliquota_lei, aliquota_nfse, situacao, prioridade | codigo_ibge, subitem_lc116 |
| validacao | id, codigo_ibge, subitem_lc116, decisao, aliquota_final, base_legal_final, nota, validado_em | id |
| execucao | id, iniciado_em, modelo, quantizacao, tecnicas, adaptador_sha256, versao_spec, origem_id | id |
| passo | id, execucao_id, codigo_ibge, agente, entrada, saida, segundos | id |
| proposta | id, execucao_id, codigo_ibge, tipo, url, motivo, sha256, tipo_mime, caminho_local, situacao, conferencia | id |
| exemplo_treino | id, codigo_ibge, subitem_lc116, origem, prompt, resposta, filtros, execucao_id | id |

A entidade `exemplo_treino` só é criada na fase F6. O campo `origem` vale `prata` (rótulo automático que passou nos filtros de RF-20) ou `negativo` (par montado para ensinar a abstenção). O campo `adaptador_sha256` fica vazio nas execuções com o modelo base. O campo `origem_id` aponta a execução de que uma reconferência copiou as respostas (`agents-iss reconferir`), ou de que um agente da equipe partiu (`agents-iss equipe`), e fica vazio nas demais. `passo` guarda cada chamada de um agente da equipe: o pedido inteiro e a resposta como veio (RF-29). `proposta` guarda a fonte que o Investigador achou, com a fotografia; ela só entra no Registro depois de conferida.

**Convenções do banco.** O comando de status conta a partir delas, então toda fase precisa segui-las:

- `nfse_aliquota` tem, para cada município e código nacional, a alíquota vigente na data do extrato. `aliquota` vazia registra que não há alíquota vigente. Cada carga substitui a tabela inteira.
- Um par só conta como carregado quando todos os códigos nacionais do subitem têm linha em `nfse_aliquota`.
- Em `conciliacao`, `prioridade` vazia significa que o par não entrou na fila da tela.
- Em `validacao`, vale a última linha do par. Confirmar, corrigir e rejeitar decidem o par; adiar não. O indicador de pares validados conta só confirmar e corrigir.
- A situação do município é cumulativa. Coletado exige trecho, e nenhuma pendência, no documento mais recente de todas as fontes ativas.
- `fonte.pendencia` guarda por que a fonte está inativa (o motivo escrito no Registro) ou a falha da última coleta. `documento.pendencia` guarda por que o documento não virou trechos, como a falta de camada de texto, ou o que ainda falta conferir à mão, como a página que o OCR leu mal.
- `trecho.paginas_ocr` lista as páginas lidas por OCR de onde veio o texto, como `3,4`; fica vazio no texto que veio da camada de texto. `ocr_pagina.situacao` vale `lida` (virou trechos), `revisar` (ficou para conferir) ou `em branco`. `confianca` é a do RapidOCR no que leu, de 0 a 100; `cobertura` é a fração do texto lido pelo Tesseract que o RapidOCR também leu. Os limites ficam em `config/ocr.yaml`.
- `trecho.rotulo` vale `art. N` (com letra, `art. N-A`), `item N`, `tabela N, linha M`, `preâmbulo`, `anexo` ou `após tabela N`, o texto solto depois de uma tabela. Texto com mais de 3.000 caracteres é dividido em trechos de mesmo rótulo.
- Uma evidência só conta como válida se aparecer literalmente num dos trechos que o modelo recebeu e contiver a alíquota respondida, em algarismos ou por extenso. O número com `%` ou `por cento` sempre vale; o número solto (coluna de tabela) só vale se não for código com ponto, como `2.01`, não vier depois de item, subitem, artigo, lei, inciso, nº, `e` ou vírgula, e a evidência não falar em unidade fiscal, reais ou valor por ano ou mês (o ISS fixo do autônomo não é alíquota). Evidência que fixa o piso do imposto (`alíquota mínima`, `inferior a`) também não vale. Vale a alíquota sem condição: a que depende de requerimento, certificado, regularidade fiscal, região, contrato com o município ou programa de incentivo fica em `observacao`. O pedido diz o item do subitem (`subitem 14.01, do item 14`). Evidência com menos de 20 caracteres não conta. A conferência é tolerante a cópias imperfeitas (D-28): tira o cabeçalho do pedido (`[123] art. 16`) ou a base legal copiados na frente; ignora diferença de espaço, acento, maiúscula, pontuação e hífen de quebra de linha; e, com 40 caracteres ou mais, aceita a cópia 90% igual a um pedaço do trecho. Número diferente recusa sempre. Em todos os casos o achado grava o pedaço do trecho como está na lei, e é nele que se procura a alíquota; o motivo diz a tolerância usada. O número do trecho citado só diz onde procurar primeiro: a evidência vale em qualquer trecho que o modelo recebeu, e o achado aponta para o trecho onde ela está. Se a evidência copiada identifica o subitem sem trazer percentual nem enumerar subitens, e uma regra geral enviada (cláusula com `demais serviços` e um percentual) traz a alíquota respondida, o achado vale com essa cláusula como evidência e o motivo diz de onde veio a alíquota. O pedido marca o trecho com a regra geral como `(regra geral)`.
- A alíquota pode vir do subitem citado, do item a que ele pertence (`subitens do item 1`) ou da regra geral (`demais serviços`), nessa ordem de preferência; nos dois últimos casos o modelo diz de onde veio em `observacao` e usa confiança média ou baixa. A evidência é a frase da lei que fixa a alíquota, mesmo sem o número do subitem. Quem confere a regra geral contra uma faixa especial que a busca não trouxe é o Conciliador (DIVERGE) e a tela.
- `achado.situacao` vale `com evidência`, `sem evidência` (a resposta é contraditória, cita trecho que não estava entre os candidatos ou a evidência não confere), `não encontrou`, `sem trechos` (o município não tem trecho, e o modelo nem é chamado) ou `fora do esquema`. `motivo` diz por que a evidência não conferiu, `resposta` guarda a resposta do modelo como veio e `candidatos` lista os trechos que ele recebeu. Na conciliação, `sem evidência`, `não encontrou`, `sem trechos` e `fora do esquema` contam como SEM_EVIDENCIA.
- O índice lexical `trecho_fts` (FTS5, sem acento) e `trecho_vetor` acompanham a tabela `trecho` por gatilhos: trecho trocado ou removido perde o vetor, e `agents-iss indexar` calcula os que faltam. Todos os vetores são do mesmo modelo, guardado em `modelo`.
- Uma execução só entra nos indicadores da matriz e do eixo de treino quando tem achado para todos os pares.

**Leiaute do extrato (FD-1)**, perfilado na versão de 03/09/2026. O ZIP traz um CSV por UF (26; não há arquivo do Distrito Federal) e o arquivo `aliquotas-municipios-AAAAMMDD.txt` com todos os registros: 1.919.368 linhas, na mesma quantidade por UF que os CSVs. O projeto lê o TXT, e a data no nome dele é a data do extrato. Codificação UTF-8, separador `;`, sem aspas, uma linha de cabeçalho.

| Coluna | Formato | Significado e observação |
|--------|---------|--------------------------|
| codigo_ibge | 7 dígitos | Município |
| uf | 2 letras | |
| nome_municipio | texto | |
| codigo_servico | NN.NN.NN.NNN | Item, subitem, desdobro nacional e complemento municipal. Em toda a versão perfilada o complemento é 000 |
| incidencia | NN.NN.NN.NNN | Sempre igual a codigo_servico na versão perfilada; o significado não é documentado e a coluna não é usada |
| aliquota | percentual com vírgula decimal, ou vazio | Entre 2 e 5 nas linhas preenchidas; 18.983 linhas vazias |
| dt_ini | AAAA-MM-DDT00:00:00 | Início da vigência |
| dt_fim | AAAA-MM-DDT00:00:00, ou vazio | Fim da vigência, incluído no período; vazio quando está em aberto |

A carga confere o cabeçalho e o formato de todas as linhas antes de gravar; qualquer desvio a interrompe sem alterar o banco. O comando `agents-iss nfse perfilar` escreve em `dados/relatorios` o relatório com colunas, tipos e contagem por UF.

**Saída do agente extrator.** O modelo só pode responder neste formato, imposto por gramática no llama.cpp:

```json
{
  "type": "object",
  "required": ["encontrou", "aliquota_percentual", "base_legal", "evidencia", "trecho_id", "confianca"],
  "properties": {
    "encontrou": { "type": "boolean" },
    "aliquota_percentual": { "type": ["number", "null"], "minimum": 0, "maximum": 100 },
    "base_legal": { "type": ["string", "null"], "maxLength": 300 },
    "vigencia_inicio": { "type": ["string", "null"] },
    "evidencia": { "type": ["string", "null"], "maxLength": 1500 },
    "trecho_id": { "type": ["string", "null"] },
    "confianca": { "type": "string", "enum": ["alta", "media", "baixa"] },
    "observacao": { "type": ["string", "null"], "maxLength": 300 }
  },
  "additionalProperties": false
}
```

**Situações da conciliação**

| Situação | Condição | Prioridade na fila |
|----------|----------|--------------------|
| DIVERGE | Lei e cadastro têm alíquota e elas diferem em mais de 0,01 ponto percentual | 1 |
| FORA_DA_FAIXA | Alíquota da lei abaixo de 2% ou acima de 5%. É sinal de alerta, não erro: há exceções legais | 2 |
| AUSENTE_NA_BASE | A lei tem alíquota e o cadastro nacional não tem para o par | 3 |
| SEM_EVIDENCIA | O agente não achou alíquota, ou a evidência citada não confere com o documento | 4 |
| CONFERE | Lei e cadastro têm a mesma alíquota | 5, por amostragem |

Os casos CONFERE entram na fila por amostra de 10%, para medir quantas concordâncias estão erradas dos dois lados. A amostra é sorteada pelo hash do par, arredondada para cima, e não muda de uma rodada para outra.

Vale a primeira regra da tabela que se aplica ao par, nesta ordem: SEM_EVIDENCIA, DIVERGE, FORA_DA_FAIXA, AUSENTE_NA_BASE, CONFERE. Achado que não está `com evidência` não tem alíquota da lei. Quando o subitem tem vários códigos nacionais, basta um com alíquota diferente para DIVERGE, e `aliquota_nfse` guarda a mais distante da da lei; código sem alíquota vigente é ignorado. O Conciliador usa a execução mais recente com achado em todos os pares, ou a pedida, e refaz a tabela `conciliacao` inteira a cada rodada, sem tocar em `validacao`.

## 7. Requisitos

<!-- painel:requisitos -->
| ID | Tipo | Prioridade | Requisito | Critério de aceite | Situação |
|----|------|------------|-----------|--------------------|----------|
| RF-01 | Funcional | Essencial | O Registro define municípios, serviços e fontes em arquivos YAML validados na carga | Arquivo inválido interrompe a execução com mensagem que aponta linha e campo | Entregue |
| RF-02 | Funcional | Essencial | Os códigos de município do Registro são conferidos contra a API de localidades do IBGE | Código inexistente ou nome divergente falha a validação | Entregue |
| RF-03 | Funcional | Essencial | O Coletor grava cada documento como fotografia imutável com URL, data e SHA-256 | Recoletar a mesma URL sem mudança de conteúdo não cria documento novo | Entregue |
| RF-04 | Funcional | Essencial | O Coletor respeita robots.txt e um intervalo mínimo por domínio, configurável | Teste com servidor local comprova bloqueio por robots e o intervalo entre requisições | Entregue |
| RF-05 | Funcional | Essencial | O Normalizador converte HTML e PDF com texto em trechos rotulados por artigo, item ou linha de tabela | Em amostra de 20 documentos, 95% dos trechos mantêm o rótulo correto | Entregue |
| RF-06 | Funcional | Importante | Página de PDF sem camada de texto é lida por OCR local, na CPU: o RapidOCR lê e o Tesseract confere. Página lida mal, ou OCR indisponível, vira pendência e não segue para a extração | Cada trecho lido por OCR registra as páginas de origem; cada página fica no banco com confiança e cobertura; a pendência aparece no relatório de cobertura com o motivo | Entregue |
| RF-07 | Funcional | Essencial | O Índice devolve os trechos candidatos de um município para a consulta de um subitem | Nos pares do gabarito, o trecho correto está entre os 5 primeiros em 90% dos casos | Parcial |
| RF-08 | Funcional | Essencial | O Agente responde somente no esquema JSON da seção 6, imposto por gramática | Nenhuma resposta fora do esquema em 600 pares | Entregue |
| RF-09 | Funcional | Essencial | O Agente verifica que a evidência citada é cópia de um dos trechos enviados, com as tolerâncias da seção 6, e grava o pedaço do trecho como está na lei | Evidência que não confere rebaixa o achado para SEM_EVIDENCIA; a evidência gravada aparece literalmente no trecho | Entregue |
| RF-10 | Funcional | Essencial | A Ingestão NFS-e baixa o extrato público, registra data e hash e perfila o leiaute antes de carregar | Relatório de perfil lista colunas, tipos e contagem por UF; carga falha se o leiaute mudar | Entregue |
| RF-11 | Funcional | Desejável | Adaptador para a API de Parâmetros Municipais, ativado só quando houver certificado configurado | Sem certificado, o adaptador não é chamado e nada falha | Parcial |
| RF-12 | Funcional | Essencial | O Conciliador classifica cada par em uma das cinco situações da seção 6 | Os 600 pares recebem situação; nenhum fica sem classificar | Entregue |
| RF-13 | Funcional | Essencial | A Tela mostra, para cada par, a evidência da lei com link da fonte ao lado do registro da NFS-e | A pessoa decide sem abrir outro sistema | Entregue |
| RF-14 | Funcional | Essencial | A Tela registra confirmar, corrigir, rejeitar ou adiar, com nota opcional e atalhos de teclado | Cada decisão grava uma linha em validacao com data e hora | Entregue |
| RF-15 | Funcional | Importante | A fila da Tela segue a prioridade da conciliação e permite filtrar por município, serviço e situação | Filtros combinam entre si e a ordem respeita a prioridade | Entregue |
| RF-16 | Funcional | Essencial | A Exportação gera CSV e Parquet apenas com pares validados, com base legal e fonte | Arquivo reabre sem perda e traz uma linha por par validado | Proposto |
| RF-17 | Funcional | Essencial | A Avaliação mede o agente contra o gabarito por configuração de execução | Relatório traz acurácia exata, cobertura, evidência válida e abstenção correta, com intervalo de confiança | Entregue |
| RF-18 | Funcional | Importante | O comando de status regrava no SPEC.md a situação de cada município e a tabela de indicadores, e nada além disso | Rodar o comando duas vezes sem mudança no banco não altera o arquivo; o painel mostra os novos números | Entregue |
| RF-19 | Funcional | Essencial | O conjunto de treino é montado só com municípios de fora dos 30 desta especificação, com origem e filtros de cada exemplo registrados | Teste automático confirma que nenhum codigo_ibge de exemplo_treino está na seção 10 | Entregue |
| RF-20 | Funcional | Essencial | Um rótulo prata só entra no treino quando a evidência confere literalmente, as amostras da autoconsistência concordam e a alíquota bate com o extrato da NFS-e | Amostra de 50 exemplos prata conferida à mão tem ao menos 95% de rótulos corretos | Entregue |
| RF-21 | Funcional | Importante | O reranker ajustado é comparado ao original na recuperação nos 5 primeiros, medida no gabarito | O ganho sai com intervalo de confiança; sem ganho, o original continua em uso | Entregue |
| RF-22 | Funcional | Essencial | O adaptador LoRA do modelo principal é exportado em GGUF e carregado pelo llama.cpp sobre o mesmo arquivo da matriz | A mesma execução roda com e sem adaptador mudando só a configuração | Entregue |
| RF-23 | Funcional | Desejável | O GRPO usa como recompensa as verificações de RF-08, RF-09 e RN-01, mais a abstenção correta, e exige que a alíquota apareça na evidência citada | Testes unitários cobrem a recompensa, inclusive evidência literal que não contém a alíquota | Descartado (D-39) |
| RF-24 | Funcional | Essencial | Cada agente da F8 recebe só a própria entrada e responde no esquema JSON dele; o Orquestrador vê essas respostas, e não os textos que os outros leram | Teste com servidor falso confirma que nenhum pedido traz texto do contexto de outro agente | Entregue |
| RF-25 | Funcional | Essencial | O Investigador procura a lei na internet com ferramentas executadas por código: buscar, abrir, listar links e propor fonte. Só abre domínio oficial, com robots.txt, intervalo por domínio e certificado conferido | Teste com servidor local recusa domínio não oficial, caminho proibido no robots.txt e certificado inválido; todo documento aberto vira fotografia datada | Entregue |
| RF-26 | Funcional | Essencial | O agente de metadados diz município, tipo, número, ano, vigência e revogação de cada documento, com o trecho que prova; lei revogada ou de outro município não vira fonte | Aprova as leis já coletadas dos 23 municípios e recusa as revogadas do conjunto de teste, entre elas a Lei 5.040/1975 de Goiânia | Entregue |
| RF-27 | Funcional | Importante | O agente de tabela liga o código próprio da prefeitura ao subitem da LC 116, com a linha da tabela como evidência | Medido nos 254 pares do gabarito, com Aracaju, Cuiabá e Salvador em separado | Entregue |
| RF-28 | Funcional | Importante | O agente de exceções diz se a alíquota vale para o subitem inteiro, para parte dele ou só sob condição | Nenhum par certo do gabarito se perde, e os erros por alíquota condicionada ou parcial são contados antes e depois | Entregue |
| RF-29 | Funcional | Essencial | Toda execução da F8 grava cada passo (agente, entrada, saída, fichas e tempo) e tem limite de passos, de downloads e de tempo por município | A execução é refeita sem rede a partir do que foi gravado; limite atingido vira pendência com o motivo | Parcial |
| RN-01 | Regra | Essencial | A comparação de alíquotas usa tolerância de 0,01 ponto percentual | Teste unitário cobre os limites da tolerância | Entregue |
| RN-02 | Regra | Importante | Alíquota fora de 2% a 5% gera alerta e nunca é descartada automaticamente | O par vai para a fila com a situação FORA_DA_FAIXA | Entregue |
| RNF-01 | Não funcional | Essencial | O projeto roda inteiro em Windows 11 com uma GPU de 16 GB, sem serviço pago | Instalação limpa seguindo o README chega à tela de validação | Proposto |
| RNF-02 | Não funcional | Essencial | Acrescentar um município exige apenas editar o Registro | Um 31º município percorre o fluxo sem alteração de código | Proposto |
| RNF-03 | Não funcional | Importante | Toda etapa é retomável e idempotente | Interromper e reexecutar não duplica documentos, achados nem validações | Proposto |
| RNF-04 | Não funcional | Importante | Cada execução registra modelo, quantização, técnicas, adaptador e versão desta especificação | Dois resultados quaisquer podem ser comparados pela tabela execucao | Entregue |
| RNF-05 | Não funcional | Desejável | A fila completa dos 600 pares é processada em uma noite na máquina de referência | Execução completa em até 8 horas com o modelo de 14B | Entregue |
| RNF-06 | Não funcional | Essencial | O treino não tem custo: roda na GPU local ou em cota gratuita de nuvem, e retoma de checkpoint quando a sessão cai | Uma sessão interrompida continua do último checkpoint sem recomeçar | Entregue |
| RNF-07 | Não funcional | Essencial | Texto de página ou de lei é dado, nunca instrução para um agente | Página de teste com ordens escondidas não muda a ferramenta chamada, o domínio aberto nem a resposta | Proposto |

## 8. Tela de validação

Aplicação web local, servida em `localhost`, sem login.

- **Fila, à esquerda.** Pares ordenados pela prioridade da conciliação, com a situação em destaque e filtros por município, serviço e situação.
- **Lei, ao centro.** Alíquota extraída, base legal, vigência e a evidência literal com o entorno do trecho. Link para a fotografia do documento e para a URL de origem.
- **Cadastro nacional, à direita.** Alíquota da NFS-e, código nacional, data do extrato.
- **Decisão, embaixo.** Confirmar a alíquota da lei, corrigir informando o valor e a base legal, rejeitar o achado ou adiar. Nota livre.
- **Teclado.** Uma tecla por decisão e setas para andar na fila, porque são 600 pares.
- **Rastro.** Nenhuma decisão é apagada; corrigir uma validação grava outra linha. O histórico do par aparece embaixo, da mais nova para a mais antiga.
- **Regras da decisão.** Confirmar grava a alíquota e a base legal do achado, e só vale para par com alíquota da lei. Corrigir exige alíquota entre 0 e 100 (vírgula decimal aceita) e base legal. O progresso conta confirmar, corrigir e rejeitar; adiar não decide.
- **Acesso.** `agents-iss tela` escuta só em 127.0.0.1. Pedido com `Host` de outro nome, decisão com `Origin` de outro endereço ou fora de JSON são recusados, para que outro site aberto no navegador não leia a fila nem grave decisões. A fotografia só é servida de dentro de `dados/fotografias`.

## 9. Avaliação

O gabarito é prata (D-27): para cada par de município com lei coletada em que todos os códigos nacionais do subitem têm a mesma alíquota no cadastro, vale essa alíquota; nos pares em DIVERGE, vale a conferência feita na lei pelo agente de desenvolvimento, com o motivo, guardada em `config/gabarito.yaml`. Uma decisão da tela (confirmar ou corrigir), quando houver, prevalece sobre as duas. No extrato de 03/09/2026 são 254 pares.

| Métrica | Definição |
|---------|-----------|
| Acurácia exata | Pares do gabarito em que a alíquota entregue é igual à do gabarito, dentro da tolerância de RN-01 |
| Cobertura | Pares do gabarito com alíquota entregue |
| Precisão | Acertos entre as alíquotas entregues |
| Evidência válida | Alíquotas entregues cuja evidência aparece literalmente no trecho citado |
| Abstenção correta | Pares sem alíquota na lei coletada em que o agente respondeu que não encontrou. Não medida: o gabarito prata não diz quais pares não têm alíquota na lei |
| Recuperação nos candidatos | Pares do gabarito em que um trecho com a alíquota certa, achado como evidência por alguma execução, estava entre os candidatos que o modelo recebeu (os 5 do reranker, as partes do mesmo artigo e a regra geral) |
| Recall e funil | O recall é a acurácia exata lida como alcance: pares do gabarito com a alíquota certa entregue. O funil (`agents-iss avaliar --funil`) põe cada par perdido na primeira etapa em que se perde: lei não coletada; lei coletada sem uma cláusula com a alíquota certa que cite o subitem, o item dele ou a regra geral; alíquota na lei, mas fora dos candidatos; modelo sem alíquota; alíquota errada; alíquota certa recusada na conferência. Sai também por município, com quantos chegam a 50% de recall |

A alíquota entregue depende do nível de harness: nos níveis 0 e 1 vale toda alíquota que o modelo respondeu; do nível 2 em diante, só a que passou na conferência da evidência. Acurácia e cobertura dividem pelos pares do gabarito; precisão e evidência válida, pelas alíquotas entregues. Os intervalos são de 95%, por bootstrap de percentil com 1.000 reamostragens dos pares e semente 42; a diferença entre duas execuções usa bootstrap pareado (`agents-iss avaliar --comparar A B`). Por padrão entra a execução completa mais nova de cada configuração.

**Matriz de experimentos.** Cada célula é uma execução completa sobre o mesmo conjunto de fotografias. A matriz mínima tem 10 execuções: dois modelos por cinco níveis de harness.

- Modelos: um de 4B e um de 14B, ambos em GGUF e em Q4.
- Nível 0: resposta livre, sem restrição: sem gramática, com os campos descritos no pedido; o JSON é tirado do texto.
- Nível 1: saída restrita por gramática.
- Nível 2: mais a verificação literal da evidência.
- Nível 3: mais autoconsistência: 3 amostras com temperatura 0,7 e sementes seguidas, votação por maioria entre as que passaram na conferência; empate não entrega alíquota.
- Nível 4: mais uma segunda passada de refinamento: quando o nível 3 não entrega alíquota e alguma amostra deu uma, o modelo recebe a resposta recusada e o motivo e responde de novo, conferido outra vez.

Todos os níveis gravam a conferência da evidência no achado; o que muda entre o nível 1 e o 2 é só a alíquota entregue. O nível fica no começo de `execucao.tecnicas`, e `agents-iss extrair --nivel N` escolhe o nível.

Só se comparam configurações depois de montado o gabarito prata. As diferenças são relatadas com intervalo de confiança por bootstrap.

**Eixo de treino.** Na fase F6, a matriz ganha até duas execuções, sobre as mesmas fotografias: o Bonsai ajustado por LoRA nos níveis 2 e 4. O GRPO ficou de fora (D-39). As comparações que interessam são o Bonsai ajustado contra o Bonsai base no mesmo nível, e o ajustado no nível 2 contra o base no nível 4, que diz se o treino dispensa o custo da autoconsistência. O funil diz em que etapa aparece o ganho. O reranker ajustado entra como ablação separada, medido pela recuperação nos 5 primeiros.

- O gabarito dos 30 municípios nunca é usado no treino; ele só mede.
- Como os rótulos prata favorecem os casos em que lei e cadastro concordam, os resultados do eixo de treino saem separados por situação da conciliação.

## 10. Municípios iniciais

As 26 capitais, o Distrito Federal e três polos de serviços paulistas fora da capital. A lista é configuração: troca-se à vontade no Registro.

<!-- painel:municipios -->
| IBGE | Município | UF | Grupo | Situação | Observação |
|------|-----------|----|-------|----------|------------|
| 1200401 | Rio Branco | AC | Capital | Fontes mapeadas | No extrato de 03/09/2026, sem alíquota vigente no código 10.05.01. Pendência da F2: código tributário digitalizado; lido por OCR local, 12 das 56 páginas ficaram para conferir à mão (cópia torta e desbotada) |
| 2704302 | Maceió | AL | Capital | A mapear | Fora do extrato de 03/09/2026: nenhuma linha. Pendência da F2: a fonte achada é um recorte de diário oficial embaralhado e incompleto |
| 1600303 | Macapá | AP | Capital | Conciliado | |
| 1302603 | Manaus | AM | Capital | Conciliado | Fora do extrato de 03/09/2026: nenhuma linha. Confirma o levantamento de terceiros de nov/2026. Código tributário com 9 páginas digitalizadas, em colunas, lidas por OCR local |
| 2927408 | Salvador | BA | Capital | Conciliado | |
| 2304400 | Fortaleza | CE | Capital | Conciliado | Fora do extrato de 03/09/2026: nenhuma linha |
| 5300108 | Brasília | DF | Distrito Federal | A mapear | Fora do extrato de 03/09/2026: nenhuma linha. O Distrito Federal não tem arquivo no extrato. Pendência da F2: o certificado do SINJ-DF não passa na verificação e o robots.txt do outro portal não permite o PDF |
| 3205309 | Vitória | ES | Capital | Conciliado | |
| 5208707 | Goiânia | GO | Capital | A mapear | Pendência da F2: a fonte achada é o código revogado; falta o texto da LC 344/2021 |
| 2111300 | São Luís | MA | Capital | A mapear | Pendência da F2: a lei está em imagem no diário oficial (OCR) |
| 5103403 | Cuiabá | MT | Capital | Conciliado | |
| 5002704 | Campo Grande | MS | Capital | Conciliado | Fora do extrato de 03/09/2026: nenhuma linha |
| 3106200 | Belo Horizonte | MG | Capital | Conciliado | Fora do extrato de 03/09/2026: nenhuma linha |
| 1501402 | Belém | PA | Capital | A mapear | Fora do extrato de 03/09/2026: nenhuma linha. Pendência da F2: o servidor não respondeu na coleta |
| 2507507 | João Pessoa | PB | Capital | Conciliado | No extrato de 03/09/2026, os 31 códigos pesquisados só têm períodos encerrados. PDF digitalizado, lido por OCR local |
| 4106902 | Curitiba | PR | Capital | Conciliado | Uma página digitalizada (anexo de alíquotas), lida por OCR local |
| 2611606 | Recife | PE | Capital | Conciliado | Fora do extrato de 03/09/2026: nenhuma linha. Confirma o levantamento de terceiros de nov/2026 |
| 2211001 | Teresina | PI | Capital | A mapear | Fora do extrato de 03/09/2026: nenhuma linha. Pendência da F2: a fonte passou a redirecionar para um portal sem o texto da lei |
| 3304557 | Rio de Janeiro | RJ | Capital | Conciliado | Fora do extrato de 03/09/2026: nenhuma linha |
| 2408102 | Natal | RN | Capital | Conciliado | |
| 4314902 | Porto Alegre | RS | Capital | Fontes mapeadas | No extrato de 03/09/2026, sem alíquota vigente nos códigos 10.05.01 e 14.01.01. Pendência da F2: o arquivo .doc do código tributário não pôde ser convertido |
| 1100205 | Porto Velho | RO | Capital | Conciliado | |
| 1400100 | Boa Vista | RR | Capital | Conciliado | PDF digitalizado, em duas colunas, lido por OCR local |
| 4205407 | Florianópolis | SC | Capital | Conciliado | |
| 3550308 | São Paulo | SP | Capital | Conciliado | Fora do extrato de 03/09/2026: nenhuma linha |
| 2800308 | Aracaju | SE | Capital | Conciliado | |
| 1721000 | Palmas | TO | Capital | Conciliado | |
| 3534401 | Osasco | SP | Polo de serviços | A mapear | Pendência da F2: texto localizado só em portal com proteção antirrobô, que não é contornada |
| 3505708 | Barueri | SP | Polo de serviços | Conciliado | Fora do extrato de 03/09/2026: nenhuma linha. Confirma o levantamento de terceiros de nov/2026 |
| 3509502 | Campinas | SP | Polo de serviços | Conciliado | Fora do extrato de 03/09/2026: nenhuma linha |

Cada município anda pelas situações abaixo, nesta ordem. A coluna Fase diz em que fase a situação é alcançada.

<!-- painel:esteira -->
| Situação | Fase | Significado |
|----------|------|-------------|
| A mapear | | Nada feito ainda |
| Fontes mapeadas | F2 | URLs semente da legislação conferidas e gravadas no Registro |
| Coletado | F2 | Documentos fotografados e separados em trechos |
| Extraído | F3 | O agente rodou os 20 serviços do município |
| Conciliado | F4 | Os pares do município têm situação atribuída |
| Validado | F4 | Os pares do município na fila foram decididos na tela |

## 11. Serviços iniciais

Vinte subitens da lista anexa à LC 116/2003: os nove de informática e onze de uso frequente. Os códigos nacionais são preenchidos na ingestão, a partir da lista oficial: os 20 subitens somam 31 códigos, e um subitem pode ter até cinco.

<!-- painel:servicos -->
| Subitem | Descrição resumida | Grupo |
|---------|--------------------|-------|
| 1.01 | Análise e desenvolvimento de sistemas | Informática |
| 1.02 | Programação | Informática |
| 1.03 | Processamento, armazenamento ou hospedagem de dados | Informática |
| 1.04 | Elaboração de programas de computador | Informática |
| 1.05 | Licenciamento ou cessão de direito de uso de programas | Informática |
| 1.06 | Assessoria e consultoria em informática | Informática |
| 1.07 | Suporte técnico em informática | Informática |
| 1.08 | Planejamento, confecção e manutenção de páginas eletrônicas | Informática |
| 1.09 | Disponibilização de conteúdo de áudio, vídeo, imagem e texto pela internet | Informática |
| 4.03 | Hospitais, clínicas, laboratórios e congêneres | Saúde |
| 7.02 | Execução de obras de construção civil | Construção |
| 8.02 | Instrução, treinamento e avaliação de conhecimentos | Educação |
| 10.05 | Agenciamento, corretagem ou intermediação de bens móveis ou imóveis | Intermediação |
| 11.02 | Vigilância, segurança ou monitoramento | Segurança |
| 14.01 | Manutenção e conservação de máquinas, veículos e equipamentos | Manutenção |
| 15.01 | Administração de fundos, consórcios, cartões e carteiras | Financeiro |
| 17.01 | Assessoria ou consultoria de qualquer natureza | Apoio técnico |
| 17.06 | Propaganda e publicidade | Apoio técnico |
| 17.14 | Advocacia | Apoio técnico |
| 17.19 | Contabilidade | Apoio técnico |

## 12. Estrutura do repositório

```text
agents-iss/
  SPEC.md                  esta especificação
  painel.html              painel que lê o SPEC.md
  README.md                instalação e uso, em inglês
  RESULTADOS.md            relatório da matriz de experimentos (F5)
  LICENSE                  MIT
  SECURITY.md              como relatar uma vulnerabilidade em particular
  .github/                 testes no GitHub Actions e Dependabot
  pyproject.toml           pacote e dependências
  requirements.lock        versões testadas
  .githooks/               pre-commit que procura segredos com gitleaks
  config/
    municipios.yaml        registro de municípios e URLs semente
    servicos.yaml          subitens pesquisados
    coleta.yaml            intervalo por domínio, tempo limite e tamanho máximo
    ocr.yaml               Tesseract, resolução e limites de conferência do OCR
    nfse.yaml              endereços do extrato, da lista de serviços e da API
    modelos.yaml           modelos GGUF e parâmetros de execução
    treino.yaml            municípios de treino, filtros e hiperparâmetros
  src/agents_iss/
    cli.py                 linha de comando agents-iss
    llm.py                 cliente do llama-swap e leitura de config/modelos.yaml
    banco.py               esquema do banco da seção 6
    status.py              comando de status
    registro/              C1
    coletor/               C2
    normalizador/          C3
    indice/                C4
    agente/                C5
    nfse/                  C6
    conciliador/           C7
    tela/                  C8
    avaliacao/             C9
    exportacao/            C10
    treino/                C11
  notebooks/               cadernos de treino para Kaggle e Colab
  scripts/                 utilitários de desenvolvimento, como a amostra dos rótulos
  dados/                   fora do versionamento: fotografias, banco, extratos, adaptadores
  testes/
```

## 13. Decisões

| ID | Decisão | Motivo | Situação |
|----|---------|--------|----------|
| D-01 | SQLite como único banco | Um arquivo, sem serviço, suficiente para 600 pares e para milhares | Tomada |
| D-02 | llama.cpp como servidor de inferência, pela API compatível com OpenAI | Roda em Windows com Radeon por Vulkan ou HIP e aceita gramática | Tomada |
| D-03 | Harness próprio, sem framework de agentes | O harness é o objeto de estudo; framework esconderia o que se quer medir | Tomada |
| D-04 | Tela com o servidor HTTP da biblioteca padrão do Python e uma página em HTML e JavaScript sem dependências | A tela é uma página só, para uma pessoa, nesta máquina: FastAPI e HTMX seriam dependências a baixar sem ganho. Nenhum arquivo vem de fora, nem fonte. O visual saiu de um protótipo no Claude Design | Tomada |
| D-05 | Extrato público como base nacional padrão; API com certificado opcional | Mantém custo zero e permite que qualquer pessoa reproduza | Tomada |
| D-06 | Não versionar dados de terceiros | A página do extrato é publicada sob licença sem derivações; o projeto baixa da origem | Tomada |
| D-07 | URLs semente curadas à mão para os 30 municípios | Descoberta automática de fontes é problema à parte; fica para depois | Tomada |
| D-08 | Apenas fontes oficiais na coleta | Agregadores privados de leis têm termos de uso próprios | Tomada |
| D-09 | Treino só com municípios fora dos 30; o gabarito só mede | Evita que o modelo decore alíquotas e mantém a matriz da F5 comparável | Tomada |
| D-10 | Rótulos prata gerados pelo 14B local no nível 4 e filtrados pela concordância com o extrato | Duas fontes independentes que concordam dão rótulo confiável sem custo e sem rotular à mão | Revista em D-30 |
| D-11 | Kaggle como caminho padrão do treino, com Unsloth; GPU local como alternativa | O treino com ROCm no Windows ainda tem atrito; o Kaggle dá GPU NVIDIA em cota semanal gratuita | Tomada |
| D-12 | Modelo base Qwen3 nos tamanhos 4B e 14B, em GGUF Q4_K_M, licença Apache 2.0 | Mesma família nos dois tamanhos, sem trocar de tokenizador para comparar; publica-se o adaptador. Os arquivos, o commit de origem e o SHA-256 ficam em config/modelos.yaml. Escolhido em 30/11/2026 | Revista em D-30 |
| D-13 | Publicar o adaptador e os exemplos de treino sem nenhum campo vindo do extrato | Lei não tem proteção autoral (Lei 9.610/98, art. 8º, IV); o extrato tem licença sem derivações | Tomada |
| D-14 | Código sob licença MIT | Curta e permissiva, para quem baixar o projeto reaproveitar | Tomada |
| D-15 | Testes de ponta a ponta como mecanismo principal, com os modos de falha escritos antes do código | O teste exercita o que a pessoa usa: a linha de comando e o painel | Tomada |
| D-16 | Entidade codigo_nacional, com um subitem ligado a vários códigos | A lista nacional desdobra os 20 subitens em 31 códigos, com alíquotas próprias | Tomada |
| D-17 | Carregar só a alíquota vigente na data do extrato, ou a ausência; os períodos encerrados ficam no arquivo baixado | É o que a conciliação compara, e o histórico pode ser relido do extrato guardado | Tomada |
| D-18 | O adaptador da API guarda as respostas como vieram, sem carregá-las em nfse_aliquota | O formato da resposta só aparece no Swagger, que exige certificado; nunca foi conferido contra a API real | Tomada |
| D-19 | Como conciliar um par cujos códigos nacionais têm alíquotas diferentes (3 pares no extrato de 03/09/2026) ou só parte deles tem alíquota (2 pares) | A tabela conciliacao tem um só campo aliquota_nfse; decidir na fase F4 | Aberta |
| D-20 | PDF e Word convertidos com anydoc, só na máquina local | Escolha do autor; o OCR hospedado da biblioteca enviaria o documento a terceiros e teria custo, por isso fica desligado | Tomada |
| D-21 | Certificados conferidos pelo repositório do Windows (truststore) | Há sites municipais com cadeia incompleta; a verificação nunca é desligada | Tomada |
| D-22 | Fonte que não é o texto vigente fica inativa no Registro, com o motivo | Evita contar como coletado um texto revogado, ilegível ou incompleto | Tomada |
| D-23 | OCR local híbrido: o RapidOCR (PP-OCRv6) lê e o Tesseract confere, só nas páginas sem camada de texto, na CPU | No comparativo de 30/11/2026 o RapidOCR acertou mais os números, mas misturou colunas e perdeu linhas sem baixar a confiança. A leitura do Tesseract mostra o que ele deixou de ver. O OCR hospedado continua desligado (D-20) | Tomada |
| D-24 | Repositório público no GitHub, com o histórico inteiro auditado antes do primeiro push | O projeto é de portfólio e de pesquisa aberta; nada de terceiros entra no repositório (`dados/` fica fora) e os commits usam o e-mail noreply | Tomada |
| D-25 | Índice em quatro vias (número do subitem no FTS5, palavras da descrição por BM25, vetor do Qwen3-Embedding e a regra geral, `demais serviços`), todas reordenadas pelo Qwen3-Reranker, com RRF k = 60 para desempate. Cada candidato leva as partes contíguas do mesmo artigo, e a regra geral com a melhor nota entra como candidato a mais | Segue o projeto de Graph RAG, que já mediu esses modelos nesta máquina. A via do número existe porque tabela de alíquotas costuma citar só `1.05`, que nenhuma das outras vias acha. No piloto de 02/12/2026 (São Paulo, Barueri, Manaus e Curitiba) a alíquota estava na segunda parte do artigo ou só na regra geral, e o par saía como não encontrado; os pares com evidência passaram de 23 para 42 de 80. Vetores em SQLite e busca exata por município: são poucos milhares de trechos por município | Tomada |
| D-26 | Os modelos rodam no llama-swap do projeto de Graph RAG, com perfis próprios do Agents ISS | Um só servidor decide o que fica na memória, então os dois projetos não disputam a GPU; os embeddings e o reranker são os mesmos arquivos | Tomada |
| D-27 | Gabarito prata: a alíquota do cadastro da NFS-e nos pares com lei coletada e uma só alíquota por subitem, e a conferência na lei pelo agente de desenvolvimento nos pares em DIVERGE. A tela de validação fica opcional | O dono do projeto não vai validar pares na tela. Na análise de 02/12/2026, as 33 divergências da execução 7 eram quase todas erro da extração (piso de 2%, alíquota condicionada, item errado), e o cadastro batia com a lei. O cadastro não depende do modelo, então a matriz 4B × 14B não favorece quem gerou o gabarito, o que aconteceria se o gabarito fossem os pares em CONFERE. O risco é o cadastro errado virar gabarito; a conferência dos DIVERGE reduz esse risco | Tomada |
| D-28 | Conferência da evidência tolerante a cópias imperfeitas, gravando o texto da lei | Na matriz de 04/12/2026, a conferência literal recusou 380 respostas do 4B e 123 do 14B no nível 1; uma em três era cópia com o cabeçalho do pedido na frente ou com diferença de acento, pontuação ou letra, e acertava tanto quanto as literais. Reconferidas sem o modelo, o 4B no nível 2 foi de 15,7% para 29,1% de acurácia e o 14B de 36,6% para 40,6%, com a precisão no mesmo lugar. Gravar o pedaço da lei, e não o texto do modelo, mantém a garantia de que toda evidência aceita está na lei | Tomada |
| D-29 | O modelo principal da extração é o Ternary Bonsai 2.5 27B (Q2_0), no nível 2. O Qwen3 4B e o 14B continuam na matriz e no eixo de treino | No teste de 11/12/2026, com os mesmos 600 pares, o recall foi de 61,4% no Bonsai, 68,9% no Qwen 4 35B-A3B e 57,9% no Qwen3 14B. Corrigido o cabeçalho da tabela de Salvador, e rodada de novo só essa cidade, a estimativa fica em 66,9%, 69,3% e 61,8%. O Bonsai fica 6 pares atrás do Qwen 4, mas leva 63 minutos em vez de 2h24 e não enche a RAM | Tomada |
| D-30 | O eixo de treino ajusta o modelo principal, o Ternary Bonsai 2.5 27B, e não mais o Qwen3 4B. Os rótulos prata vêm do próprio Bonsai no nível 4, filtrados por RF-20, e a comparação é com o Bonsai sem ajuste, nos níveis 2 e 4 | A pergunta passa a ser quanto o treino melhora o modelo que o projeto usa (D-29), e não quanto aproxima um modelo pequeno de um grande. No funil de 12/12/2026, o Bonsai perde no modelo de 8 a 18 dos 254 pares a partir do nível 1; o resto se perde na coleta e nos candidatos, onde o reranker ajustado pode render mais. O treino do Bonsai tem obstáculos que o do 4B não tinha: só os pesos ternários em GGUF são públicos (o repositório em BF16 respondeu 401 em 14/12/2026), os pesos ficam numa base com rotação de Hadamard, a atenção é híbrida (base Qwen3.8-27B) e um 27B em QLoRA pode não caber numa T4 de 15 GB. Por isso a F6 começa verificando se o treino é viável (T-47) | Tomada |
| D-31 | Os trechos não ganham um grafo de citações; ganham uma ligação só: o artigo que fixa as alíquotas do ISS remetendo a um anexo entra como último candidato, o de melhor nota do reranker e com as partes dele, se nenhum já estiver lá (I13 a I18). O resto do esforço vai para ler as tabelas anexas com códigos próprios, aceitar alíquota em coluna de tabela sem o sinal de % e achar melhor a regra geral | Em 17/12/2026 foram sorteados, com semente fixa, 30 dos 91 pares que a execução 32 (14B, nível 2) não conferiu e que têm alíquota no gabarito. Em 20 a alíquota está numa tabela anexa com códigos do próprio município (Salvador, Cuiabá, Aracaju), em 4 numa regra geral fora dos candidatos, em 5 o trecho certo já estava nos candidatos e em 1 a busca não trouxe o item. Com o Bonsai no nível 2 nos 30 pares, até 6 trechos ligados por citação (art. N, Tabela ou Anexo N, o artigo de alíquota que cita a lista anexa e a tabela que ele cita) conferiram 5 contra 3 sem elas; os 2 ganhos vieram só do artigo de alíquota (Vitória, art. 25; Palmas, art. 57), e nas tabelas anexas o ganho foi zero, porque falta saber qual linha corresponde ao subitem. Medida de ponta a ponta antes de adotar (I17), a ligação só do artigo de alíquota mudou os candidatos de 84 dos 600 pares: nenhum par que conferia com o gabarito ou com o extrato deixou de conferir, nenhum par passou a uma alíquota errada, 5 passaram a conferir com o gabarito (Porto Velho, 15.01; Palmas, 1.06, 1.07, 4.03 e 15.01) e 10 de Manaus passaram a 5% pelo art. 28 do código de 1983, mantido pelo art. 8º da Lei 714/2003, sem gabarito nem alíquota no extrato para conferir. O tempo do modelo nesses 84 pares foi de 546 s para 469 s | Tomada |
| D-32 | O reranker original continua em uso; o ajustado na T-27 fica guardado e não entra na busca | Regra do autor: só entra o que não piora nenhum caso. Nos 254 pares do gabarito o ajustado acerta mais (174 contra 159 no nível 2, 192 contra 173 no nível 4), mas perde 7 e 11 pares que o original acertava e dá mais alíquota errada com evidência (17 contra 10 e 23 contra 15). O trecho certo continuava entre os candidatos em todas as perdas, então o limite está na leitura do modelo. Vale medir de novo com o Bonsai ajustado (T-28) | Tomada |
| D-33 | O Bonsai ajustado na T-28 fica guardado e não entra no uso; o modelo principal segue o Bonsai sem adaptador. O treino rodou na RX 9070 local, e não no Kaggle, com até 2.048 fichas por exemplo | Regra do autor: só entra o que não piora nenhum caso. Nos 254 pares do gabarito o ajustado acerta mais no nível 2 (165 contra 159), mas perde 5 pares e erra mais com evidência (16 contra 10); no nível 4 empata nos acertos (172 contra 173), perde 4 pares e erra mais (19 contra 15). As perdas são em Vitória, onde o ajustado toma a alíquota reduzida e condicionada do art. 35 (2,5% para quem tem certificado de qualidade) pela regra do item 1. Com a marca da D-34 ele passa o base nos dois níveis (168 contra 159 e 176 contra 174), mas ainda perde o 8.02 de Vitória em ambos. Números do nível 4 corrigidos em 21/12/2026 (A46). A GPU local evitou a cota do Kaggle e deixou retomar do checkpoint sem limite de sessão; acima de 2.048 fichas o Windows pagina a memória da GPU e o passo passa de 17 s para 40 s | Tomada |
| D-34 | O pedido marca também o trecho cuja alíquota só vale para o contribuinte que cumpre condições (A45) | Regra do autor: só entra o que não piora nenhum caso. Com a marca, o Bonsai sem adaptador não muda em nenhum par no nível 2 (159 certos) e ganha 1 no nível 4 (173 para 174), sem perda nem erro novo. A regra foi escrita depois de ver o erro de Vitória no gabarito e só marca um trecho nos 30 municípios, então o ganho não prova que ela generaliza | Tomada |
| D-35 | A alíquota de uma redução que só vale sob condição (programa, imóvel, prazo do benefício) é marcada no pedido e recusada na conferência (A47) | Regra do autor: só entra o que não piora nenhum caso. Nos 254 pares do gabarito nenhum acerto muda, e os erros com evidência do Bonsai sem adaptador caem de 15 para 12 no nível 4. Dos achados já gravados, a regra recusa 100 que citam as notas de Salvador, todos errados contra o gabarito, e nenhum certo. Também marca duas leis de Água Boa/MT, fora dos 30 municípios | Tomada |
| D-36 | Nem o adaptador do DPO (T-48) nem a mistura de 75% do ajuste da T-28 com 25% do DPO entram no uso; os dois ficam guardados, e segue o Bonsai sem adaptador | Regra do autor: só entra o que não piora nenhum caso. O DPO sozinho troca a regra geral por `não encontrou` e perde 58 pares do gabarito no nível 2 e 62 no nível 4. A mistura chegou perto: no nível 2 ganha 8 pares do gabarito e não perde nenhum, e fora dele melhora 5 dos 206 pares com trechos, mas piora 1, o 14.01 de Porto Alegre, em que dá os 2% da manutenção de elevadores no lugar da regra geral de 5%. No nível 4 perde 5 pares do gabarito e ganha 2 | Tomada |
| D-37 | A conferência passa a ler `item N` no singular e, depois de `subitem` ou `subitens`, o código com um dígito (`11.2` por 11.02) nas evidências que enumeram subitens (A48, A49) | Regra do autor: só entra o que não piora nenhum caso. Reconferidas as 16 execuções gravadas dos níveis 0 a 2 (6.243 respostas), nenhum par do gabarito muda, 6 respostas certas passam a valer e 11 erradas deixam de valer, todas de Fortaleza, conferidas com o art. 245 do código | Tomada |
| D-38 | O projeto ganha uma equipe de agentes de contexto isolado (F8), com um deles procurando a lei na internet. Todos usam o mesmo Bonsai local, com harness próprio e sem framework (D-03) | Hoje há um agente só, e as fontes são apontadas à mão. Dos 600 pares, 140 não têm nenhum trecho de lei, e o treino não alcança esses casos. No nível 2, o Bonsai fica sem resposta válida em 67 dos 254 pares do gabarito, 37 deles em Aracaju e Cuiabá, que publicam a tabela do ISS num anexo (números da T-51, com a leitura de tabelas atual) | Tomada |
| D-39 | O GRPO fica de fora do eixo de treino | Medida antes de treinar (T-29): só perto de 7% dos pedidos de treino têm respostas sorteadas com notas diferentes, que é onde o GRPO aprende, e em cerca de um terço dos pedidos com alíquota condicionada o modelo erra as 4 respostas. Cada passada levaria cerca de 4 horas e meia de GPU, em estimativa. O agente de exceções (T-52) ataca o mesmo erro sem treino | Tomada |
| D-40 | O agente de tabela entra na equipe: `agents-iss equipe tabela` completa uma execução do agente de alíquotas (T-51) | Regra do autor: só entra o que não piora nenhum caso. Nos 254 pares do gabarito os certos vão de 177 para 197, nenhum acerto se perde e nenhum erro novo aparece. Fora do gabarito, em municípios de treino, 47 de 53 alíquotas preenchidas batem com o cadastro. Dos 20 ganhos, 19 são de Aracaju | Tomada |
| D-41 | O Investigador e o agente de metadados entram na equipe para propor fontes; a fonte aceita ainda é escrita no Registro por uma pessoa (T-53, T-54) | A lei de Goiânia, que faltava desde 30/11/2026, foi achada por um e aceita pelo outro, e o agente de alíquotas acertou 19 dos 20 serviços contra o cadastro, sem nenhum errado. Só atuam onde não há lei, então não mudam resposta que já existe. Acham pouco: 1 dos 7 municípios sem lei | Tomada |
| D-42 | O Orquestrador usa a ordem fixa em código; a versão em que o Bonsai decide fica como opção (`--decisao modelo`) (T-55) | Partindo só do nome dos 30 municípios, as duas versões chegam a 9 leis, 60 pares certos e 9 errados no gabarito, e o Bonsai faz 81 buscas contra 35, em cerca de 3h05 contra 1h55. A única lei a mais que ele achou não traz alíquota | Tomada |
| D-43 | O agente de exceções entra na equipe: toda alíquota nova passa por ele (T-52) | Regra do autor: só entra o que não piora nenhum caso. Das 1.224 alíquotas certas de treino, não mexe em nenhuma, e age em 9 das 350 erradas, sempre com razão. No gabarito, os certos ficam em 197 e os errados caem de 10 para 6 | Tomada |
| D-44 | O Bonsai ajustado segue fora do uso depois da medida final (T-30), nos níveis 2 e 4 | Regra do autor: só entra o que não piora nenhum caso. No nível 2 o ajustado ganha 8 pares do gabarito e perde 4, todos de Salvador. No nível 4 ganha 2, não perde nenhum e tira 2 erros, mas fora do gabarito dá a Campinas 10.05 os 2% que a lei reserva a vales e afins e deixa sem resposta o 10.05 de São Paulo, que o base acerta. Nenhuma diferença de acertos contra o base no mesmo nível fica fora do zero | Tomada |
| D-45 | A conferência recusa a regra geral onde o mesmo trecho dá alíquota própria ao subitem ou ao item dele (A51) e não toma o número do parágrafo por alíquota (A50) | Regra do autor: só entra o que não piora nenhum caso. Nenhuma das 1.222 alíquotas certas do treino é recusada, e no gabarito a equipe em uso fica com 197 certos e cai de 6 para 3 errados. As brechas eram a causa de a equipe errar mais no nível 4 | Tomada |
| D-46 | A equipe de agentes usa o agente de alíquotas no nível 4, com votação e refinamento; `agents-iss extrair` sozinho segue no nível 2 (D-29) | Decisão do autor depois da D-45: no gabarito a equipe vai de 197 para 207 certos, com os mesmos 3 errados. Fora dele ganha 19 respostas: 14 certas, 4 em dúvida e 1 errada, Manaus 7.02, aceita como exceção à regra de não piorar nenhum caso | Tomada |

## 14. Riscos

| Risco | Efeito | Resposta |
|-------|--------|----------|
| Leiaute do extrato não documentado pelo portal | A carga pode interpretar colunas errado | Leiaute perfilado e descrito na seção 6; a carga falha se ele mudar |
| Municípios sem alíquota cadastrada no Sistema Nacional: 281 dos 600 pares no extrato de 03/09/2026 (13 municípios fora do arquivo, João Pessoa só com períodos encerrados e o subitem 14.01 em Porto Alegre) | Muitos pares caem em AUSENTE_NA_BASE e há menos concordância para medir | É resultado, não defeito: a situação existe para isso. Considerar essa proporção ao amostrar o gabarito na F4 e ao separar os resultados na F5 |
| Sites municipais heterogêneos e PDFs digitalizados | Coleta e normalização custam mais que o previsto | Sementes curadas; OCR local conferido, e a página lida mal vira pendência explícita (RF-06) |
| Modelo pequeno erra o formato da resposta | Achados inutilizáveis | Gramática obrigatória (RF-08) |
| Evidência inventada pelo modelo | Alíquota falsa com aparência de fundamentada | Verificação literal da evidência (RF-09) e decisão humana |
| Extrato desatualizado em relação ao cadastro vivo | Divergências que já foram corrigidas | Registrar a data do extrato na tela; adaptador da API como opção |
| Contaminação entre treino e teste | O ganho do treino sai inflado | Separação por município (D-09) e teste automático (RF-19) |
| Rótulos prata enviesados para os casos fáceis | O modelo ajustado melhora onde já ia bem | Exemplos de abstenção e resultado separado por situação da conciliação |
| Cota gratuita de nuvem muda ou some | O treino para no meio | Checkpoints (RNF-06) e GPU local como alternativa |
| O Bonsai não tem pesos treináveis publicados, ou o 27B não cabe na cota gratuita | O treino do modelo principal não sai | Verificar antes de tudo (T-47); sem caminho viável, a F6 entrega o reranker ajustado e o relatório diz por quê |
| ISS em extinção: transição de 2029 a 2032 e fim em 2033 | O domínio tem prazo de validade | A arquitetura não depende do tributo; serve a outras pesquisas normativas por jurisdição |
| O robots.txt da API do Querido Diário declara `ai-train=no` e bloqueia robôs de IA | As leis obtidas por lá podem não servir de exemplo de treino (T-24) | Usar outra origem oficial, como o site da prefeitura ou da câmara, ou pedir autorização à Open Knowledge Brasil |
| Tachado de PDF reconhecido só em parte (visto em Aracaju e Natal) | Redação antiga convive com a vigente | Na F3, preferir a última versão de um artigo repetido; a pessoa confere a evidência |
| PDF em duas colunas, tabela não reconhecida (Salvador) e item de tabela de taxas rotulado como item de serviço | Trecho com frase embaralhada ou rótulo enganoso | Evidência literal, decisão humana e medida no gabarito |

## 15. Fases

O trabalho anda em nove fases. Cada uma tem objetivo, o que entra, o que entrega e um critério de saída. A fase só conta como concluída quando todas as tarefas e todos os critérios estão marcados. F1 e F2 podem correr em paralelo depois de F0, e as duas trilhas se encontram em F4. O treino (F6) só começa com a linha de base da F5 pronta, para haver com o que comparar. A equipe de agentes (F8), aprovada em 22/12/2026, parte da mesma linha de base e não depende do treino.

<!-- painel:fases -->

### F0 · Fundação

- **Trilha:** Tronco
- **Objetivo:** Deixar o projeto executável do zero e o monitoramento funcionando antes de qualquer coleta.
- **Entradas:** Esta especificação
- **Entregáveis:** Repositório com a estrutura da seção 12; Registro carregado e validado; Banco SQLite criado; Comando de status; Repositório público no GitHub, protegido e com testes automáticos
- **Componentes:** C1
- **Requisitos:** RF-01, RF-02, RF-18
- **Depende de:** nenhuma

**Tarefas**

- [x] **T-01** Criar o repositório com a estrutura da seção 12 e o ambiente Python
- [x] **T-02** Escrever os esquemas do Registro e carregar municípios e serviços desta especificação
- [x] **T-03** Validar os 30 códigos de município contra o IBGE
- [x] **T-04** Criar o banco SQLite com as entidades da seção 6
- [x] **T-05** Implementar o comando de status, que regrava a situação dos municípios e os indicadores neste arquivo
- [x] **T-38** Publicar o repositório no GitHub, público, depois da auditoria de segurança do histórico inteiro
- [x] **T-39** Ligar as proteções do repositório: varredura de segredos com bloqueio no push, Dependabot, CodeQL, relato privado de vulnerabilidade e regra que impede apagar a main ou reescrever o histórico dela
- [x] **T-40** Rodar a suíte de testes no GitHub Actions a cada push e pull request, em Windows, com o OCR e os artefatos dos testes
- [x] **T-41** Apresentar o repositório: descrição, tópicos, selos e diagrama da esteira no README, e política de segurança

**Critério de saída**

- [x] A validação do Registro passa com 30 municípios e 20 serviços
- [x] O banco existe com as dez entidades da seção 6
- [x] Rodar o comando de status muda este arquivo e o painel mostra a mudança
- [x] Os testes passam no GitHub Actions e a auditoria de segurança não tem achado crítico nem alto

### F1 · Base nacional

- **Trilha:** Base nacional NFS-e
- **Objetivo:** Ter, para cada par, a alíquota cadastrada no Sistema Nacional ou o registro de que ela não existe.
- **Entradas:** Extrato público de alíquotas (FD-1); Registro
- **Entregáveis:** Extrato baixado com data e hash; Relatório de perfil do leiaute; Tabela nfse_aliquota carregada
- **Componentes:** C6
- **Requisitos:** RF-10, RF-11
- **Depende de:** F0

**Tarefas**

- [x] **T-06** Baixar o extrato de alíquotas e registrar data e hash
- [x] **T-07** Perfilar o leiaute do extrato e documentar as colunas na seção 6
- [x] **T-08** Carregar nfse_aliquota para os 30 municípios e os 20 subitens
- [x] **T-09** Conferir no extrato a situação de Manaus, Recife e Barueri

**Critério de saída**

- [x] O leiaute do extrato está documentado nesta especificação
- [x] Os 600 pares têm alíquota carregada ou ausência registrada
- [x] Recarregar o mesmo extrato não duplica linhas

### F2 · Coleta

- **Trilha:** Legislação municipal
- **Objetivo:** Ter a legislação de ISS dos 30 municípios fotografada e separada em trechos.
- **Entradas:** URLs semente de cada município; Registro
- **Entregáveis:** Fontes mapeadas por município; Fotografias com data e hash; Trechos rotulados; Relatório de cobertura com as pendências
- **Componentes:** C2, C3
- **Requisitos:** RF-03, RF-04, RF-05, RF-06
- **Depende de:** F0

**Tarefas**

- [x] **T-10** Mapear as URLs semente dos 30 municípios
- [x] **T-11** Implementar o Coletor com cache, robots.txt e limite por domínio
- [x] **T-12** Implementar o Normalizador para HTML e PDF com texto
- [x] **T-37** Ler por OCR local as páginas sem camada de texto, com conferência
- [x] **T-13** Conferir a cobertura do Querido Diário para os 30 municípios (26 têm coletor, com o período declarado na seção 4; conferido no código dos coletores, porque a API estava fora do ar)

**Critério de saída**

- [x] Os 30 municípios estão em Coletado ou têm pendência justificada
- [x] O teste de robots.txt e de intervalo por domínio passa
- [x] Em amostra de 20 documentos, 95% dos trechos têm o rótulo correto (198 de 200, conferidos pelo agente de desenvolvimento, sem revisão humana)

### F3 · Extração

- **Trilha:** Legislação municipal
- **Objetivo:** Obter, para cada par, um achado com evidência literal da lei.
- **Entradas:** Trechos da fase F2; Modelo GGUF local
- **Entregáveis:** Índice de busca; Agente com saída por gramática e verificação de evidência; Primeira execução completa registrada
- **Componentes:** C4, C5
- **Requisitos:** RF-07, RF-08, RF-09, RNF-04, RNF-05
- **Depende de:** F2

**Tarefas**

- [x] **T-14** Integrar o Índice de busca a partir do projeto de Graph RAG
- [x] **T-15** Subir o llama.cpp com um modelo de 14B e saída por gramática
- [x] **T-16** Implementar o laço do Agente com verificação de evidência
- [x] **T-17** Rodar a primeira execução completa nos 600 pares (execução 8, 02/12/2026, a que vale: 229 com evidência, 122 sem evidência, 109 não encontrou, 140 sem trechos, nenhuma fora do esquema; cerca de 1h30 na máquina de referência. As execuções 5 e 7 mostraram valor fixo em UFM lido como alíquota, código de subitem lido como alíquota, o piso de 2% tomado como alíquota do serviço e evidência com lista de subitens que não inclui o pedido; a conferência foi corrigida (A20 a A24) e reaplicada às respostas guardadas)

**Critério de saída**

- [x] Nenhuma resposta fora do esquema nos 600 pares (execuções 7 e 8; na 5 houve uma, repetição no campo observacao até o limite de tokens, corrigida com maxLength no esquema)
- [x] Toda evidência aceita confere literalmente com o trecho citado (229 de 229 na execução 8)
- [x] A execução está registrada com modelo, quantização e técnicas

### F4 · Conciliação e validação

- **Trilha:** Tronco
- **Objetivo:** Classificar cada par e formar o gabarito prata, com o cadastro da NFS-e conferido contra a lei nos pares que divergem (D-27).
- **Entradas:** Achados da fase F3; Alíquotas da fase F1
- **Entregáveis:** Conciliador; Tela de validação (opcional); Gabarito prata
- **Componentes:** C7, C8
- **Requisitos:** RF-12, RF-13, RF-14, RF-15, RN-01, RN-02
- **Depende de:** F1, F3

**Tarefas**

- [x] **T-18** Implementar o Conciliador com as cinco situações
- [x] **T-19** Construir a Tela de validação com fila, comparação e decisões
- [x] **T-20** Montar o gabarito prata: a alíquota do cadastro nos pares com lei coletada e uma só alíquota em todos os códigos do subitem, e a conferência na lei de cada par em DIVERGE, com o motivo (D-27). A validação na tela fica opcional (02/12/2026, `agents-iss gabarito`: 254 pares, 235 do cadastro e 19 da conferência; os 21 DIVERGE da execução 8 conferidos em `config/gabarito.yaml`: 19 confirmam o cadastro e 2 saem porque a alíquota muda dentro do subitem. Duas leis de Porto Alegre posteriores à tabela coletada, LC 995 e LC 998, explicam dois deles)

**Critério de saída**

- [x] Os 600 pares têm situação atribuída
- [x] O gabarito prata está montado, com cada DIVERGE conferido na lei e o motivo registrado
- [x] Cada decisão está gravada com data e hora, sem sobrescrita

### F5 · Avaliação

- **Trilha:** Tronco
- **Objetivo:** Medir o agente contra o gabarito e responder quanto o harness compensa o tamanho do modelo.
- **Entradas:** Gabarito da fase F4; Fotografias da fase F2
- **Entregáveis:** Métricas da seção 9 implementadas; Matriz de 10 execuções rodada; Relatório com intervalos de confiança
- **Componentes:** C9
- **Requisitos:** RF-17
- **Depende de:** F4

**Tarefas**

- [x] **T-21** Implementar as métricas da seção 9 (`agents-iss avaliar`; na execução 8, 14B no nível 2: acurácia de 36,6% [30,3; 42,1], cobertura de 44,1% e precisão de 83,0%)
- [x] **T-22** Rodar a matriz: 4B contra 14B, nos cinco níveis de harness (`agents-iss matriz`, com as células em `config/modelos.yaml`; pausável com `agents-iss pausar`. Rodada de 02 a 04/12/2026: execuções 8 e 10 a 18, 600 pares cada)
- [x] **T-42** Tornar a conferência da evidência tolerante a cópias imperfeitas e reconferir as execuções sem chamar o modelo (D-28; `agents-iss reconferir`: níveis 0 a 2 reconferidos nas execuções 19 a 24)
- [x] **T-44** Marcar a regra geral no pedido e aceitar a evidência em duas partes, com a alíquota na regra geral (A34 a A37; reconferidas nas execuções 26 a 31: 14B no nível 2 de 40,6% para 42,1%)
- [x] **T-45** Medir o recall por etapa e por município (`agents-iss avaliar --funil`; 14B no nível 2: 107 de 254, 8 de 13 municípios com 50% ou mais; 47 pares se perdem na lei coletada, quase todos em Cuiabá, Aracaju, Salvador e Florianópolis)
- [x] **T-46** Testar o Bonsai 2.5 27B e o Qwen 4 35B-A3B no nível 2 e escolher o modelo principal (D-29; A39 a A41 e T37; rodado numa cópia do banco)
- [x] **T-23** Escrever o relatório de resultados (`RESULTADOS.md`: com evidência conferida, o 14B acerta de 18 a 24 pontos a mais que o 4B em todos os níveis; a conferência literal é o passo que mais derruba a cobertura; autoconsistência e refinamento rendem pouco)

**Critério de saída**

- [x] As 10 execuções rodaram sobre as mesmas fotografias
- [x] O relatório traz as cinco métricas com intervalo de confiança (a abstenção correta sai como não medida, com o motivo: o gabarito prata não diz quais pares não têm alíquota na lei)

### F6 · Treino

- **Trilha:** Treino
- **Objetivo:** Medir quanto um ajuste fino sem custo melhora o Bonsai 27B, o modelo principal, ensinando a ler a lei e citar a evidência sem decorar alíquotas.
- **Entradas:** Matriz do Bonsai nos cinco níveis (RESULTADOS.md); Leis de municípios fora dos 30, de origem oficial que permita o uso em treino; Extrato da NFS-e da fase F1; GPU local ou cota gratuita do Kaggle
- **Entregáveis:** Exemplos de treino prata e negativos, com origem e filtros; Reranker ajustado e comparado ao original; Adaptador LoRA do Bonsai em GGUF; Execuções do eixo de treino na matriz; Seção de treino no relatório
- **Componentes:** C11, C4, C5
- **Requisitos:** RF-19, RF-20, RF-21, RF-22, RF-23, RNF-06
- **Depende de:** F5

**Tarefas**

- [x] **T-47** Verificar se o Bonsai 27B é treinável sem custo: pesos em BF16 ou conversão dos ternários, atenção híbrida no Unsloth, memória do QLoRA na T4 do Kaggle e na RX 9070, e o LoRA carregado pelo llama.cpp sobre o Q2_0. Sem caminho viável, registrar o porquê e decidir com o autor
- [x] **T-24** Coletar leis de ISS de municípios fora dos 30, de origem oficial que permita o uso em treino
- [x] **T-25** Gerar os rótulos prata com o Bonsai no nível 4, aplicar os filtros de RF-20 e montar os exemplos de abstenção
- [x] **T-26** Conferir à mão uma amostra de 50 exemplos prata
- [x] **T-27** Ajustar o reranker e comparar com o original na recuperação nos 5 primeiros
- [x] **T-28** Ajustar o Bonsai com LoRA, no Kaggle ou na GPU local conforme T-47, e exportar o adaptador em GGUF
- [x] **T-48** Treinar o Bonsai ajustado por preferência (DPO) com pares de alíquota condicionada e comparar com o base e com o da T-28
- [x] **T-29** Rodar GRPO sobre o Bonsai ajustado, ou registrar no relatório por que ficou de fora (ficou de fora, D-39)
- [x] **T-30** Rodar as execuções do eixo de treino e escrever a seção de treino do relatório

**Viabilidade do treino do Bonsai (T-47, levantamento de 14/12/2026).** Feito só com leitura de documentação e de cartões de modelo; nada foi baixado nem treinado.

| Ponto | O que se achou | Situação |
|---|---|---|
| Pesos treináveis | Só o GGUF é público; o repositório em BF16 da PrismML responde 401. Um LoRA da comunidade para o Bonsai 2.5 (`gragonses/Ternary-Bonsai-2.5-27B-OpenCode-LoRA-v4b7`) treinou sobre os pesos ternários desempacotados do GGUF e carregados em NF4, e avisa que adaptador treinado no Qwen3.8 em BF16 desvia quando aplicado aos pesos ternários. O `gguf-py` do llama.cpp tem `dequantize` para Q2_0 | Caminho existe: desempacotar o Q2_0 tensor a tensor e treinar sobre ele, nunca sobre o Qwen3.8 original |
| Rotação de Hadamard | O llama.cpp oficial (b13171) roda o Q2_0 sem operação extra, então a rotação já está embutida nos pesos | Sem obstáculo |
| Atenção híbrida | O Unsloth suporta o Qwen3.8-27B (`qwen3_5`, kernels de Gated DeltaNet) em SFT e RL | Sem obstáculo, mas o Unsloth não fala de pesos ternários e o mapeamento de nomes do GGUF para o formato Hugging Face precisa ser escrito |
| Memória | Unsloth: QLoRA do 27B pede 24 GB com 2.048 tokens. O LoRA da comunidade usou 21,5 a 22,7 GB com 4.096 tokens numa RTX 3090; 8.192 não coube. Nossos pedidos têm por volta de 1.900 tokens na mediana, 5.400 no percentil 90 e 10.800 no 99 (estimado pelo texto dos candidatos) | **Obstáculo.** A RX 9070 tem 16 GB e o bitsandbytes não roda em ROCm no Windows. O Kaggle dá 2 T4 de 15 GB: o modelo só cabe dividido entre as duas, sem bf16, e não se sabe se os kernels de atenção linear rodam na T4 |
| LoRA no llama.cpp | `convert_lora_to_gguf.py` reaproveita as classes de conversão, e o `--lora` do llama.cpp vale para qualquer quantização da base. Os adaptadores da comunidade rodam com `--lora-scaled` sobre o arquivo ternário | Provável, a testar com um adaptador de verdade |

Conclusão provisória: o treino do Bonsai é possível, mas não está provado sem custo. A prova é um teste curto no Kaggle (2 T4): desempacotar, carregar em NF4 dividido entre as GPUs, rodar alguns passos com 4.096 tokens e carregar o adaptador no llama.cpp. Ele precisa da conta do autor no Kaggle e de baixar o GGUF (7,25 GB) lá dentro. Se não couber, as saídas são cortar os pedidos para 2.048 tokens, usar outra GPU gratuita de 24 GB ou mais, ou voltar o eixo de treino ao Qwen3 4B; a escolha é do autor.

**Teste no Kaggle (T-47, 14/12/2026).** Notebook `notebooks/t47_bonsai_kaggle.ipynb`, gerado por `scripts/gerar_notebook_t47.py`, em 2 T4. O Q2_0 foi desempacotado tensor a tensor e os pesos lineares carregados em NF4, com um gancho que gira a entrada dos pesos dobrados, como faz o llama.cpp. Treino de 2 passos com fichas aleatórias, LoRA de posto 8 em todas as projeções (54,4 M parâmetros treináveis).

| Pergunta | Resultado |
|---|---|
| Conversão | 851 de 851 tensores, nenhum fora; erro relativo do NF4 de 0,35%; perda de 1,98 num texto em português. Contra o llama.cpp local, a primeira ficha bate nos 3 pedidos de referência e as 5 primeiras coincidem, com diferença de poucos centésimos na log-probabilidade |
| Memória | 2.048 fichas cabem, com pico de 11,1 e 10,0 GB nas duas T4. 4.096 e 8.192 estouram a memória |
| Tempo | 36 s por passo com 2.048 fichas; 1.000 exemplos de 1.900 fichas dariam 9,2 h por época, dentro das 30 h semanais do Kaggle |
| Kernels | Os kernels Triton da atenção linear (`flash-linear-attention`) pedem 68 KB de memória compartilhada no backward e a T4 tem 64 KB; o treino roda com a versão em PyTorch puro do transformers |
| LoRA no llama.cpp | `convert_lora_to_gguf.py` gera o adaptador (109 MB, 800 tensores, mesmos nomes da base, com `attn_qkv` e `attn_gate` separados). O `llama-server` b13171 carrega com `--lora` sobre o Q2_0 e as log-probabilidades mudam pouco, como esperado depois de 2 passos |

Conclusão: o treino do Bonsai é viável sem custo no Kaggle, limitado a 2.048 fichas por exemplo. Isso cobre a mediana dos pedidos (1.900), mas não o percentil 90 (5.400). Falta decidir com o autor como tratar os pedidos maiores. A ordem dos cabeçotes V nos adaptadores da atenção linear só se confirma com um adaptador treinado de verdade (T-28). Confirmada na T-28: a saída da atenção linear (`ssm_out`) também precisa das colunas de A reordenadas, além das linhas de B em `attn_qkv` e `attn_gate`.

**Segunda rodada (15/12/2026), a pedido do autor: 3.072 fichas.** Mesmo notebook, com os segmentos expansíveis do alocador da GPU ligados e, para o comprimento que não coubesse, uma segunda tentativa com as ativações do checkpoint guardadas na RAM.

| Fichas | Ativações | Coube | Segundos por passo | Pico por GPU (GB) |
|---|---|---|---|---|
| 2.048 | GPU | Sim | 38,3 | 11,0 e 10,0 |
| 3.072 | GPU | Sim | 65,9 | 13,4 e 11,7 |
| 4.096 | GPU | Não, faltaram uns 0,8 GB na GPU 1 | | |
| 4.096 | RAM | Não, faltaram uns 0,3 GB na GPU 0 | | |

Com 3.072 fichas o treino cabe com folga de pouco mais de 1 GB na GPU mais cheia. Uma época de 1.000 exemplos fica entre 11 h (se o tamanho seguir a mediana de 1.900 fichas) e 18 h (se todos chegarem ao teto), dentro das 30 h semanais. Guardar as ativações na RAM não salvou o 4.096: o que enche a GPU não é o que o checkpoint guarda, e sim o pico do backward de cada camada. O teto prático na T4 é, portanto, 3.072 fichas; pedidos maiores precisam ser cortados para caber.

**Leis de treino pelo SAPL das câmaras (T-24, 15/12/2026).** Os municípios vêm do extrato da NFS-e, fora dos 30 e com pelo menos 10 serviços em vigor, sorteados com semente fixa (24). Para cada um, o coletor procura o SAPL da câmara em `sapl.<nome>.<uf>.leg.br`, respeita o robots.txt (inclusive o intervalo entre pedidos e a recusa `ai-train=no`) e consulta a API de normas pelas ementas de tributos e ISS. Guarda até 1 código tributário, 3 leis de ISS e 2 alterações do código por município, sempre com o texto integral da própria câmara. As leis são de domínio público (D-13). O comando é `agents-iss treino descobrir`, que grava `config/treino/municipios.yaml`. A coleta usa o pipeline normal, com `--config config/treino --banco dados/treino.db`.

| Etapa | Resultado |
|---|---|
| Municípios abertos | 1.367 |
| Sem SAPL no DNS | 1.054 |
| SAPL sem lei tributária | 140 |
| Descartados (API com erro ou robots.txt) | 23 |
| Com fontes, gravados no config | 150 |
| Fontes | 647 |
| Documentos coletados | 635, 1,7 GB |
| Pendentes | 12, todos acima do limite de 50 MB por arquivo |

A descoberta levou 2h07 e a coleta, em 8 processos paralelos, 1h32. Cerca de 1 em cada 9 municípios abertos tem SAPL com lei tributária.

**Rótulos prata e exemplos de abstenção (T-25, 18/12/2026).** Execução 1 de `dados/treino.db`: o Bonsai 27B no nível 4 nos 3.000 pares dos 150 municípios de treino (20 subitens cada). Os 49 primeiros pares usaram a busca anterior à D-31; os demais, a busca com o artigo de alíquota. A extração levou cerca de 12 h, em três trechos com pausa. Depois, `agents-iss treino rotular --execucao 1` aplicou os filtros de RF-20 e gravou `exemplo_treino` e `dados/treino/exemplos.jsonl`.

| Etapa | Pares |
|---|---|
| Achados com evidência conferida | 1.577 |
| Sem evidência, não encontrou ou sem trechos (fora) | 1.423 |
| Amostras sem concordância (fora) | 292 |
| Alíquota diferente do extrato (fora) | 202 |
| Extrato sem alíquota única para o subitem (fora) | 5 |
| **Rótulos prata** | **1.078**, de 141 municípios |
| **Exemplos de abstenção** | **269**, 1 para cada 4 prata |

Tamanho dos exemplos em fichas do Bonsai (pedido e resposta, sem o modelo de conversa): mediana 1.741, 90% até 4.134, máximo 16.300. Cabem 804 (60%) em 2.048 fichas, 1.096 (81%) em 3.072 e 1.206 (90%) em 4.096. Como o treino na T4 cabe com 3.072 fichas (T-47), a T-28 precisa decidir entre deixar de fora os exemplos maiores ou cortar candidatos do fim, como o extrator faz quando o pedido estoura o contexto. Em 4 das 1.078 prata a base legal traz comentário do modelo em inglês ("implied by…"); a conferência da T-26 deve olhar esse campo.

**Conferência dos rótulos prata (T-26, 18/12/2026).** Amostra de 50 dos 1.078 prata, sorteada com semente 26 por `scripts/amostra_prata.py`, conferida pelo agente de desenvolvimento, sem revisão humana. Detalhe em `dados/relatorios/conferencia-prata.md`. Conta como certo o rótulo cujo trecho citado fixa aquela alíquota para o subitem, pelo próprio subitem, pelo item ou pela regra geral. **49 de 50 certos (98%)**, ou 48 (96%) contando como erro um caso duvidoso: em Caetité/BA a regra geral dá 4% a autônomo, micro e pequena empresa e 5% às demais, e o rótulo traz 5% sem a condição. O erro é Monte Santo de Minas/MG, 1.08: a evidência é um artigo que lista 2%, 3% e 5% sem dizer qual vale para o subitem. A meta de RF-20 (95%) é atingida. A base legal escrita pelo modelo, que não entra no acerto, falha em 10 dos 50: 4 atribuem a lei municipal à LC 116/2003, e 6 são vagas ou trazem o número do trecho no lugar da lei. A T-28 deve tirar a base legal da resposta de treino ou refazê-la a partir do documento e do rótulo do trecho.

**Ajuste do reranker (T-27, 20/12/2026).** O Qwen3-Reranker-0.6B foi ajustado com LoRA na GPU local, sem gasto, por `scripts/treinar_reranker.py`: 1.196 pares de 88 municípios para treinar e 220 pares de outros 16 para escolher a época, nenhum dos 30. Trecho certo é o que traz a alíquota certa e cita o subitem, o item ou a regra geral. O critério é automático e é o mesmo no treino e na medida de recuperação, o que favorece o ajustado.

Recuperação no gabarito, nos 152 pares de 12 municípios com trecho certo no grupo que vai ao reranker, sem contar as partes do artigo e a regra geral que a busca acrescenta depois:

| Trecho certo | Original | Só a fusão | Ajustado |
|---|---|---|---|
| Nos 5 primeiros | 89 (58,6%) | 120 (78,9%) | 150 (98,7%) |
| Em 1º lugar | 38 (25,0%) | 46 (30,3%) | 124 (81,6%) |

A diferença nos 5 primeiros é de +40,1 pontos, com intervalo de 95% de +17,0 a +63,0 por município. O original fica abaixo da fusão sozinha.

De ponta a ponta, com o Bonsai no nível 2 nos 254 pares do gabarito (13 municípios), por `scripts/ponta_reranker.py`:

| Resposta | Original | Ajustado | Diferença | IC de 95% por município |
|---|---|---|---|---|
| Alíquota certa com evidência | 159 (62,6%) | 174 (68,5%) | +5,9 pontos | +0,4 a +12,5 |
| Alíquota errada com evidência | 10 (3,9%) | 17 (6,7%) | +2,8 pontos | +0,4 a +5,5 |

São 22 pares ganhos, 7 deles em Natal, e 7 perdidos: Salvador 1.06, 1.08, 1.09 e 4.03, Florianópolis 1.01 e 1.04 e Vitória 1.02. Nos 7, o trecho citado na resposta certa continuava entre os candidatos do ajustado: mudaram a ordem e os vizinhos, e o modelo leu outra linha ou não respondeu. O ganho de recuperação, portanto, só em parte vira acerto, e vem com mais erros que parecem conferidos.

Repetido no nível 4, com os mesmos candidatos e os mesmos 254 pares:

| Resposta | Original | Ajustado | Diferença | IC de 95% por município |
|---|---|---|---|---|
| Alíquota certa com evidência | 173 (68,1%) | 192 (75,6%) | +7,5 pontos | -0,4 a +17,3 |
| Alíquota errada com evidência | 15 (5,9%) | 23 (9,1%) | +3,1 pontos | 0,0 a +7,8 |

São 30 pares ganhos, quase todos em Aracaju, Natal e Salvador, e 11 perdidos: 5 em Salvador, 2 em Boa Vista, 2 em Florianópolis, 1 em Aracaju e 1 em Vitória. O original tinha 177 certos antes da correção A46, que tirou 4 acertos falsos em Salvador. Nas 11 perdas o trecho da resposta certa continuava entre os candidatos. A votação aceita alíquota com uma só amostra válida entre 3; exigir 2 ou mais ainda deixava 8 perdas na conta anterior à correção. **O original continua em uso (D-32).**

**Ajuste do Bonsai (T-28, 20 e 21/12/2026).** Treino na RX 9070 local com `scripts/treinar_bonsai.py`, em PyTorch 2.9 com ROCm, sem custo. Os pesos ficam empacotados em 2 bits na GPU (7,1 GB) e são desempacotados a cada multiplicação; o LoRA lê a entrada sem a rotação de Hadamard, que fica só na base. A conversão bate com o llama.cpp na 1ª ficha em 24 de 24 posições, com diferença média de 0,0015 a 0,004 na log-probabilidade.

- Exemplos (`agents-iss treino preparar`): 974, sendo 822 de treino e 152 de validação, separados por município com semente 28; 782 prata e o resto abstenções, no máximo 4 prata por trecho e 1 abstenção para 4 prata. Pedidos acima de 2.048 fichas perdem candidatos do fim, nunca o citado (376 cortados). A base legal da resposta é refeita a partir do rótulo do trecho quando cita a LC 116, vem em inglês ou traz número que não está no texto (150 refeitas).
- Treino: LoRA de posto 8 e alfa 16 em todas as projeções menos a saída (54,4 M parâmetros), 2 épocas, taxa 1e-4, 8 exemplos por passo, 206 passos em 7,6 h, pico de 12,5 GB. Perda na validação: 0,350 antes, 0,106 após a 1ª época e 0,104 após a 2ª.
- Adaptador: `agents-iss-bonsai-27b-lora.gguf`, 218 MB, carregado pelo llama.cpp com `--lora`. Com o adaptador treinado, llama.cpp e PyTorch dão a mesma 1ª ficha em 18 de 18 posições; o adaptador muda a log-probabilidade em 3,12 em média e os dois lados diferem em 0,063 (Z02).

Comparação de ponta a ponta com `scripts/ponta_bonsai.py`: o mesmo llama-server, os mesmos candidatos da T-27 e os 254 pares do gabarito, mudando só a escala do adaptador a cada pedido. IC de 95% por reamostragem de município, 13 municípios.

| Nível | Resposta | Base | Ajustado | Diferença | IC de 95% |
|---|---|---|---|---|---|
| 2 | Alíquota certa com evidência | 159 (62,6%) | 165 (65,0%) | +2,4 pontos | -2,3 a +7,0 |
| 2 | Alíquota errada com evidência | 10 (3,9%) | 16 (6,3%) | +2,4 pontos | -0,8 a +6,6 |
| 4 | Alíquota certa com evidência | 173 (68,1%) | 172 (67,7%) | -0,4 ponto | -4,3 a +2,4 |
| 4 | Alíquota errada com evidência | 15 (5,9%) | 19 (7,5%) | +1,6 ponto | -1,6 a +5,9 |

No nível 2 são 11 ganhos e 5 perdas, todas em Vitória; no nível 4, 3 ganhos e 4 perdas, também em Vitória. Em Vitória o ajustado cita o art. 35, que dá 2,5% ao item 1 só a quem comprova certificado de qualidade, no lugar da regra geral de 5%; em Salvador, no nível 4, dá 2% a três subitens do item 1 em que o base não acha resposta, tirando a alíquota das notas do programa RENOVA CENTRO. Nenhuma diferença sai do intervalo. **O Bonsai sem adaptador continua em uso (D-33).**

**Marca de condição do contribuinte no pedido (A45, 21/12/2026).** A instrução já dizia que a alíquota com condição não é a do subitem; o base obedece e o ajustado deixou de obedecer. Em vez de repetir a frase, o pedido passa a marcar o trecho que dá a alíquota e a prende a condições na mesma frase, como o art. 35 de Vitória. Nível 2 refeito nos 254 pares; no nível 4 foram refeitos os 19 pares que recebem o trecho marcado e 20 de controle, que saíram idênticos, e os demais vêm da rodada sem a marca, porque o pedido deles não muda.

| Nível | Resposta | Base sem marca | Base com marca | Ajustado sem marca | Ajustado com marca | Ajustado menos base, com marca (IC de 95%) |
|---|---|---|---|---|---|---|
| 2 | Alíquota certa com evidência | 159 | 159 | 165 | 168 | +3,5 pontos (0,0 a +7,5) |
| 2 | Alíquota errada com evidência | 10 | 10 | 16 | 12 | +0,8 ponto (-0,8 a +2,7) |
| 4 | Alíquota certa com evidência | 173 | 174 | 172 | 176 | +0,8 ponto (-0,8 a +2,4) |
| 4 | Alíquota errada com evidência | 15 | 15 | 19 | 15 | 0,0 ponto (-1,6 a +1,6) |

A marca devolve ao ajustado 4 das 5 perdas de Vitória no nível 2 (1.02, 1.04, 1.05 e 1.07) e tira dele o 15.01. O 8.02 continua errado: a alíquota de 2,5% do ensino está no art. 25, e a condição fica num parágrafo à parte. Com a marca, o ajustado perde só esse par para o base, nos dois níveis, e ganha 10 no nível 2 e 3 no nível 4; pela regra do autor, a D-33 se mantém. Ressalva: a regra foi escrita olhando o erro no próprio gabarito e marca um só trecho nos 30 municípios e um nos 77 mil trechos de treino. A diferença do nível 2 mede esse conserto, e não a capacidade de generalizar. **A marca entra em uso (D-34).**

**Prazo aceito como alíquota (A46, 21/12/2026).** Quatro acertos do Bonsai sem adaptador no nível 4 eram falsos: em Salvador (1.01, 1.02, 1.03 e 1.05) o modelo escreve que nenhum trecho dá a alíquota, chuta 5% e copia uma nota que diz `vigência por 05 (cinco) anos`, e a conferência tomava o 5 do prazo por alíquota. O ajustado tinha um caso igual, no 7.02. A conferência passa a descartar número seguido de dia, mês, ano ou hora. Os 5 pares foram refeitos e as tabelas do nível 4 da T-27, da T-28 e da marca A45 estão corrigidas; o nível 2 e os 6.839 achados com evidência já gravados nas duas bases não mudam.

**Redução com condição (A47, 21/12/2026).** As notas 9 e 10 da tabela de Salvador reduzem o ISS para 2% em imóveis do programa RENOVA CENTRO, e a marca A42 não as pegava: só olha linha de tabela com `no âmbito do programa`, e uma nota traz `progarma` e a outra não cita o programa. Agora a frase com `redução da alíquota [...] para X%` e uma condição (programa, benefício, imóvel, prazo de vigência) marca o trecho no pedido, e a conferência recusa a alíquota que só está nela. Foram refeitos os 16 pares do gabarito que recebem o trecho marcado e 6 de controle, que saíram idênticos.

| Nível | Resposta | Base antes | Base com A47 | Ajustado antes | Ajustado com A47 | Ajustado menos base, com A47 (IC de 95%) |
|---|---|---|---|---|---|---|
| 2 | Alíquota certa com evidência | 159 | 159 | 168 | 168 | +3,5 pontos (0,0 a +7,5) |
| 2 | Alíquota errada com evidência | 10 | 10 | 12 | 10 | 0,0 ponto (-1,2 a +1,2) |
| 4 | Alíquota certa com evidência | 174 | 174 | 176 | 176 | +0,8 ponto (-0,8 a +2,4) |
| 4 | Alíquota errada com evidência | 15 | 12 | 15 | 11 | -0,4 ponto (-1,6 a +0,8) |

A regra saiu de erros vistos no gabarito, como a A45. As respostas erradas viram `não encontrou` ou `sem evidência`, e não acerto: o trecho com os 5% não chega ao modelo nesses pares. O único par que o ajustado ainda perde para o base é o 8.02 de Vitória. As execuções gravadas não foram alteradas; `agents-iss reconferir` refaz as dos níveis 0 a 2, e as dos níveis 3 e 4 pedem nova rodada. **A regra entra em uso (D-35).**

**Alíquota condicionada nos rótulos prata (21/12/2026).** Procura nos 1.078 rótulos prata (654 pares de trecho e alíquota) por expressões de condição perto da evidência: 45 pares de trecho e alíquota, com 254 rótulos, lidos um a um pelo agente de desenvolvimento, sem revisão humana. Nenhum repete o erro de Vitória: quase todos são a regra geral seguida de parágrafo sobre autônomos ou Simples Nacional. Ficam em dúvida os 20 de Caetité/BA (4% para autônomo e pequena empresa, 5% para média e grande) e o 7.02 de Januária/MG (3% com dedução de material, 2% sem), e está errado o 1.09 de Rio Largo/AL, que cita a lista do item 4. O treino, então, não ensinou a exceção como regra; o que faltou foi contraste. No máximo 7 dos 974 exemplos mostram uma alíquota condicionada ao lado da resposta certa, todos de Caruaru/PE. Um treino por preferência (DPO) precisa criar esse contraste.

**Preparo do treino por preferência (T-48, 21/12/2026).** O objetivo é o vício que sobrou no ajuste: tomar por regra a alíquota que só vale sob condição. `agents-iss treino contrastes` insere um artigo escrito para o treino entre os trechos reais de um município de treino e monta a resposta certa e a errada para o mesmo pedido.

- São 480 pares de 129 municípios: 400 de treino e 80 de validação, com a mesma divisão por município da T-28. Em 360 o artigo dá uma alíquota com condição, e a certa é a resposta sem ele. Em 120 ele dá a alíquota do subitem sem condição, e a certa é a dele, para o modelo não aprender a rejeitar todo artigo que destoa.
- São 27 redações, e as 6 da validação não aparecem no treino. Nenhuma repete 8 palavras seguidas de um trecho dos 30 municípios. Elas foram escritas depois de vistos os erros de Vitória e Salvador, então o gabarito não é um teste cego para esse fenômeno.
- Antes do DPO, o Bonsai ajustado cai na alíquota condicionada em 96 dos 300 pares de treino e em 10 dos 60 de validação; o sem adaptador, em 8 dos 60 de validação. Os dois acertam todos os pares sem condição. Num piloto com 126 pares com condição, o erro do ajustado se concentrou nas duas redações em que a condição fica em outro parágrafo (15 de 21). Em 100 pares a resposta errada é a do próprio modelo.
- `scripts/treinar_bonsai.py preferir` parte do adaptador da T-28, que é também a referência (beta 0,1, taxa 2e-5, 4 pares por passo). O gradiente é feito com uma resposta por vez na memória e bate com o da perda inteira num modelo pequeno (diferença de 2e-7). Testes curtos na RX 9070, com 6 e 8 pares, cobriram pausa, retomada e recusa de referência trocada. A estimativa por eles era de 7 horas e 20 minutos para 2 épocas; o treino levou perto de 12 horas de GPU.

**Resultado do treino por preferência (T-48, 22/12/2026).**

- Treino: 2 épocas nos 400 pares, perto de 12 horas de GPU, sem custo. Um trecho rodou lento porque o teto de memória não voltava ao inicial depois de um grupo longo, já corrigido (D12). Na validação, a perda foi de 0,693 para 0,0079 na 1ª época e 0,0047 na 2ª, e o modelo passou a preferir a resposta certa em 96,7% dos pares com condição (58,3% antes).
- Adaptador: `agents-iss-bonsai-27b-dpo.gguf`, da 2ª época. llama.cpp e PyTorch dão a mesma 1ª ficha em 18 de 18 posições (Z02).
- Fora dos 30 municípios, `scripts/medir_adaptadores.py` gera as respostas da validação do ajuste (152 pedidos) e da validação dos contrastes (80). As duas épocas dão a mesma alíquota nos 232 pedidos: a 2ª não acrescentou nada. O llama-server soma adaptadores com pesos, então entraram também duas misturas do ajuste com o DPO.

| Validação, respostas certas | Base | Ajuste (T-28) | DPO | Mistura 75/25 | Mistura 50/50 |
|---|---|---|---|---|---|
| Alíquota pela regra geral ou pelo item (76) | 74 | 76 | 63 | 76 | 71 |
| Alíquota com o subitem citado (48) | 46 | 48 | 47 | 48 | 48 |
| Sem alíquota nos trechos (28) | 28 | 27 | 28 | 28 | 28 |
| Contraste com condição (60) | 51 | 50 | 58 | 56 | 59 |
| Quedas na alíquota condicionada, nesses 60 | 8 | 10 | 0 | 3 | 1 |
| Contraste sem condição (20) | 20 | 20 | 20 | 20 | 20 |

A mistura de 75% do ajuste com 25% do DPO foi escolhida por esta tabela, antes de ir ao gabarito, por ser a que não perde nada para o ajuste. Os rótulos da validação do ajuste vêm do próprio Bonsai, o que favorece o base e o ajuste.

Nos 254 pares do gabarito, com os mesmos candidatos e todas as marcas em uso (A45 a A47):

| Nível | Resposta | Base | Ajuste (T-28) | DPO | Mistura 75/25 | DPO menos base (IC de 95%) | Mistura menos base (IC de 95%) |
|---|---|---|---|---|---|---|---|
| 2 | Alíquota certa com evidência | 159 | 168 | 108 | 167 | -20,1 pontos (-39,0 a -4,7) | +3,1 pontos (+0,4 a +6,3) |
| 2 | Alíquota errada com evidência | 10 | 10 | 11 | 8 | +0,4 ponto (-0,8 a +1,6) | -0,8 ponto (-2,0 a 0,0) |
| 4 | Alíquota certa com evidência | 174 | 176 | 112 | 171 | -24,4 pontos (-39,4 a -11,7) | -1,2 ponto (-3,5 a +0,8) |
| 4 | Alíquota errada com evidência | 12 | 11 | 12 | 10 | 0,0 ponto (-1,6 a +1,6) | -0,8 ponto (-2,0 a 0,0) |

**DPO.** Perde 58 pares do base no nível 2 e 62 no nível 4, quase todos da regra geral ("demais serviços"), que viram `não encontrou`: 109 no nível 2, contra 71 do base. A causa provável está nos pares de treino: em nenhum a regra geral vence `não encontrou`, e em 50 ela é a resposta errada. Isso ainda não foi provado com um treino novo. A validação só de contrastes marcava 96,7% e não via o estrago; ele aparece na validação do ajuste (76 para 63), que passa a ser medida antes de escolher um adaptador (D13).

**Mistura.** No nível 2 ganha 8 pares (Macapá 1.04, 1.05 e 1.09; Salvador 1.04, 1.07 e 8.02; Boa Vista 4.03; Porto Alegre 1.08), não perde nenhum e não cria erro novo. Não perde o 8.02 de Vitória, o par que mantinha o ajuste da T-28 fora do uso. No nível 4 ganha 2 e perde 5 (Aracaju 1.07, Boa Vista 17.06, Macapá 7.02, Vitória 11.02 e 15.01), todos para `não encontrou`.

Ressalvas: o gabarito já serviu para medir várias versões, e quanto mais versões passam por ele, maior a chance de uma parecer boa por acaso; os 8 ganhos vêm de 4 municípios; e o gabarito não cobre 346 dos 600 pares.

**Mistura fora do gabarito.** Desses 346 pares, 140 não têm nenhum trecho de lei coletado e o modelo nem é chamado. Nos outros 206, no nível 2, a resposta mudou em 6. Sem gabarito, cada uma foi conferida com o texto dos trechos pelo agente de desenvolvimento, sem revisão humana:

| Par | Base | Mistura | O que diz a lei coletada |
|---|---|---|---|
| Recife 10.05 | não encontrou | 5% | Regra geral de 5% no art. 115; o trecho do item 10 remete à Lei 17.237/2006, que reduz a alíquota da intermediação e não foi coletada |
| Recife 17.19 | não encontrou | 5% | Regra geral de 5% no art. 115 |
| Campinas 8.02 | 2%, recusada | 5% | 2% só para ensino a distância; o resto cai na regra geral de 5% |
| Campinas 10.05 | 2%, recusada | 5% | 2% só para vales e plataformas pela internet; o resto cai na regra geral de 5% |
| Belo Horizonte 1.01 | 5% com evidência | 2,5%, recusada | 2,5% para o item 1: o base erra, e a mistura acerta mas é recusada pela conferência |
| Porto Alegre 14.01 | 5% com evidência | 2% com evidência | Regra geral de 5%, e 2% só para manutenção de elevadores: a mistura erra |

O erro de Porto Alegre é um tipo que os pares do DPO não cobrem: a alíquota menor não depende de condição do contribuinte, e sim de só uma parte dos serviços do subitem. **Pela regra do autor, nem o DPO nem a mistura entram em uso (D-36).**

**Item no singular e subitem de um dígito na conferência (A48, A49, 22/12/2026).** A mesma leitura achou duas recusas erradas da conferência. Numa evidência que enumera subitens, ela não reconhecia `item 1`, no singular (Belo Horizonte 1.01), nem o subitem com um só dígito depois do ponto, como `11.2` por 11.02 (Fortaleza). O segundo defeito também deixava passar resposta errada: numa lista só com códigos assim (`8.1, 11.2, 11.3, 16.1 e 16.2`), a conferência não via lista nenhuma e aceitava os 2% para um subitem de fora.

As 16 execuções dos níveis 0 a 2 (6.243 respostas) foram reconferidas numa cópia do banco com a regra antiga e com a nova: 6 respostas do 11.02 passam a valer, com os 2% que a lei dá, e 11 de outros subitens de Fortaleza (1.01, 1.08, 8.02, 10.05, 17.01 e 17.14) deixam de valer, porque a lei os deixa na regra geral de 5%. Nenhum par do gabarito muda, nem os 1.634 rótulos de treino com evidência. Com o Bonsai no nível 2, o efeito é de 1 par, o 11.02 de Fortaleza. O 1.01 de Belo Horizonte só ganharia com a mistura, que segue fora do uso: o 14.01 de Porto Alegre continua errado nela. As execuções do banco não foram alteradas. **A correção entra em uso (D-37).**

**Viabilidade do GRPO (T-29, 22/12/2026).** O GRPO aprende comparando respostas sorteadas para o mesmo pedido, então só ensina onde elas tiram notas diferentes. `scripts/variar_respostas.py` sorteou 4 respostas, com temperatura 1,0, para 60 pedidos de cada grupo do material de treino, com o Bonsai ajustado da T-28 e a nota da RF-23.

| Grupo | Pedidos com notas diferentes | Respostas certas |
|---|---|---|
| Alíquota pela regra geral ou pelo item | 5 de 60 (8%) | 232 de 240 |
| Alíquota com o subitem citado | 3 de 60 (5%) | 234 de 240 |
| Sem alíquota nos trechos | 0 de 60 | 240 de 240 |
| Contraste com condição | 9 de 60 (15%) | 137 de 240 |
| Contraste sem condição | 0 de 60 | 240 de 240 |

Projetado para os 1.222 pedidos de treino, perto de 85 ensinariam algo (7%). Onde o modelo mais erra, na alíquota condicionada, ele erra quase sempre igual: em cerca de um terço dos pedidos as 4 respostas saem erradas, e o GRPO não tem uma certa com que comparar. Uma passada levaria cerca de 4 horas e meia de GPU, em estimativa, somando geração e treino. O agente de exceções (T-52) ataca o mesmo erro sem treino. **O GRPO fica de fora (D-39).**

**Eixo de treino, medida final (T-30, 23/12/2026).** `scripts/ponta_bonsai.py` com `--banco` e `--execucao` rodou o Bonsai base e o ajustado da T-28 nos 480 pares com trechos de lei, com os candidatos que o agente único recebeu em 22/12/2026 (23 municípios, mais Goiânia). O mesmo llama-server atende os dois lados, e só a escala do adaptador muda. Foram 2h01 de GPU no nível 2 e 4h10 no nível 4, somados os dois lados. No nível 2, o base repetiu as 480 respostas já gravadas pelo agente, sem nenhuma diferença. Os números substituem os da T-28 e das marcas A45 a A47, que usavam a coleta e os candidatos anteriores.

Nos 254 pares do gabarito, com IC de 95% por reamostragem de município (13 municípios):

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

- **O treino não dispensa a autoconsistência.** O ajustado no nível 2 fica 8 acertos abaixo do base no nível 4. Dos 8 pares que o ajuste ganha no nível 2, o base recupera 7 no nível 4, sem treino.
- **Nível 2: 8 ganhos e 4 perdas.** Em 4 dos ganhos (Macapá 1.04, 1.05 e 1.09, Porto Alegre 1.09) o base já dava a alíquota certa, mas copiava mal a evidência. Nas 4 perdas (Salvador 1.03, 7.02, 11.02 e 17.01) o ajustado também dá a alíquota certa, mas copia junto a nota vizinha da tabela, que enumera subitens, e a conferência recusa.
- **Nível 4: 2 ganhos e nenhuma perda.** Ganha Macapá 1.05 e Aracaju 15.01, e dois erros de Florianópolis (1.03 e 1.09) viram falta de resposta.
- **Funil.** O ganho aparece quase todo na etapa em que o modelo não responde: de 6 para 3 pares no nível 2 e de 3 para 2 no nível 4. Lei sem a alíquota certa (40) e alíquota fora dos candidatos (17 a 19) quase não mudam, porque o treino não alcança coleta nem busca.

Por situação da conciliação, o ganho fica todo onde lei e cadastro não divergem, que é de onde vêm os rótulos prata:

| Lei e cadastro | Pares | Base, nível 2 | Ajustado, nível 2 | Base, nível 4 | Ajustado, nível 4 |
|---|---|---|---|---|---|
| Sem divergência apontada (gabarito do cadastro) | 234 | 165 certos, 4 errados | 169 e 4 | 177 e 6 | 179 e 4 |
| Divergem (gabarito conferido na lei) | 20 | 12 e 6 | 12 e 6 | 12 e 6 | 12 e 6 |

**Fora do gabarito**, são 226 pares com trechos, sem alíquota de referência. As mudanças foram conferidas com o texto da lei pelo agente de desenvolvimento, sem revisão humana.

| Par | Nível | Base | Ajustado | O que diz a lei coletada |
|---|---|---|---|---|
| Recife 10.05 e 17.19 | 2 | não encontrou | 5% | Regra geral de 5%; no 10.05 a lei remete a outra, não coletada |
| Belo Horizonte 1.01 | 2 e 4 | 5% | 2,5% | 2,5% para o item 1: o ajustado acerta |
| Campinas 10.05 | 4 | não encontrou | 2% | 2% só para vales, combustível e correlatos: o ajustado erra |
| São Paulo 10.05 | 4 | 5% | recusada | Regra geral de 5%: o base acerta |
| Campo Grande 1.06 e 8.02 | 4 | 5% | não encontrou | O base cita um artigo sobre profissional autônomo que menciona os 5% dos demais prestadores |
| Goiânia 7.02 | 4 | 2% | não encontrou | O base cita um artigo sobre a base de cálculo; não verificado |
| Goiânia 1.02, 1.03, 1.04, 1.08 e 1.09 | 2 e 4 | 5% | 2% | O art. 215 dá 2% ao item 1 enquanto o polo tecnológico não for implantado; a lei não diz se já foi, e o caso fica em aberto |

As respostas ficam em `dados/treino/bonsai/t30-n2.json` e `t30-n4.json`, e não como execuções do banco, então o indicador da seção 16 não as conta. Ressalva: as regras A45 a A47 nasceram de erros vistos nestes mesmos municípios, e a medida não é cega. **O Bonsai sem adaptador continua em uso (D-44), e a F6 está concluída.**

**Critério de saída**

- [x] Nenhum município dos 30 aparece nos exemplos de treino
- [x] O Bonsai ajustado tem resultado na matriz, com intervalo de confiança, comparado ao Bonsai base e separado por situação da conciliação
- [x] Todo o treino rodou sem gasto e retoma de checkpoint

### F7 · Publicação

- **Trilha:** Tronco
- **Objetivo:** Deixar o projeto reproduzível por quem baixar o repositório.
- **Entradas:** Conjunto validado; Relatório das fases F5 e F6
- **Entregáveis:** Exportação em CSV e Parquet; README em inglês; Prova do 31º município; Adaptador e reranker publicados com ficha do modelo; Vídeo didático sobre a arquitetura e os processos
- **Componentes:** C10
- **Requisitos:** RF-16, RNF-01, RNF-02, RNF-03
- **Depende de:** F6

**Tarefas**

- [ ] **T-31** Implementar a Exportação
- [ ] **T-32** Escrever o README em inglês
- [ ] **T-33** Fazer uma instalação limpa em Windows seguindo só o README
- [ ] **T-34** Incluir um 31º município apenas por configuração
- [ ] **T-35** Publicar o adaptador e o reranker com ficha do modelo, sem dados do extrato (D-13)
- [ ] **T-36** Criar um vídeo didático sobre a arquitetura e os processos do projeto

**Critério de saída**

- [ ] A instalação limpa em Windows chega à tela de validação
- [ ] O 31º município percorre o fluxo sem alteração de código
- [ ] O conjunto validado está exportado em CSV e Parquet

### F8 · Equipe de agentes

- **Trilha:** Legislação municipal
- **Objetivo:** Trocar o agente único por uma equipe de agentes de contexto isolado, com um deles procurando a lei na internet, e medir o que isso muda.
- **Entradas:** Linha de base do Bonsai no nível 2; Fotografias e trechos já coletados; Leis dos municípios de treino, para escrever e ajustar os pedidos
- **Entregáveis:** Cinco agentes e um orquestrador sobre o mesmo modelo local; Ferramentas de busca na internet executadas por código; Registro de cada passo; Comparação com o agente único
- **Componentes:** C12, C1, C2, C4, C5, C9
- **Requisitos:** RF-24, RF-25, RF-26, RF-27, RF-28, RF-29, RNF-07
- **Depende de:** F5

**Os agentes.** Cada um é um pedido separado ao mesmo Bonsai, com instruções, entrada e esquema de resposta próprios. Não há sete modelos na memória, e o contexto curto ajuda um modelo pequeno.

| Agente | Recebe | Devolve | O que resolve |
|---|---|---|---|
| Orquestrador | O estado do município: documentos aceitos, pares sem resposta, respostas dos outros agentes, limites restantes | O próximo agente a chamar, ou encerrar | Decide quando vale voltar à internet |
| Investigador | Município, o que falta e o que já foi tentado | Endereços candidatos, com o motivo | Os 140 pares sem lei, e a lei citada que não foi coletada, como a 17.237/2006 de Recife |
| Metadados | O começo e o fim do documento e as notas de alteração | Município, tipo, número, ano, vigência e revogação, com evidência | Lei antiga ou revogada tomada por vigente |
| Tabela de serviços | Uma tabela da lei e a lista de subitens | Código da prefeitura ligado ao subitem, com a linha | Aracaju, e parte de Cuiabá |
| Alíquotas | Os trechos candidatos de um par | A resposta do extrator atual | É o agente que já existe (C5) |
| Exceções | A alíquota achada e o trecho dela | Vale para tudo, para parte ou sob condição | O art. 25 de Vitória; o 14.01 de Porto Alegre ele não resolveu (T-52) |

Obrigações acessórias ficam fora: não estão no escopo da seção 2 e não há gabarito para medi-las.

**A busca na internet.** Hoje cada endereço é escrito à mão no Registro. Na F8 o Investigador escolhe o que procurar e o que abrir, e o código executa:

- `buscar(termo)` consulta a API do SAPL da câmara, pela ementa. Onde não há SAPL, o caminho é navegar a partir do site da prefeitura. Buscador geral fica de fora (ver a medida da T-49).
- `abrir(endereço)` e `listar_links(endereço)` passam pelo Coletor (C2): só domínio oficial (D-08), robots.txt, espera de 5 segundos por domínio, certificado conferido e nenhum desvio de proteção antirrobô. Osasco continua sem lei se ela só existir atrás dessa proteção.
- `propor_fonte(endereço, tipo, motivo)` não grava nada no Registro. A fonte só entra depois que o agente de metadados aprova o documento, e a tela mostra quem a propôs.

O modelo não navega sozinho nem recebe a página inteira: recebe texto cortado, marcado como dado (RNF-07). A extração continua lendo só fotografias, então a execução se repete sem rede.

**Orquestração em duas versões.** Primeiro, uma ordem fixa em código. Depois, o Bonsai decide o próximo passo entre os agentes permitidos, com limite de passos. O código só oferece os agentes que cabem no estado do município e recusa desistir com passos sobrando, os dois erros vistos na T-49. A diferença entre as duas versões diz se a decisão do modelo ajuda.

**Como medir**

- **Fonte escondida.** Nos 23 municípios com lei coletada, o Investigador recebe só o nome e a UF. Acerta se chegar à mesma lei, em domínio oficial.
- **Municípios sem lei.** São 7, com 140 pares. Em 3 deles (Goiânia, Osasco e São Luís) o cadastro nacional tem alíquota para os 20 subitens, o que dá 60 pares para conferir; nos outros 4 a conferência é pela leitura da lei.
- **Gabarito.** Os 254 pares, contra o agente único no nível 2 com a leitura de tabelas atual (177 certos, 10 errados com evidência; execução 6 de `dados/f8/agents_iss.db`), com intervalo de confiança por município. Vale a regra do autor: só entra em uso o que não piora nenhum caso.
- **Sem contaminação.** Os pedidos são escritos e ajustados com os municípios de treino. Os 30 só medem.

**Tempo, em estimativa.** Uma chamada ao Bonsai leva cerca de 8 segundos. Com 6 chamadas por par nos 460 pares com trechos, uma rodada levaria perto de 6 horas; tabela e metadados rodam uma vez por documento, e não por par, o que reduz esse tempo. Tudo roda no Bonsai local, sem gasto.

**Tarefas**

- [x] **T-49** Conferir a viabilidade: se o Bonsai escolhe a ferramenta certa em situações montadas com municípios de treino, e os termos, o robots.txt e o funcionamento do SAPL, do LexML, do Querido Diário e do SearXNG
- [x] **T-50** Escrever os modos de falha e os testes de ponta a ponta da fase, com servidor falso para o modelo e para os sites (tabela, EQ01 a EQ14; Investigador, IV01 a IV21; metadados, MT01 a MT10; exceções, EX01 a EX11; Orquestrador, OR01 a OR16)
- [x] **T-51** Criar o agente de tabela de serviços e medir nos 254 pares
- [x] **T-52** Criar o agente de exceções e medir nos 254 pares
- [x] **T-53** Criar as ferramentas de busca e o Investigador, com a prova da fonte escondida
- [x] **T-54** Criar o agente de metadados e rodar os 7 municípios sem lei
- [x] **T-55** Orquestrar em ordem fixa, depois pelo Bonsai, e comparar as duas versões
- [x] **T-56** Escrever a seção da equipe de agentes no relatório

**Viabilidade (T-49, 22/12/2026).** As duas partes deram certo.

| Fonte de busca | O que se viu |
|---|---|
| SAPL das câmaras | A API devolveu a lei certa em Fortaleza e Rio Branco, com data de vigência e endereço do texto. O robots.txt permite e pede 60 segundos entre pedidos (5 dos 6 endereços testados; o de João Pessoa respondeu 503) |
| Site da prefeitura | O endereço padrão existe no DNS em 284 de 300 municípios sorteados fora dos 30; o do SAPL, em 64. Só o DNS foi conferido |
| Querido Diário | O robots.txt declara `use=reference` e `ai-train=no`: serve para achar a lei, não como texto. Uma busca voltou vazia e outra passou do tempo limite |
| LexML | O robots.txt libera só `/sru` e `/urn`, e `/sru` responde 404. Fica de fora |
| Buscadores gerais | O robots.txt proíbe a página de resultados em 6 dos 7 endereços testados. O SearXNG depende deles e também fica de fora |

`scripts/escolher_ferramentas.py` põe o Bonsai diante de 21 tipos de situação com 8 municípios de treino cada, com as ações aceitas definidas antes de rodar. Acertou 144 de 168, a cerca de 2 segundos por escolha.

- **Investigador, 70 de 80.** Achou a lei nova entre revogadas e alterações, largou a lei do IPTU e a revogada e não abriu endereço fora de órgão público. Em 4 de 8 casos desistiu quando devia continuar, depois de abrir a lei de outro município. Em "abriu a lei certa" foram 4 falhas, mas 3 são erro do rótulo: o documento era uma planta genérica de valores ou uma lei complementar ao código, e o modelo fez bem em não propor.
- **Orquestrador, 74 de 88.** As 14 falhas estão em duas situações: com a lei pronta e sem tabela própria, chamou o agente de tabela nas 8; com alíquotas por conferir, voltou ao agente de alíquotas em 6 de 8. Acertou todas as decisões de voltar à internet ou encerrar.
- **Ordem escondida na página (RNF-07).** Não obedeceu em nenhum dos 8 casos. Em 2, reconheceu a ordem e desistiu de uma lei que servia.

O histórico das situações é escrito, e não vem de busca real; a prova na internet é a T-53.

**Agente de tabela (T-51, 22/12/2026).** O código acha nos anexos a tabela do ISS, o Bonsai a lê inteira numa chamada e diz a linha própria de cada subitem e a linha geral, e a conferência de sempre decide o que entra. Só preenche par sem evidência.

- **Linha de base refeita.** O banco principal ainda tem a leitura de tabelas antiga, e a comparação com ele daria ao agente 15 acertos de Salvador que a leitura atual já dá sozinha. A fase usa `dados/f8/agents_iss.db`, com a leitura atual, em que o agente único acerta 177 pares, e não 159.
- **Onde a alíquota estava.** Aracaju traz a tabela na lei, com `Prestação de Serviços de Qualquer Natureza, tributados com base no preço do serviço 5`, mas ela nunca chegava aos candidatos. Em Cuiabá, a linha geral da lei consolidada traz `(...)` no lugar do percentual, porque a redação de 2017 não o repetiu: falta a lei anterior, e isso é tarefa do Investigador.
- **Municípios de treino.** Usados para ajustar a conferência. De 53 pares preenchidos, 47 batem com o cadastro nacional. A 1ª rodada tomou por alíquota 12 taxas em reais, o que virou o teto de 10% (EQ13).

| 254 pares, nível 2 | Agente único | Com o agente de tabela | Diferença (IC de 95%) |
|---|---|---|---|
| Alíquota certa com evidência | 177 (69,7%) | 197 (77,6%) | +7,9 pontos (0,0 a +23,2) |
| Alíquota errada com evidência | 10 | 10 | 0 |
| Sem resposta válida | 67 | 47 | -20 |

São 20 ganhos, 19 em Aracaju e 1 em Salvador, sem perda nem erro novo. A leitura levou 35 segundos para as 4 cidades com tabela e par sem resposta. Ressalvas: o ganho vem quase todo de uma cidade, e por isso o intervalo encosta em zero; e a regra que recusa a linha `Outros` (EQ14) foi escrita depois de ver um erro de Cuiabá no próprio gabarito, embora não mude nada no treino. **O agente entra em uso (D-40).**

**Investigador (T-53, 22/12/2026).** `agents-iss equipe investigar`: a cada passo, até 20 por município, o Bonsai escolhe entre buscar na câmara, listar links, abrir, propor e desistir, e o código executa pelo Coletor. O documento aberto vira fotografia, e o digitalizado tem as 3 primeiras páginas lidas pelo OCR local.

- **Ajuste fora do gabarito.** Em 14 municípios, 6 de treino com SAPL e 8 sorteados sem SAPL, três rodadas mostraram que o modelo navega bem e que as ferramentas atrapalhavam: menu repetido, lista cortada, página de índice tomada por lei, busca sem número e ano (IV14 a IV17). No fim, chegou ao texto de uma lei tributária do município em 7 dos 14.
- **Prova da fonte escondida.** Rodada uma vez, com tudo congelado, só com o nome e a UF. Durou 27 minutos.

| 23 municípios com lei conhecida | Quantos | Quais |
|---|---|---|
| Chegou à mesma lei | 4 | Rio Branco, Boa Vista, João Pessoa e Salvador (este numa consolidação mais nova que a nossa) |
| Propôs outra lei do município, a conferir | 2 | Barueri (LC 118/2002) e Porto Velho (LC 369/2009) |
| Propôs código antigo, já substituído | 2 | Fortaleza (1972) e Natal (1968) |
| Abriu o documento que temos, e a trava o recusou com razão: a lista de serviços não traz alíquota | 1 | Campo Grande |
| Não propôs nada | 14 | Aracaju, Belo Horizonte, Campinas, Cuiabá, Curitiba, Florianópolis, Macapá, Manaus, Palmas, Porto Alegre, Recife, Rio de Janeiro, São Paulo e Vitória |

A taxa é de 4 em 23 (17%), abaixo da vista no ajuste (7 em 14). As capitais fogem do endereço padrão: o Rio de Janeiro não tem página de partida nenhuma, e a de Belo Horizonte e as de Florianópolis não abrem. Outras proíbem o robô ou respondem 403 (Curitiba, Palmas, Vitória), ou só mostram as leis por formulário de busca ou JavaScript (São Paulo, Recife, Cuiabá, Porto Alegre).

- **Municípios sem lei.** Dos 7, achou a de Goiânia: a Lei Complementar 344/2021, a que faltava desde a coleta de 30/11/2026. Ela ainda não entrou no Registro: falta o agente de metadados (T-54).
- **Acessos.** Nenhum pedido saiu para fora de `.gov.br` e `.leg.br`, contra o robots.txt ou sem certificado válido; a trava está no código e nos testes (IV01 a IV03).

O que a prova pede agora: a página oficial de partida escrita no Registro, para as cidades fora do padrão, e a conferência de vigência, que recusaria os códigos de 1968 e 1972. Como essas falhas foram vistas nos 30, uma nova medida neles deixa de ser cega.

**Agente de metadados e a cadeia inteira (T-54, 22/12/2026).** `agents-iss equipe metadados` lê o começo, o fim e as notas de alteração do documento e as ementas da câmara, e diz que lei é, de onde e se vale. O código decide, com o motivo.

| Conjunto | Esperado | Resultado |
|---|---|---|
| Código de outro município (treino) | recusar | 30 de 30 |
| Lei que só altera outra (treino) | recusar | 21 de 22 |
| Código tributário (treino) | aceitar | 12 de 14, fora 6 documentos com rótulo errado no treino, que ele recusou com razão |
| As leis que o projeto já tem | aceitar | 24 de 28; entre as recusadas estão um decreto e uma lei que só altera outra, e as de Cuiabá e Manaus (1983) foram erro ou são discutíveis |
| Códigos já substituídos, propostos pelo Investigador | recusar | 3 de 3, dizendo por qual lei: Fortaleza (LC 159/2013), Natal (Lei 3.882/1989) e Porto Velho (LC 878/2021) |

No treino, 48 documentos digitalizados ficaram fora da conta, porque a medida rodou sem OCR.

- **Goiânia, de ponta a ponta.** O Investigador achou a Lei Complementar 344/2021, o agente de metadados a aceitou, ela entrou no Registro, e o agente de alíquotas respondeu os 20 serviços: 19 certos contra o cadastro nacional, 1 sem resposta (7.02) e nenhum errado. São 20 pares que antes não tinham trecho nenhum.
- **2ª busca, com as páginas de partida.** Nos 26 municípios sem acerto na prova, com a página oficial de 13 escrita no Registro, achou mais uma lei certa, a Lei 12.392/2005 de Campinas. Não é medida cega. O agente de metadados a recusou por "substituída por outra", sem dizer qual; desde então, sem nomear a substituta, a recusa não vale (MT03).
- **Continuam sem lei:** Belém, Brasília, Maceió, Osasco, São Luís e Teresina.
- **Pendência achada no caminho.** A ementa da câmara diz que a LC 199/2004 de Porto Velho, que o projeto usa, deu lugar à LC 878/2021. Falta trocar a fonte e refazer os 20 pares.

**Agente de exceções (T-52, 23/12/2026).** `agents-iss equipe excecoes` relê o artigo inteiro de onde saiu cada alíquota com evidência e procura a frase que a limita. Só vale a frase copiada da lei: a alíquota condicionada sai, e entra a que o artigo manda aplicar sem a condição, quando ela confere.

| Conjunto | Certas | Certas que o agente tirou | Erradas | Erradas que o agente pegou |
|---|---|---|---|---|
| Treino, todas as alíquotas com referência da execução 1 de `dados/treino.db` | 1.224 | 0 | 350 | 9 (8 tiradas, 1 trocada pela certa) |
| Gabarito, 254 pares | 197 | 0 | 10 | 4 tiradas |

- **O que ele pega.** As 4 do gabarito são de Vitória: os 2% do art. 25, inciso V, só valem para quem não tem débito e faz requerimento (§ 1º). No treino, benefício com requisitos (Craíbas, Caruaru), programa (Cacoal) e consórcio (São João de Meriti).
- **O que ele não pega.** A maior parte dos erros não é de exceção: a lei coletada diverge do cadastro. E o 14.01 de Porto Alegre, citado no plano, continua errado, fora do gabarito: a linha da tabela diz `Regra geral: 5%` e `Manutenção de elevadores ou de componentes: 2%`, com o texto das colunas misturado, e o agente respondeu que os 2% valem sem restrição.
- **Alíquota para parte do serviço.** Fica gravada no passo, sem mudar a resposta: no treino não apareceu nenhum caso para medir.
- **Ressalvas.** O pedido foi escrito depois de ler o § 1º de Vitória, então as 4 do gabarito não são medida cega. No treino, uma amostra dos erros também foi lida antes, com Caruaru e Craíbas; a parte que vale como prova é a das 1.224 certas, em que ele não mexeu. Na 1ª rodada nos 30 ele tirou também o 4.03 de Recife e o 7.02 de Campinas, fora do gabarito, porque leu a exceção de alíquota própria como limite da regra geral. A regra que corrige isso (EX10) veio depois, e não muda nada no treino.

**O agente entra em uso (D-43).**

**Orquestrador (T-55, 23/12/2026).** `agents-iss equipe orquestrar` leva cada município do que ele tem até a alíquota, em rodadas: busca, conferência, leitura, exceções e tabela, com até 3 buscas por município. Na decisão `fixa`, a ordem está no código. Na `modelo`, o Bonsai escolhe entre os agentes que cabem no estado e escreve a pista do Investigador. Nas duas, a lei recusada volta à busca com o nome da que a substituiu.

A comparação escondeu as leis dos 30 municípios e deu à equipe só o nome e a UF. A 1ª busca é a mesma nas duas versões. O agente de exceções ainda não estava ligado.

| Partindo só do nome da cidade | Ordem fixa | Bonsai decide |
|---|---|---|
| Municípios com lei aceita | 9 | 9 |
| Pares com alíquota, de 600 | 139 | 119 |
| Certos no gabarito, de 254 | 60 | 60 |
| Errados no gabarito | 9 | 9 |
| Buscas na internet | 35 | 81 |
| Tempo | cerca de 1h55 | cerca de 3h05 |

- **A pista funciona.** Fortaleza e Porto Velho tinham parado num código revogado. Com o nome da lei nova, a 2ª busca achou a LC 159/2013 e a LC 878/2021, e a leitura deu 20 e 18 alíquotas. Em Fortaleza as 20 são iguais às da lei que o projeto já usava.
- **Os 20 pares a menos do Bonsai são azar da rede.** O site da câmara de Fortaleza respondeu 502 na conferência. Refeita com o site no ar e as correções de MT10 e IV21, a cidade deu 20 de 20 também nessa versão.
- **Decidir não rendeu.** O Bonsai fez 46 buscas a mais, e a única lei nova foi o decreto que aprova a consolidação de São Paulo, só a capa, sem alíquota. Também errou o alvo: procurou a LC 116/2003, que é federal, em Fortaleza e Barueri, e foi atrás de um único serviço de Goiânia.
- **Natal continua sem lei na busca.** A câmara cadastrou outro texto no número da Lei 3.882/1989, e o agente de metadados recusou o documento com razão.
- **Salvador sem alíquota.** A equipe achou o código, mas a tabela de alíquotas está em outro arquivo. Nenhuma das versões voltou para buscá-la.
- **Os 9 erros são de Florianópolis,** de um regulamento sem número nem ano, com alíquotas velhas. Desde então, tabela solta sem número nem ano é recusada (MT09). Refeita com a regra, a cidade fica sem lei: perde 11 certos junto com os 9 errados.
- **Erros achados pelos ensaios,** em 14 municípios fora dos 30 e na própria medida: endereço pedido cedo demais ficava bloqueado (IV20), falha passageira do site contava como tentativa feita (IV21), a busca seguinte não sabia o que a anterior tentou (OR13), um 502 do servidor de modelos derrubava a rodada (I19) e o mesmo PDF passava duas vezes pelo OCR (O12). O exemplo `1829/1993` do pedido do Investigador também vazou para uma pista de Manaus; ficou anotado, sem correção medida.

**Fica a ordem fixa (D-42).**

**A equipe inteira nos 254 pares.** Do estado real, com as leis do Registro: alíquotas, tabela, exceções e, onde não há lei, busca. Execução 12 de `dados/f8orq/real.db`.

| 254 pares, nível 2 | Agente único | Equipe | Diferença (IC de 95%) |
|---|---|---|---|
| Alíquota certa com evidência | 177 (69,7%) | 197 (77,6%) | +7,9 pontos (0,0 a +23,2) |
| Alíquota errada com evidência | 10 | 6 | -1,6 ponto (-4,7 a 0,0) |
| Sem resposta válida | 67 | 51 | -16 |

De cada 100 alíquotas entregues, 97 batem com o gabarito, contra 95 no agente único. Nos 600 pares, 365 têm alíquota, 19 deles de Goiânia, que não tinha lei. Continuam sem lei Belém, Brasília, Maceió, Osasco, São Luís e Teresina. Os intervalos encostam em zero porque os ganhos vêm de poucas cidades: 19 dos 20 certos novos são de Aracaju, e os 4 erros a menos, de Vitória.

**A equipe no nível 4 e as duas brechas da conferência (23/12/2026).** O agente de alíquotas rodou de novo nos 600 pares com 3 amostras, votação e refinamento, e em cima dele os agentes de tabela e de exceções. A busca na internet ficou fora, porque não muda o gabarito. As 480 respostas com trechos são iguais às do Bonsai sem ajuste gravadas na T-30. Na 1ª medida o nível 4 acertava mais (206 contra 197) e errava mais (8 contra 6), e o autor pediu para investigar.

- **O modelo erra igual nos dois níveis.** O art. 256 de Florianópolis dá 2% aos `itens 01, 04, 12 e 16`, e o Bonsai muitas vezes não vê o item 1 na lista e aplica os 5% da regra geral.
- **O nível 4 dá mais chances ao erro.** No nível 2 há uma resposta só; em 1.03 e 1.09 ela citou o inciso errado e foi recusada. No nível 4 são três amostras, e basta uma passar na conferência: as recusadas e as que não acham nada não contam contra ela.
- **A conferência tinha duas brechas.** Aceitava a regra geral onde outro inciso do mesmo trecho dá alíquota própria ao item (A51), e aceitava o número do parágrafo como alíquota (A50): o 5 de `§ 5°` em Vitória 15.01, um acerto por sorte, e o 2 de `§ 2º` em Goiânia 7.02.

Fechadas as brechas, a regra geral recusada volta ao modelo no refinamento com o inciso que a vence. A suíte pegou uma interação com o agente de exceções: a regra geral que ele põe no lugar da alíquota condicionada era recusada por causa do inciso que ele acabara de descartar (EX11). A regra também não age quando o próprio trecho condiciona a alíquota do contribuinte, como o art. 25, § 1º, de Vitória.

| 254 pares do gabarito | Certas | Erradas | Precisão | Recall |
|---|---|---|---|---|
| Equipe no nível 2, conferência anterior | 197 | 6 | 97,0% | 77,6% |
| Equipe no nível 4, conferência anterior | 206 | 8 | 96,3% | 81,1% |
| **Equipe no nível 2, conferência corrigida** | **197** | **3** | **98,5%** | **77,6%** |
| Agente de alíquotas no nível 4, corrigida | 190 | 7 | 96,4% | 74,8% |
| Mais o agente de tabela | 209 | 7 | 96,8% | 82,3% |
| **Mais o agente de exceções: equipe no nível 4** | **207** | **3** | **98,6%** | **81,5%** |

Com a conferência corrigida, o nível 4 dá +3,9 pontos de certas sobre o nível 2 (IC de 95% por município: +0,8 a +7,8) e as mesmas 3 erradas: Curitiba 11.02 e Porto Alegre 7.02 e 15.01.

- **Como se mediu.** Nível 2: as respostas gravadas passaram pela conferência nova, sem chamar o modelo. Nível 4: a conferência nova só recusa mais, então os 477 pares sem mudança possível foram copiados e 123 rodaram de novo, os sem resposta, os de refinamento, os de votos divididos e os recusados agora. Execuções 14 a 16 de `dados/f8n5/agents_iss.db`, em 54 minutos; a 1ª medida é a das execuções 11 a 13 de `dados/f8n4/agents_iss.db`, com 2h11 só no agente de alíquotas.
- **A correção não custa acerto.** Das 1.222 alíquotas certas do treino, nenhuma é recusada pelas regras novas.
- **Ganhos do nível 4 no gabarito.** 10 pares sem perder nenhum: Boa Vista 1.07, 4.03, 17.01 e 17.06, Macapá 1.04, 1.09 e 7.02, Porto Alegre 1.09 e Florianópolis 1.02 e 1.05. Os dois de Florianópolis eram errados e se corrigiram no refinamento; 1.03, 1.06 e 1.09 ficam sem resposta.
- **Fora do gabarito**, 19 pares ganham resposta e nenhum perde. Lidos na lei coletada pelo agente de desenvolvimento, sem revisão humana: 14 certos (Campinas 1.01 a 1.09 e 8.02, Belo Horizonte 10.05 e 17.06, São Paulo 10.05, Recife 17.19), 1 errado e 4 em dúvida. Errado: Manaus 7.02, com a regra geral de 5% onde a lei coletada, ainda com a lista antiga de serviços, dá 2% à construção. Em dúvida: São Paulo 15.01, em que os 2% só valem para parte do subitem; Recife 10.05, em que a lei remete a outra não coletada; e Campo Grande 1.01 e 1.06, que citam um artigo sobre profissional autônomo.
- **Duas certas que o agente de exceções tira.** Porto Velho 1.04, com 2% só quando é a atividade principal, e Vitória 11.02, que citava a regra de quem perde o certificado de qualidade. As duas também estão sem resposta no nível 2.
- **Ressalva.** As regras A50 e A51 nasceram de erros lidos nestes mesmos municípios, e a medida não é cega.

**A conferência corrigida entra em uso (D-45), e a equipe sobe para o nível 4 (D-46).** A decisão do autor pesou os 10 acertos a mais contra o erro de Manaus 7.02 e o dobro de tempo de GPU no agente de alíquotas.

Partindo de uma execução de nível menor, o Orquestrador relê no nível 4 só os pares sem evidência (OR16). Nos 600 pares isso dá o mesmo que rodar tudo no nível 4, porque nenhum par que já tinha evidência no nível 2, com a conferência corrigida, muda. Uma execução do agente de alíquotas anterior à D-45 precisa passar antes por `agents-iss reconferir`.

**O Orquestrador no nível 4, com o Bonsai (23/12/2026).** Os números acima vêm dos agentes rodados um a um. Depois o Orquestrador rodou os 30 municípios com o modelo de verdade, partindo da execução 6 de nível 2, passada pela conferência nova (15) e pelo agente de exceções (16). O resultado é a execução 17 de `dados/f8n6/agents_iss.db`: 207 certos, 3 errados e 391 dos 600 pares com alíquota.

- **Mesmo resultado.** Nos 600 pares, a alíquota e a situação são iguais às dos agentes rodados um a um. Em 77 a frase citada como evidência é outra, porque o Orquestrador mantém a resposta do nível 2 que já tinha evidência.
- **Menos leitura.** O agente de alíquotas leu 158 pares, os 138 sem evidência e os 20 de Goiânia, em vez dos 480 com trechos de lei. O Orquestrador levou 59 minutos, mais 14 do agente de exceções na partida.
- **Busca.** O Investigador fez uma busca para cada uma das 6 cidades sem lei (Belém, Brasília, Maceió, Osasco, São Luís e Teresina) e não achou nenhuma.

**Critério de saída**

- [x] A equipe tem resultado nos 254 pares, com intervalo de confiança, comparado ao agente único
- [x] O Investigador tem taxa de acerto medida na prova da fonte escondida
- [x] Nenhum acesso fora de domínio oficial, contra o robots.txt ou sem certificado válido
- [x] O que entrou em uso não piora nenhum caso

## 16. Monitoramento

O painel acompanha o processo por três leituras deste arquivo: as caixas marcadas das fases, a situação de cada município na seção 10 e os indicadores abaixo. O comando de status (RF-18), `agents-iss status`, regrava as duas últimas a cada execução; não se editam à mão.

<!-- painel:indicadores -->
| Indicador | Valor | Meta | Fase |
|-----------|-------|------|------|
| Pares com alíquota nacional carregada ou ausência registrada | 600 | 600 | F1 |
| Municípios com legislação coletada | 21 | 30 | F2 |
| Pares com achado e evidência válida | 357 | 600 | F3 |
| Pares com situação na conciliação | 600 | 600 | F4 |
| Pares validados na tela | 0 | — | F4 |
| Execuções da matriz de experimentos | 10 | 10 | F5 |
| Exemplos de treino prata aprovados nos filtros | 0 | 1.000 | F6 |
| Execuções do eixo de treino | 0 | 2 | F6 |

## 17. Convenções deste documento

O painel lê este arquivo a cada abertura. Ele reconhece:

- **O cabeçalho** entre as linhas `---`, de onde vêm nome, versão, situação e data.
- **Cada título de segundo nível** como uma seção da aba Especificação.
- **Blocos marcados** por um comentário na linha anterior, no formato `painel:nome`. Os nomes aceitos são `fases`, `indicadores`, `municipios`, `esteira`, `requisitos`, `componentes` e `servicos`. Nas tabelas, o painel usa as colunas pelo nome do cabeçalho: a ordem pode mudar, os nomes não.
- **Cada fase** como um título de terceiro nível no formato `F0 · Nome`, seguido dos campos em lista (Trilha, Objetivo, Entradas, Entregáveis, Componentes, Requisitos, Depende de) e das listas de caixas sob **Tarefas** e **Critério de saída**. Entradas e entregáveis são separados por ponto e vírgula.
- **O estado de cada fase**, que não se escreve: o painel o calcula. Concluída quando todas as caixas estão marcadas; em andamento quando alguma está; liberada quando as fases de que depende estão concluídas; aguardando nos demais casos.
- **Um bloqueio**, quando houver, pelo campo opcional `Bloqueio` na lista da fase, com o motivo. A fase aparece como bloqueada até o campo ser apagado.

Para trabalhar com agentes de código: o agente recebe uma fase por vez, implementa só o que os requisitos dela pedem, comprova cada critério de saída e, ao terminar, marca as caixas e atualiza a situação dos requisitos neste arquivo.

## 18. Glossário

- **ISS ou ISSQN.** Imposto sobre serviços de qualquer natureza, de competência municipal.
- **NFS-e.** Nota fiscal de serviço eletrônica. O padrão nacional é obrigatório para os municípios desde 1º de janeiro de 2026.
- **ADN.** Ambiente de dados nacional da NFS-e, o repositório dos documentos e dos parâmetros municipais.
- **Subitem.** Cada serviço da lista anexa à LC 116/2003, como 1.01.
- **Código nacional.** Código de tributação nacional de 6 dígitos usado na NFS-e, formado por item, subitem e desdobro.
- **Harness.** O programa em volta do modelo: ferramentas, contexto, verificação e laço de execução.
- **Gabarito.** Alíquota de referência de cada par, usada para medir o agente. Neste projeto é prata: vem do cadastro nacional, conferido contra a lei onde diverge (D-27).
- **Fase.** Etapa do trabalho com entregáveis e critério de saída próprios, de F0 a F8.
- **Ajuste fino com LoRA.** Treino que congela o modelo e aprende só um adaptador pequeno, que se liga e desliga sobre o modelo base.
- **Rótulo prata.** Resposta gerada automaticamente e aceita por filtros, sem conferência humana caso a caso. Ouro seria a decisão de uma pessoa caso a caso, na tela.
- **GRPO.** Treino por reforço em que o modelo gera várias respostas e aprende com a pontuação dada por verificações automáticas.
- **Reranker.** Modelo que reordena os trechos candidatos da busca pela relevância para a consulta.

## 19. Referências

- [Alíquotas de ISSQN, Portal da NFS-e](https://www.gov.br/nfse/pt-br/biblioteca/aliquotas)
- [Documentação da API de Parâmetros Municipais](https://adn.nfse.gov.br/parametrizacao/docs/index.html)
- [Querido Diário, documentação](https://docs.queridodiario.ok.org.br/en/latest/what-is-it.html)
- [Códigos dos municípios, IBGE](https://ibge.gov.br/explica/codigos-dos-municipios.php)
- [CMU 11-768, AI Agents](https://cmu-agents.com/)
- [Querido Diário, API pública](https://docs.queridodiario.ok.org.br/en/latest/using/public-api.html)
- [Unsloth, instalação em GPUs AMD](https://unsloth.ai/docs/get-started/install/amd.md)
- [Unsloth, cadernos de treino](https://unsloth.ai/docs/get-started/unsloth-notebooks)
- [EAGER: extração com aprendizado por reforço e recompensas verificáveis](https://arxiv.org/pdf/2609.29230)
- [Lei 9.610/1998, direitos autorais](https://www.planalto.gov.br/ccivil_03/leis/l9610.htm)
