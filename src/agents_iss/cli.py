"""Linha de comando do Agents ISS."""

import argparse
import json
import os
import sys
from pathlib import Path

import numpy as np

from . import banco, llm, status
from .agente.extrator import ErroAgente, arquivo_de_pausa, extrair, matriz, reconferir, travar
from .avaliacao import funil, gabarito, metricas
from .indice.busca import ErroIndice, buscar, indexar
from .coletor import ErroColeta, coleta
from .conciliador.conciliar import SITUACOES, ErroConciliacao, conciliar
from .coletor import config as coleta_config
from .equipe import excecoes, investigador, metadados, orquestrador
from .equipe import tabela as agente_de_tabela
from .nfse import ErroNfse, api, download, extrato
from .nfse import carga as nfse_carga
from .nfse import config as nfse_config
from .normalizador import ErroNormalizacao, normalizar, ocr
from .registro import carga, ibge
from .treino import ajuste, leis, preferencia, rotulos
from .treino import reranker as ajuste_reranker


def _contagem(n: int, singular: str, plural: str) -> str:
    return f"{n} {singular if n == 1 else plural}"


def _resumo(registro: carga.Registro) -> str:
    return ", ".join(
        [
            _contagem(len(registro.municipios), "município", "municípios"),
            _contagem(len(registro.servicos), "serviço", "serviços"),
            _contagem(sum(len(m.fontes) for m in registro.municipios), "fonte", "fontes"),
        ]
    )


def _validar(args: argparse.Namespace) -> int:
    registro = carga.carregar(args.config)
    if args.sem_ibge:
        print(f"Registro válido: {_resumo(registro)}. Códigos não conferidos no IBGE (--sem-ibge).")
        return 0
    problemas = ibge.conferir(registro, args.ibge_url)
    if problemas:
        raise carga.ErroRegistro(problemas)
    print(f"Registro válido: {_resumo(registro)}. Códigos, nomes e UFs conferidos no IBGE.")
    return 0


def _criar(args: argparse.Namespace) -> int:
    registro = carga.carregar(args.config)
    for aviso in banco.criar(args.banco, registro):
        print(f"Aviso: {aviso}", file=sys.stderr)
    print(f"Banco pronto em {args.banco.as_posix()}: {_resumo(registro)}.")
    return 0


def _status(args: argparse.Namespace) -> int:
    mudancas, avisos = status.atualizar(args.spec, args.banco)
    for aviso in avisos:
        print(f"Aviso: {aviso}", file=sys.stderr)
    if not mudancas:
        print(f"{args.spec.name} sem mudança.")
        return 0
    print(f"{args.spec.name} atualizado ({_contagem(len(mudancas), 'célula', 'células')}):")
    for mudanca in mudancas:
        print(f"  {mudanca}")
    return 0


def _baixar(args: argparse.Namespace) -> int:
    config = nfse_config.carregar(args.config)
    falhas = 0
    for tipo, url in (("extrato", config.extrato), ("lista_servicos", config.lista_servicos)):
        try:
            foto, nova = download.baixar(tipo, url, args.destino)
        except ErroNfse as e:
            print(f"Erro ({tipo}): {e}", file=sys.stderr)
            falhas += 1
            continue
        situacao = "baixado" if nova else f"sem mudança desde {foto.baixado_em}"
        tamanho = f"{foto.bytes:,}".replace(",", ".")
        print(f"{tipo}: {foto.arquivo.as_posix()} ({tamanho} bytes), {situacao}")
        print(f"  SHA-256 {foto.sha256}")
    return 1 if falhas else 0


def _gravar_relatorio(pasta: Path, arquivo: Path, texto: str) -> Path:
    destino = pasta / f"perfil-{arquivo.stem}.md"
    try:
        pasta.mkdir(parents=True, exist_ok=True)
        destino.write_text(texto, encoding="utf-8", newline="\n")
    except OSError as e:
        raise ErroNfse(f"não foi possível gravar o relatório em {destino.as_posix()}: {e}") from None
    return destino


def _perfilar(args: argparse.Namespace) -> int:
    arquivo, sha256 = download.escolher(args.pasta, "extrato", args.extrato)
    perfil, _ = extrato.ler(arquivo)
    destino = _gravar_relatorio(args.relatorios, arquivo, extrato.relatorio(perfil, sha256))
    print(
        f"Extrato de {perfil.data_extrato}: {perfil.linhas} linhas, {perfil.municipios} municípios. "
        f"Relatório em {destino.as_posix()}."
    )
    return 0


def _carregar(args: argparse.Namespace) -> int:
    arquivo, sha256 = download.escolher(args.pasta, "extrato", args.extrato)
    lista, _ = download.escolher(args.pasta, "lista_servicos", args.lista)
    resultado = nfse_carga.carregar(args.banco, arquivo, sha256, lista)
    resumo = nfse_carga.resumo(resultado)
    cobertura = "".join(f"- {linha}\n" for linha in [*resumo, *resultado.avisos])
    destino = _gravar_relatorio(
        args.relatorios,
        arquivo,
        f"{extrato.relatorio(resultado.perfil, sha256)}\n## Cobertura do Registro\n\n{cobertura}",
    )
    for aviso in resultado.avisos:
        print(f"Aviso: {aviso}", file=sys.stderr)
    print(f"Extrato usado: {arquivo.as_posix()}")
    for linha in resumo:
        print(linha)
    print(f"Relatório em {destino.as_posix()}.")
    return 0


def _api(args: argparse.Namespace) -> int:
    if not api.configurado(os.environ):
        print(f"Adaptador da API desligado: nenhum certificado em {api.VARIAVEL_CERTIFICADO}. Nada foi chamado.")
        return 0
    base = nfse_config.carregar(args.config).api
    guardadas, falhas, pasta = api.consultar(base, args.banco, os.environ, args.destino, args.intervalo)
    for falha in falhas:
        print(f"Erro: {falha}", file=sys.stderr)
    print(f"{guardadas} respostas guardadas em {pasta.as_posix()}; nfse_aliquota não foi alterada.")
    return 1 if falhas else 0


def _descobrir(args: argparse.Namespace) -> int:
    """Sorteia municípios fora dos 30 e acha as leis no SAPL da câmara (T-24)."""
    registro = carga.carregar(args.config)
    config = coleta_config.carregar(args.config)
    excluir = {m.codigo_ibge for m in registro.municipios}
    subitens = {s.subitem_lc116 for s in registro.servicos}
    if not args.banco.is_file():
        raise leis.ErroDescoberta(f"o banco {args.banco.as_posix()} não existe; rode: agents-iss nfse carregar")
    with banco.conectar(args.banco) as con:
        excluir |= {c for (c,) in con.execute("SELECT codigo_ibge FROM municipio")}
        servico_de = {c: s for c, s in con.execute("SELECT codigo, subitem_lc116 FROM codigo_nacional") if s in subitens}
    if not servico_de:
        raise leis.ErroDescoberta("o banco não tem a lista de serviços; rode: agents-iss nfse carregar")
    arquivo, _ = download.escolher(args.pasta, "extrato", args.extrato)
    candidatos = leis.escolher(leis.vigentes_no_extrato(arquivo, servico_de), excluir)
    print(f"{len(candidatos)} candidatos fora do Registro principal no extrato {arquivo.name}.", flush=True)

    resolve, origem_de = leis.tem_dns, lambda host: f"https://{host}"
    if args.mapa_sapl:  # testes: endereço do SAPL falso de cada município, sem DNS
        mapa = json.loads(args.mapa_sapl.read_text(encoding="utf-8"))
        resolve, origem_de = (lambda host: host in mapa), (lambda host: mapa[host])

    def avisar(r: dict) -> None:
        detalhe = f"{len(r['fontes'])} fontes" if r["fontes"] else r["motivo"]
        print(f"{r['nome']}/{r['uf']}: {r['situacao']} ({detalhe})", flush=True)

    resultados = leis.descobrir(
        config,
        candidatos,
        nomes=lambda codigos: ibge.consultar(codigos, args.ibge_url),
        estado=args.estado,
        alvo=args.alvo,
        trabalhadores=args.trabalhadores,
        resolve=resolve,
        origem_de=origem_de,
        avisar=avisar,
    )
    gravados = leis.gravar_config(resultados, args.alvo, args.config, args.destino, excluir)
    situacoes: dict[str, int] = {}
    for r in resultados:
        situacoes[r["situacao"]] = situacoes.get(r["situacao"], 0) + 1
    print(
        f"{len(resultados)} municípios abertos: "
        + ", ".join(f"{n} {s}" for s, n in sorted(situacoes.items(), key=lambda x: -x[1]))
        + f". {gravados} gravados em {(args.destino / 'municipios.yaml').as_posix()}."
    )
    if gravados < args.alvo:
        print(f"Aviso: o alvo era {args.alvo}; os candidatos acabaram antes.", file=sys.stderr)
    return 0


def _rotular(args: argparse.Namespace) -> int:
    """Rótulos prata e exemplos de abstenção de uma execução do nível 4 (T-25)."""
    if not args.banco.is_file():
        raise rotulos.ErroRotulos(f"o banco {args.banco.as_posix()} não existe")
    excluir = {m.codigo_ibge for m in carga.carregar(args.registro).municipios}
    r = rotulos.rotular(args.banco, args.execucao, excluir, args.jsonl)
    print(f"Execução {r.execucao}: {r.pares} pares, {r.prata} prata, {r.negativos} de abstenção.")
    for motivo, n in sorted(r.recusas.items(), key=lambda x: -x[1]):
        print(f"  fora da prata: {motivo}: {n}")
    print(f"Exemplos em {args.jsonl.as_posix()}.")
    return 0


def _preparar(args: argparse.Namespace) -> int:
    """Exemplos do ajuste do Bonsai em fichas do próprio llama.cpp (T-28)."""
    if not args.banco.is_file():
        raise ajuste.ErroAjuste(f"o banco {args.banco.as_posix()} não existe")
    if not args.exemplos.is_file():
        raise ajuste.ErroAjuste(f"{args.exemplos.as_posix()} não existe; rode primeiro: agents-iss treino rotular")
    config = llm.carregar(args.config)
    if args.modelo not in config.modelos:
        raise ajuste.ErroAjuste(f"modelo {args.modelo} não está em config/modelos.yaml")
    fichas = ajuste.Fichas(llm.Cliente(config), config.modelos[args.modelo].nome_no_servidor)
    excluir = {m.codigo_ibge for m in carga.carregar(args.config).municipios}
    r = ajuste.preparar(args.exemplos, args.banco, fichas, excluir, args.saida, args.limite)
    n = np.array(r.fichas or [0])
    print(f"{r.exemplos} exemplos: {r.treino} de treino e {r.validacao} de validação, divididos por município.")
    print(f"Fichas: mediana {int(np.median(n))}, 90% até {int(np.percentile(n, 90))}, máximo {n.max()} (teto {args.limite}).")
    print(f"Cortados do fim: {r.cortados}. Base legal refeita: {r.base_legal_refeita} ({r.base_legal_nula} nulas). "
          f"Observação aparada: {r.observacao_aparada}.")  # fmt: skip
    for motivo, k in sorted(r.fora.items(), key=lambda x: -x[1]):
        print(f"  fora: {motivo}: {k}")
    print(f"Gravado em {args.saida.as_posix()}.")
    return 0


def _contrastes(args: argparse.Namespace) -> int:
    """Pares de resposta certa e errada para o DPO do Bonsai."""
    for caminho, comando in ((args.banco, "normalizar"), (args.principal, "normalizar"), (args.ajuste, "treino preparar")):
        if not caminho.is_file():
            raise ajuste.ErroAjuste(f"{caminho.as_posix()} não existe; rode primeiro: agents-iss {comando}")
    config = llm.carregar(args.config)
    if args.modelo not in config.modelos:
        raise ajuste.ErroAjuste(f"modelo {args.modelo} não está em config/modelos.yaml")
    fichas = ajuste.Fichas(llm.Cliente(config), config.modelos[args.modelo].nome_no_servidor)
    excluir = {m.codigo_ibge for m in carga.carregar(args.config).municipios}
    r = preferencia.contrastes(
        args.ajuste, args.banco, args.principal, fichas, excluir, args.saida, args.treino, args.validacao, args.limite
    )
    for (parte, tipo), n in sorted(r.pares.items()):
        print(f"{parte}, {tipo}: {n} pares")
    for motivo, n in r.fora.most_common():
        print(f"  fora: {motivo}: {n}")
    print(f"Gravado em {args.saida.as_posix()}.")
    return 0


def _grupos(args: argparse.Namespace) -> int:
    """Grupos de trechos e notas do reranker por par, para treinar (extrato) ou medir (gabarito) (T-27)."""
    if not args.banco.is_file():
        raise ajuste_reranker.ErroReranker(f"o banco {args.banco.as_posix()} não existe")
    config = llm.carregar(args.config)
    if args.reranker:
        config = config.model_copy(update={"reranker": llm.Reranker(modelo=args.reranker)})
    excluir = {m.codigo_ibge for m in carga.carregar(args.config).municipios}

    def avisar(feitos: int, total: int) -> None:
        if feitos % 100 == 0:
            print(f"{feitos} de {total} pares", flush=True)

    r = ajuste_reranker.gravar_grupos(args.banco, llm.Cliente(config), args.fonte, excluir, args.saida, avisar)
    print(f"{r['pares']} pares com lei; alíquota certa na lei em {r['com_certo_na_lei']} e no grupo em "
          f"{r['com_certo_no_grupo']}. Grupos em {args.saida.as_posix()}.")  # fmt: skip
    return 0


def _comparar_reranker(args: argparse.Namespace) -> int:
    r = ajuste_reranker.comparar(*(ajuste_reranker.ler_grupos(c) for c in (args.a, args.b)), args.k)
    if args.json:
        print(json.dumps(r, ensure_ascii=False))
        return 0
    print(f"Recuperação nos {r['k']} primeiros, {r['pares']} pares de {r['municipios']} municípios "
          f"({r['sem_certo_no_grupo']} fora, sem trecho certo no grupo)")  # fmt: skip
    for nome, lado in (("A", r["a"]), ("B", r["b"])):
        print(f"  {nome}: {lado['certos']} ({lado['valor']:.1%}, IC {lado['ic'][0]:.1%} a {lado['ic'][1]:.1%})")
    print(f"  só a fusão: {r['fusao']['certos']} ({r['fusao']['valor']:.1%})")
    d = r["diferenca"]
    print(f"  B - A: {d['valor']:+.1%}; ganhou {d['ganhou']}, perdeu {d['perdeu']}")
    for como in ("par", "municipio"):
        print(f"    IC por {como}: {d['ic_por_' + como][0]:+.1%} a {d['ic_por_' + como][1]:+.1%}")
    return 0


def _coletar(args: argparse.Namespace) -> int:
    config = coleta_config.carregar(args.config)

    def avisar(fonte: coleta.Fonte, situacao: str, detalhe: str) -> None:
        linha = f"{fonte.municipio}, {fonte.tipo}: {situacao}"
        if situacao == "pendente":
            print(f"{linha}: {detalhe}\n  {fonte.url}", file=sys.stderr, flush=True)
        else:
            print(f"{linha}{f' ({detalhe})' if detalhe else ''}", flush=True)

    contagem, inativas = coleta.coletar(config, args.banco, args.destino, args.municipio, args.atualizar, avisar)
    partes = [
        _contagem(contagem["nova"], "nova", "novas"),
        f"{contagem['sem mudança']} sem mudança",
        _contagem(contagem["já coletada"], "já coletada", "já coletadas"),
        _contagem(contagem["pendente"], "pendente", "pendentes"),
    ]
    print(f"Coleta: {', '.join(partes)}; {_contagem(inativas, 'inativa ignorada', 'inativas ignoradas')}.")
    return 1 if contagem["pendente"] else 0


def _normalizar(args: argparse.Namespace) -> int:
    def avisar(nome: str, situacao: str, detalhe: str) -> None:
        if situacao in ("pendente", "erro"):
            print(f"{nome}: {situacao}: {detalhe}", file=sys.stderr, flush=True)
        elif situacao == "normalizado":
            print(f"{nome}: {detalhe}", flush=True)

    config_ocr = ocr.carregar(args.config)
    contagem, destino = normalizar.normalizar(args.banco, args.relatorios, args.refazer, avisar, config_ocr)
    partes = [
        _contagem(contagem["normalizado"], "normalizado", "normalizados"),
        _contagem(contagem["já normalizado"], "já normalizado", "já normalizados"),
        _contagem(contagem["pendente"], "pendente", "pendentes"),
    ]
    if contagem["erro"]:
        partes.append(f"{contagem['erro']} com erro")
    print(f"Normalização: {', '.join(partes)}. Cobertura em {destino.as_posix()}.")
    return 1 if contagem["erro"] else 0


def _banco_pronto(caminho: Path) -> None:
    if not caminho.exists():
        raise ErroIndice(f"o banco {caminho.as_posix()} não existe; rode primeiro: agents-iss banco criar")
    with banco.conectar(caminho) as con:
        if not banco.esquema_atual(con):
            raise ErroIndice("o banco é de uma versão anterior; rode: agents-iss banco criar")


def _indexar(args: argparse.Namespace) -> int:
    config = llm.carregar(args.config)
    _banco_pronto(args.banco)
    novos, ja = indexar(args.banco, llm.Cliente(config), args.refazer)
    print(
        f"Índice: {_contagem(novos, 'trecho indexado', 'trechos indexados')} agora, {ja} já estavam "
        f"({config.embeddings.modelo_lote})."
    )
    return 0


def _buscar(args: argparse.Namespace) -> int:
    config = llm.carregar(args.config)
    _banco_pronto(args.banco)
    with banco.conectar(args.banco) as con:
        candidatos = buscar(con, llm.Cliente(config), args.municipio, args.subitem)
    if args.json:
        print(json.dumps(
            [{"trecho_id": c.trecho_id, "rotulo": c.rotulo, "nota": c.nota, "texto": c.texto} for c in candidatos],
            ensure_ascii=False, indent=2,
        ))  # fmt: skip
        return 0
    if not candidatos:
        print("Nenhum trecho do município.")
    for posicao, c in enumerate(candidatos, 1):
        print(f"{posicao}. trecho {c.trecho_id} ({c.rotulo or 'sem rótulo'}), nota {c.nota:.3f}")
        print(f"   {c.texto[:200]}")
    return 0


def _progresso(codigo, subitem, situacao) -> None:
    print(f"{codigo} {subitem}: {situacao}", file=sys.stderr, flush=True)


def _avisos(avisos: list[str]) -> None:
    for aviso in avisos:
        print(f"Aviso: {aviso}", file=sys.stderr)


def _extrair(args: argparse.Namespace) -> int:
    config = llm.carregar(args.config)
    _banco_pronto(args.banco)
    with travar(args.banco, f"agents-iss extrair --modelo {args.modelo} --nivel {args.nivel}"):
        arquivo_de_pausa(args.banco).unlink(missing_ok=True)  # pedido antigo não para esta rodada
        resumo = extrair(
            args.banco, args.spec, config, args.modelo, args.municipio, args.subitem, args.continuar, _progresso,
            args.nivel,
        )  # fmt: skip
    _avisos(resumo.avisos)
    total = sum(resumo.situacoes.values())
    ordem = ("com evidência", "sem evidência", "não encontrou", "sem trechos", "fora do esquema")
    partes = [f"{s} {resumo.situacoes[s]}" for s in ordem if resumo.situacoes[s]]
    print(
        f"Execução {resumo.execucao_id} ({resumo.modelo}): {_contagem(total, 'par', 'pares')}"
        + (f"; {', '.join(partes)}." if partes else ".")
    )
    if resumo.pausado or resumo.interrompido:
        filtros = "".join(f" --municipio {m}" for m in args.municipio) + "".join(f" --subitem {s}" for s in args.subitem)
        print(
            f"Execução {resumo.execucao_id} {'pausada' if resumo.pausado else 'interrompida'}: os pares feitos "
            "ficaram gravados e os modelos foram descarregados. Para retomar: agents-iss extrair "
            f"--modelo {args.modelo} --nivel {args.nivel}{filtros} --continuar {resumo.execucao_id}"
        )
        return 130 if resumo.interrompido else 0
    return 0


def _matriz(args: argparse.Namespace) -> int:
    config = llm.carregar(args.config)
    _banco_pronto(args.banco)
    with travar(args.banco, "agents-iss matriz"):
        arquivo_de_pausa(args.banco).unlink(missing_ok=True)
        resumo = matriz(
            args.banco, args.spec, config, args.celula or config.matriz, args.municipio, args.subitem, _progresso,
            lambda texto: print(texto, flush=True), espera=args.espera,
        )  # fmt: skip
    _avisos(resumo.avisos)
    if resumo.parada:
        print(
            f"Matriz {'interrompida' if resumo.interrompida else 'pausada'} em {resumo.parada}: os pares feitos "
            "ficaram gravados e os modelos foram descarregados. Para retomar, rode de novo: agents-iss matriz"
            + (" com as mesmas opções" if args.celula or args.municipio or args.subitem else "")
        )
        return 130 if resumo.interrompida else 0
    print(f"Matriz completa: {_contagem(len(resumo.feitas), 'célula', 'células')}.")
    return 0


def _reconferir(args: argparse.Namespace) -> int:
    _banco_pronto(args.banco)
    with travar(args.banco, "agents-iss reconferir"):
        resumo = reconferir(args.banco, args.spec, args.execucao)
    for original, nova, mudaram in resumo.feitas:
        print(
            f"Reconferida a execução {original} na execução {nova}: "
            + (f"{mudaram} par mudou" if mudaram == 1 else f"{mudaram} pares mudaram")
            + " de situação."
        )
    for texto in resumo.puladas:
        print(f"Pulada: {texto}.")
    if not resumo.feitas and not resumo.puladas:
        print("Nenhuma execução para reconferir.")
    return 0


def _equipe_tabela(args: argparse.Namespace) -> int:
    config = llm.carregar(args.config)
    _banco_pronto(args.banco)
    with travar(args.banco, f"agents-iss equipe tabela --execucao {args.execucao}"):
        resumo = agente_de_tabela.rodar(args.banco, args.spec, config, args.execucao)
    print(
        f"Execução {resumo.execucao_id}: {_contagem(resumo.preenchidos, 'par', 'pares')} da execução {args.execucao} "
        f"com alíquota achada na tabela da lei; tabela lida em {_contagem(len(resumo.municipios), 'município', 'municípios')}"
        + (f" ({', '.join(resumo.municipios)})." if resumo.municipios else ".")
    )
    return 0


def _equipe_excecoes(args: argparse.Namespace) -> int:
    config = llm.carregar(args.config)
    _banco_pronto(args.banco)
    with travar(args.banco, f"agents-iss equipe excecoes --execucao {args.execucao}"):
        r = excecoes.rodar(args.banco, args.spec, config, args.execucao)
    print(
        f"Execução {r.execucao_id}: {_contagem(r.conferidas, 'alíquota conferida', 'alíquotas conferidas')} da execução "
        f"{args.execucao}; {_contagem(r.trocadas, 'trocada', 'trocadas')} pela que vale sem condição e "
        f"{_contagem(r.tiradas, 'tirada', 'tiradas')} por só valer sob condição."
    )
    return 0


def _equipe_investigar(args: argparse.Namespace) -> int:
    config = llm.carregar(args.config)
    _banco_pronto(args.banco)
    resumo = investigador.rodar(
        args.banco, args.spec, config, args.modelo, coleta_config.carregar(args.config), args.fotografias,
        args.municipio, args.passos, args.ao_mesmo_tempo, leitor=ocr.Leitor(ocr.carregar(args.config)),
        paginas={m.codigo_ibge: m.paginas for m in carga.carregar(args.config).municipios},
    )  # fmt: skip
    for linha in resumo.linhas:
        print(linha)
    print(f"Execução {resumo.execucao_id}: {_contagem(resumo.propostas, 'fonte proposta', 'fontes propostas')}.")
    return 0


def _equipe_metadados(args: argparse.Namespace) -> int:
    config = llm.carregar(args.config)
    _banco_pronto(args.banco)
    resumo = metadados.rodar(
        args.banco, config, args.modelo, coleta_config.carregar(args.config), args.execucao,
        leitor=ocr.Leitor(ocr.carregar(args.config)),
    )  # fmt: skip
    for linha in resumo.linhas:
        print(linha)
    print(f"{_contagem(resumo.aceitas, 'fonte aceita', 'fontes aceitas')}: confira e escreva em config/municipios.yaml.")
    return 0


def _equipe_orquestrar(args: argparse.Namespace) -> int:
    config = llm.carregar(args.config)
    _banco_pronto(args.banco)
    registro = carga.carregar(args.config).municipios
    with travar(args.banco, f"agents-iss equipe orquestrar --decisao {args.decisao}"):
        resumo = orquestrador.rodar(
            args.banco, args.spec, config, args.modelo, coleta_config.carregar(args.config), args.fotografias,
            args.relatorios, ocr.carregar(args.config), args.municipio or [m.codigo_ibge for m in registro], args.decisao,
            args.partir_de, args.aproveitar, args.rodadas, args.ao_mesmo_tempo,
            paginas={m.codigo_ibge: m.paginas for m in registro},
            avisar=lambda texto: print(texto, file=sys.stderr, flush=True),
        )  # fmt: skip
    for linha in resumo.linhas:
        print(linha)
    print(f"Execução {resumo.execucao_id}: {resumo.com_evidencia} de {_contagem(resumo.pares, 'par', 'pares')} com alíquota.")
    if resumo.novas:
        print("Leis novas, só neste banco: confira e escreva em config/municipios.yaml.")
        for linha in resumo.novas:
            print(f"  {linha}")
    return 0


def _pausar(args: argparse.Namespace) -> int:
    pedido = arquivo_de_pausa(args.banco)
    pedido.parent.mkdir(parents=True, exist_ok=True)
    pedido.write_text("pausa pedida por agents-iss pausar\n", encoding="utf-8")
    print(
        "Pausa pedida: o que estiver rodando termina o par em curso, grava, descarrega os modelos e para. "
        "Para retomar: agents-iss matriz (ou agents-iss extrair ... --continuar N)."
    )
    return 0


def _conciliar(args: argparse.Namespace) -> int:
    resumo = conciliar(args.banco, args.execucao)
    total = sum(resumo.situacoes.values())
    partes = ", ".join(f"{s} {resumo.situacoes[s]}" for s in SITUACOES if resumo.situacoes[s])
    print(
        f"Conciliação da execução {resumo.execucao_id}: {_contagem(total, 'par', 'pares')} ({partes}); "
        f"{resumo.na_fila} na fila da tela."
    )
    return 0


def _gabarito(args: argparse.Namespace) -> int:
    resumo = gabarito.gerar(args.banco, args.config / "gabarito.yaml")
    o = resumo.origens
    print(
        f"Gabarito: {_contagem(resumo.total, 'par', 'pares')} (cadastro {o['cadastro']}, "
        f"conferência {o['conferência']}, tela {o['tela']}). Fora: {resumo.sem_lei} sem lei coletada, "
        f"{resumo.codigos_divergentes} com alíquotas diferentes ou ausentes entre os códigos, "
        f"{_contagem(resumo.excluidos, 'excluído', 'excluídos')} na conferência."
    )
    print(f"DIVERGE sem conferência: {len(resumo.pendentes)}")
    for par in resumo.pendentes:
        print(f"  {par}")
    return 0


def _pct(x: float | None, sinal: bool = False) -> str:
    if x is None:
        return "—"
    return (f"{100 * x:+.1f}" if sinal else f"{100 * x:.1f}").replace(".", ",")


NOMES_METRICAS = {
    "acuracia": "acurácia",
    "cobertura": "cobertura",
    "precisao": "precisão",
    "evidencia_valida": "evidência válida",
    "recuperacao": "recuperação",
}


def _funil(args: argparse.Namespace) -> int:
    resultado = funil.funil(args.banco, args.execucao)
    if args.json:
        print(json.dumps(resultado, ensure_ascii=False, indent=1))
        return 0
    for r in resultado:
        print(f"Execução {r['execucao']} · {r['modelo']} · nível {r['nivel']} · {r['pares']} pares do gabarito")
        for etapa, n in r["etapas"].items():
            print(f"  {etapa}: {n} ({_pct(n / r['pares'])}%)")
        print(
            f"  recall: {_pct(r['recall'])}%; municípios com recall de 50% ou mais: "
            f"{r['municipios_com_recall_de_50']} de {len(r['municipios'])}"
        )
        for m in r["municipios"]:
            perdas = ", ".join(f"{etapa} {n}" for etapa, n in m["etapas"].items() if n and etapa != funil.CERTA)
            print(f"    {m['nome']}: {m['certos']}/{m['pares']} ({_pct(m['recall'])}%)" + (f"; {perdas}" if perdas else ""))
    return 0


def _avaliar(args: argparse.Namespace) -> int:
    if args.comparar:
        a, b = args.comparar
        print(f"Execução {b} menos execução {a}, nos mesmos pares do gabarito:")
        for nome, d in metricas.comparar(args.banco, a, b).items():
            baixo, alto = d["ic"]
            print(f"  {nome}: {_pct(d['valor'], True)} pontos [{_pct(baixo, True)}; {_pct(alto, True)}]")
        return 0
    if args.funil:
        return _funil(args)
    resultado = metricas.avaliar(args.banco, args.execucao)
    if args.json:
        print(json.dumps(resultado, ensure_ascii=False, indent=1))
        return 0
    for r in resultado:
        print(f"Execução {r['execucao']} · {r['modelo']} · nível {r['nivel']} · {r['pares']} pares do gabarito")
        for chave, nome in NOMES_METRICAS.items():
            m = r["metricas"][chave]
            baixo, alto = m["ic"]
            print(f"  {nome}: {_pct(m['valor'])}% [{_pct(baixo)}; {_pct(alto)}] (n = {m['n']})")
        print(f"  abstenção correta: {r['metricas']['abstencao_correta']['motivo']}")
    return 0


def _tela(args: argparse.Namespace) -> int:
    from .tela import servidor

    _banco_pronto(args.banco)
    http = servidor.criar(args.banco, args.porta)
    endereco = f"http://127.0.0.1:{http.server_address[1]}"
    print(f"Tela de validação em {endereco} (Ctrl+C encerra)", flush=True)
    if args.abrir:
        import webbrowser

        webbrowser.open(endereco)
    try:
        http.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        http.server_close()
    return 0


def _analisador() -> argparse.ArgumentParser:
    raiz = argparse.ArgumentParser(prog="agents-iss", description="Pesquisa de alíquotas de ISS por agentes.")
    comandos = raiz.add_subparsers(required=True, metavar="comando")

    registro = comandos.add_parser("registro", help="o que será pesquisado")
    sub = registro.add_subparsers(required=True, metavar="ação")
    validar = sub.add_parser("validar", help="valida os arquivos YAML e confere os municípios no IBGE")
    validar.add_argument("--config", type=Path, default=Path("config"))
    validar.add_argument("--sem-ibge", action="store_true", help="não consulta o IBGE")
    validar.add_argument("--ibge-url", default=ibge.URL_PADRAO, help="endereço base da API do IBGE")
    validar.set_defaults(rodar=_validar)

    dados = comandos.add_parser("banco", help="banco SQLite")
    sub = dados.add_subparsers(required=True, metavar="ação")
    criar = sub.add_parser("criar", help="cria o banco e carrega o Registro; pode ser repetido")
    criar.add_argument("--config", type=Path, default=Path("config"))
    criar.add_argument("--banco", type=Path, default=banco.CAMINHO_PADRAO)
    criar.set_defaults(rodar=_criar)

    nacional = comandos.add_parser("nfse", help="base nacional da NFS-e")
    sub = nacional.add_subparsers(required=True, metavar="ação")
    baixar = sub.add_parser("baixar", help="baixa o extrato de alíquotas e a lista de serviços, com data e hash")
    baixar.add_argument("--config", type=Path, default=Path("config"))
    baixar.add_argument("--destino", type=Path, default=download.PASTA_PADRAO)
    baixar.set_defaults(rodar=_baixar)
    perfilar = sub.add_parser("perfilar", help="confere o leiaute do extrato e escreve o relatório de perfil")
    carregar = sub.add_parser("carregar", help="perfila e carrega as alíquotas no banco; pode ser repetido")
    for comando, rodar in ((perfilar, _perfilar), (carregar, _carregar)):
        comando.add_argument("--extrato", type=Path, help="padrão: o extrato baixado por último")
        comando.add_argument("--pasta", type=Path, default=download.PASTA_PADRAO)
        comando.add_argument("--relatorios", type=Path, default=Path("dados") / "relatorios")
        comando.set_defaults(rodar=rodar)
    carregar.add_argument("--lista", type=Path, help="padrão: a lista de serviços baixada por último")
    carregar.add_argument("--banco", type=Path, default=banco.CAMINHO_PADRAO)

    consulta = sub.add_parser("api", help="API de Parâmetros Municipais; só com certificado configurado")
    consulta.add_argument("--config", type=Path, default=Path("config"))
    consulta.add_argument("--banco", type=Path, default=banco.CAMINHO_PADRAO)
    consulta.add_argument("--destino", type=Path, default=api.PASTA_PADRAO)
    consulta.add_argument("--intervalo", type=float, default=1.0, help="segundos entre consultas")
    consulta.set_defaults(rodar=_api)

    coletar = comandos.add_parser("coletar", help="fotografa a legislação das fontes ativas, com data e hash")
    coletar.add_argument("--config", type=Path, default=Path("config"))
    coletar.add_argument("--banco", type=Path, default=banco.CAMINHO_PADRAO)
    coletar.add_argument("--destino", type=Path, default=coleta.PASTA_PADRAO)
    coletar.add_argument(
        "--municipio", type=int, action="append", default=[], metavar="IBGE", help="só este; pode ser repetido"
    )
    coletar.add_argument("--atualizar", action="store_true", help="pede de novo o que já tem fotografia")
    coletar.set_defaults(rodar=_coletar)

    cortar = comandos.add_parser("normalizar", help="corta as fotografias em trechos e escreve a cobertura")
    cortar.add_argument("--banco", type=Path, default=banco.CAMINHO_PADRAO)
    cortar.add_argument("--relatorios", type=Path, default=Path("dados") / "relatorios")
    cortar.add_argument("--config", type=Path, default=Path("config"))
    cortar.add_argument("--refazer", action="store_true", help="refaz os trechos que já existem")
    cortar.set_defaults(rodar=_normalizar)

    indice = comandos.add_parser("indexar", help="calcula os vetores dos trechos que ainda não têm (Índice, C4)")
    indice.add_argument("--refazer", action="store_true", help="apaga os vetores e calcula todos de novo")
    procurar = comandos.add_parser("buscar", help="mostra os trechos candidatos de um par")
    procurar.add_argument("municipio", type=int, help="código IBGE")
    procurar.add_argument("subitem", help="subitem da LC 116, como 1.05")
    procurar.add_argument("--json", action="store_true")
    agente = comandos.add_parser("extrair", help="roda o Agente nos pares e grava os achados (C5)")
    agente.add_argument("--modelo", required=True, help="nome em config/modelos.yaml")
    agente.add_argument("--municipio", type=int, action="append", default=[], help="código IBGE; repetível")
    agente.add_argument("--subitem", action="append", default=[], help="repetível; padrão: todos")
    agente.add_argument("--continuar", type=int, metavar="EXECUCAO", help="retoma a execução com os pares que faltam")
    agente.add_argument("--spec", type=Path, default=Path("SPEC.md"))
    agente.add_argument(
        "--nivel", type=int, choices=range(5), default=2, help="nível de harness da seção 9 do SPEC (padrão 2)"
    )
    experimento = comandos.add_parser(
        "matriz", help="roda as células de experimento que faltam; interrompida, retoma de onde parou (T-22)"
    )
    experimento.add_argument(
        "--celula", action="append", default=[], metavar="MODELO:NIVEL", help="repetível; padrão: `matriz` do config"
    )
    experimento.add_argument("--municipio", type=int, action="append", default=[], help="código IBGE; repetível")
    experimento.add_argument("--subitem", action="append", default=[], help="repetível; padrão: todos")
    experimento.add_argument("--spec", type=Path, default=Path("SPEC.md"))
    experimento.add_argument("--espera", type=float, default=30, help=argparse.SUPPRESS)
    for comando, rodar in ((indice, _indexar), (procurar, _buscar), (agente, _extrair), (experimento, _matriz)):
        comando.add_argument("--config", type=Path, default=Path("config"))
        comando.add_argument("--banco", type=Path, default=banco.CAMINHO_PADRAO)
        comando.set_defaults(rodar=rodar)

    reconferencia = comandos.add_parser(
        "reconferir", help="aplica a conferência atual às respostas gravadas, sem chamar o modelo"
    )
    reconferencia.add_argument(
        "--execucao", type=int, action="append", help="repetível; padrão: as dos níveis 0 a 2 com conferência antiga"
    )
    reconferencia.add_argument("--spec", type=Path, default=Path("SPEC.md"))
    reconferencia.add_argument("--banco", type=Path, default=banco.CAMINHO_PADRAO)
    reconferencia.set_defaults(rodar=_reconferir)

    equipe = comandos.add_parser("equipe", help="equipe de agentes sobre uma execução pronta (F8)")
    agentes = equipe.add_subparsers(dest="agente", metavar="agente", required=True)
    de_tabela = agentes.add_parser("tabela", help="lê a tabela anexa do ISS para os pares sem evidência (RF-27)")
    de_tabela.add_argument("--execucao", type=int, required=True, help="a execução do agente de alíquotas")
    de_tabela.add_argument("--spec", type=Path, default=Path("SPEC.md"))
    de_tabela.add_argument("--config", type=Path, default=Path("config"))
    de_tabela.add_argument("--banco", type=Path, default=banco.CAMINHO_PADRAO)
    de_tabela.set_defaults(rodar=_equipe_tabela)

    das_excecoes = agentes.add_parser("excecoes", help="tira ou troca a alíquota que só vale sob condição (RF-28)")
    das_excecoes.add_argument("--execucao", type=int, required=True, help="a execução com as alíquotas")
    das_excecoes.add_argument("--spec", type=Path, default=Path("SPEC.md"))
    das_excecoes.add_argument("--config", type=Path, default=Path("config"))
    das_excecoes.add_argument("--banco", type=Path, default=banco.CAMINHO_PADRAO)
    das_excecoes.set_defaults(rodar=_equipe_excecoes)

    procura = agentes.add_parser("investigar", help="procura na internet a lei do ISS de um município (RF-25)")
    procura.add_argument("--municipio", type=int, action="append", required=True, help="código IBGE; repetível")
    procura.add_argument("--modelo", required=True, help="nome em config/modelos.yaml")
    procura.add_argument("--passos", type=int, default=20, help="limite por município")
    procura.add_argument("--ao-mesmo-tempo", type=int, default=4, help="municípios em paralelo, um site por tarefa")
    procura.add_argument("--fotografias", type=Path, default=coleta.PASTA_PADRAO)
    procura.add_argument("--spec", type=Path, default=Path("SPEC.md"))
    procura.add_argument("--config", type=Path, default=Path("config"))
    procura.add_argument("--banco", type=Path, default=banco.CAMINHO_PADRAO)
    procura.set_defaults(rodar=_equipe_investigar)

    confere = agentes.add_parser("metadados", help="confere as fontes propostas: que lei é, de onde, se vale (RF-26)")
    confere.add_argument("--execucao", type=int, required=True, help="a execução do Investigador")
    confere.add_argument("--modelo", required=True, help="nome em config/modelos.yaml")
    confere.add_argument("--config", type=Path, default=Path("config"))
    confere.add_argument("--banco", type=Path, default=banco.CAMINHO_PADRAO)
    confere.set_defaults(rodar=_equipe_metadados)

    chefe = agentes.add_parser("orquestrar", help="leva cada município da busca da lei até a alíquota (RF-24, RF-29)")
    chefe.add_argument("--municipio", type=int, action="append", help="código IBGE; repetível; padrão: todos do Registro")
    chefe.add_argument("--modelo", required=True, help="nome em config/modelos.yaml")
    chefe.add_argument("--decisao", choices=orquestrador.DECISOES, default="fixa", help="quem escolhe o próximo agente")
    chefe.add_argument("--partir-de", type=int, help="execução com as alíquotas que já se tem")
    chefe.add_argument("--aproveitar", type=int, action="append", default=[], help="execução do Investigador já feita; repetível")
    chefe.add_argument("--rodadas", type=int, default=orquestrador.RODADAS, help="limite de decisões por município")
    chefe.add_argument("--ao-mesmo-tempo", type=int, default=4, help="buscas em paralelo, um site por tarefa")
    chefe.add_argument("--fotografias", type=Path, default=coleta.PASTA_PADRAO)
    chefe.add_argument("--relatorios", type=Path, default=Path("dados") / "relatorios")
    chefe.add_argument("--spec", type=Path, default=Path("SPEC.md"))
    chefe.add_argument("--config", type=Path, default=Path("config"))
    chefe.add_argument("--banco", type=Path, default=banco.CAMINHO_PADRAO)
    chefe.set_defaults(rodar=_equipe_orquestrar)

    parar = comandos.add_parser("pausar", help="pede que extrair ou matriz parem depois do par em curso")
    parar.add_argument("--banco", type=Path, default=banco.CAMINHO_PADRAO)
    parar.set_defaults(rodar=_pausar)

    conciliacao = comandos.add_parser("conciliar", help="compara lei e cadastro nacional e monta a fila (C7)")
    conciliacao.add_argument("--execucao", type=int, help="padrão: a mais recente com achado em todos os pares")
    conciliacao.add_argument("--banco", type=Path, default=banco.CAMINHO_PADRAO)
    conciliacao.set_defaults(rodar=_conciliar)

    prata = comandos.add_parser("gabarito", help="monta o gabarito prata: cadastro, conferências e tela (D-27)")
    prata.add_argument("--config", type=Path, default=Path("config"), help="pasta com gabarito.yaml")
    prata.add_argument("--banco", type=Path, default=banco.CAMINHO_PADRAO)
    prata.set_defaults(rodar=_gabarito)

    medir = comandos.add_parser("avaliar", help="mede as execuções completas contra o gabarito (C9)")
    medir.add_argument("--execucao", type=int, action="append", help="padrão: a mais nova de cada configuração")
    medir.add_argument("--comparar", type=int, nargs=2, metavar=("A", "B"), help="B − A, com bootstrap pareado")
    medir.add_argument("--funil", action="store_true", help="em que etapa cada par do gabarito se perde, e o recall")
    medir.add_argument("--json", action="store_true")
    medir.add_argument("--banco", type=Path, default=banco.CAMINHO_PADRAO)
    medir.set_defaults(rodar=_avaliar)

    validar_tela = comandos.add_parser("tela", help="abre a tela de validação no navegador desta máquina (C8)")
    validar_tela.add_argument("--porta", type=int, default=8765, help="0 escolhe uma porta livre")
    validar_tela.add_argument("--abrir", action="store_true", help="abre o navegador")
    validar_tela.add_argument("--banco", type=Path, default=banco.CAMINHO_PADRAO)
    validar_tela.set_defaults(rodar=_tela)

    treino = comandos.add_parser("treino", help="eixo de treino (F6)")
    sub = treino.add_subparsers(required=True, metavar="ação")
    descobrir = sub.add_parser(
        "descobrir", help="sorteia municípios fora dos 30 e acha as leis tributárias no SAPL da câmara (T-24)"
    )
    descobrir.add_argument("--config", type=Path, default=Path("config"), help="Registro principal")
    descobrir.add_argument("--banco", type=Path, default=banco.CAMINHO_PADRAO, help="banco com a lista de serviços")
    descobrir.add_argument("--destino", type=Path, default=Path("config") / "treino", help="Registro de treino")
    descobrir.add_argument("--estado", type=Path, default=Path("dados") / "treino" / "descoberta.json")
    descobrir.add_argument("--alvo", type=int, default=150, help="municípios com fonte a achar")
    descobrir.add_argument("--trabalhadores", type=int, default=8, help="SAPLs consultados ao mesmo tempo")
    descobrir.add_argument("--extrato", type=Path, help="padrão: o extrato baixado por último")
    descobrir.add_argument("--pasta", type=Path, default=download.PASTA_PADRAO)
    descobrir.add_argument("--ibge-url", default=ibge.URL_PADRAO, help="endereço base da API do IBGE")
    descobrir.add_argument("--mapa-sapl", type=Path, help=argparse.SUPPRESS)
    descobrir.set_defaults(rodar=_descobrir)
    rotular = sub.add_parser(
        "rotular", help="monta os rótulos prata (RF-20) e os exemplos de abstenção de uma execução do nível 4 (T-25)"
    )
    rotular.add_argument("--execucao", type=int, required=True, help="execução do Bonsai no nível 4")
    rotular.add_argument("--banco", type=Path, default=Path("dados") / "treino.db")
    rotular.add_argument("--registro", type=Path, default=Path("config"), help="Registro principal, os 30 de fora")
    rotular.add_argument("--jsonl", type=Path, default=Path("dados") / "treino" / "exemplos.jsonl")
    rotular.set_defaults(rodar=_rotular)
    preparar = sub.add_parser("preparar", help="põe os exemplos do Bonsai em fichas do llama.cpp, com corte e divisão (T-28)")
    preparar.add_argument("--exemplos", type=Path, default=Path("dados") / "treino" / "exemplos.jsonl")
    preparar.add_argument("--banco", type=Path, default=Path("dados") / "treino.db")
    preparar.add_argument("--config", type=Path, default=Path("config"), help="Registro principal, os 30 de fora")
    preparar.add_argument("--modelo", default="bonsai-27b", help="nome em config/modelos.yaml")
    preparar.add_argument("--limite", type=int, default=ajuste.LIMITE, help="fichas por exemplo, pedido e resposta")
    preparar.add_argument("--saida", type=Path, default=Path("dados") / "treino" / "bonsai" / "ajuste.jsonl")
    preparar.set_defaults(rodar=_preparar)
    contrastes = sub.add_parser("contrastes", help="pares de resposta certa e errada para o DPO do Bonsai")
    contrastes.add_argument("--ajuste", type=Path, default=Path("dados") / "treino" / "bonsai" / "ajuste.jsonl")
    contrastes.add_argument("--banco", type=Path, default=Path("dados") / "treino.db")
    contrastes.add_argument("--principal", type=Path, default=Path("dados") / "agents_iss.db", help="leis dos 30, que os artigos não podem repetir")
    contrastes.add_argument("--config", type=Path, default=Path("config"), help="Registro principal, os 30 de fora")
    contrastes.add_argument("--modelo", default="bonsai-27b", help="nome em config/modelos.yaml")
    contrastes.add_argument("--treino", type=int, default=400, help="pares de treino")
    contrastes.add_argument("--validacao", type=int, default=80, help="pares de validação")
    contrastes.add_argument("--limite", type=int, default=ajuste.LIMITE, help="fichas por resposta, com o pedido")
    contrastes.add_argument("--saida", type=Path, default=Path("dados") / "treino" / "bonsai" / "contrastes.jsonl")
    contrastes.set_defaults(rodar=_contrastes)
    grupos = sub.add_parser("grupos", help="guarda os trechos que vão ao reranker e as notas dele, por par (T-27)")
    grupos.add_argument("--fonte", choices=("extrato", "gabarito"), required=True, help="de onde vem a alíquota certa")
    grupos.add_argument("--banco", type=Path, required=True)
    grupos.add_argument("--config", type=Path, default=Path("config"), help="Registro principal, os 30 de fora")
    grupos.add_argument("--reranker", help="nome no servidor; padrão: o de config/modelos.yaml")
    grupos.add_argument("--saida", type=Path, required=True)
    grupos.set_defaults(rodar=_grupos)
    comparar_rr = sub.add_parser("comparar-reranker", help="recuperação nos k primeiros de dois arquivos de grupos")
    comparar_rr.add_argument("a", type=Path)
    comparar_rr.add_argument("b", type=Path)
    comparar_rr.add_argument("--k", type=int, default=5)
    comparar_rr.add_argument("--json", action="store_true")
    comparar_rr.set_defaults(rodar=_comparar_reranker)

    atualizar = comandos.add_parser("status", help="grava no SPEC.md a situação dos municípios e os indicadores")
    atualizar.add_argument("--banco", type=Path, default=banco.CAMINHO_PADRAO)
    atualizar.add_argument("--spec", type=Path, default=Path("SPEC.md"))
    atualizar.set_defaults(rodar=_status)
    return raiz


def main(argv: list[str] | None = None) -> int:
    for fluxo in (sys.stdout, sys.stderr):
        fluxo.reconfigure(encoding="utf-8", errors="replace")
    args = _analisador().parse_args(argv)
    try:
        return args.rodar(args)
    except carga.ErroRegistro as e:
        print(f"Registro inválido:\n{e}", file=sys.stderr)
    except (
        ibge.ErroIBGE, status.ErroStatus, ErroNfse, ErroColeta, ErroNormalizacao, ErroIndice, ErroAgente,
        ErroConciliacao, gabarito.ErroGabarito, metricas.ErroAvaliacao,
        llm.ErroServidor, leis.ErroDescoberta, rotulos.ErroRotulos, ajuste_reranker.ErroReranker, ajuste.ErroAjuste,
    ) as e:  # fmt: skip
        print(f"Erro: {e}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
