"""Linha de comando do Agents ISS."""

import argparse
import sys
from pathlib import Path

from . import banco, status
from .registro import carga, ibge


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
    except (ibge.ErroIBGE, status.ErroStatus) as e:
        print(f"Erro: {e}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
