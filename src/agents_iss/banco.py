"""Banco SQLite com as entidades da seção 6 do SPEC.md.

A entidade `exemplo_treino` só é criada na fase F6.
"""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from .registro.carga import Registro

CAMINHO_PADRAO = Path("dados") / "agents_iss.db"

ESQUEMA = """
CREATE TABLE IF NOT EXISTS municipio (
  codigo_ibge INTEGER PRIMARY KEY,
  nome        TEXT NOT NULL,
  uf          TEXT NOT NULL,
  grupo       TEXT NOT NULL,
  situacao    TEXT NOT NULL DEFAULT 'A mapear'
);
CREATE TABLE IF NOT EXISTS servico (
  subitem_lc116 TEXT PRIMARY KEY,
  descricao     TEXT NOT NULL
);
-- um subitem da lei pode ter vários códigos nacionais
CREATE TABLE IF NOT EXISTS codigo_nacional (
  codigo        TEXT NOT NULL,
  subitem_lc116 TEXT NOT NULL REFERENCES servico ON DELETE CASCADE,
  descricao     TEXT NOT NULL,
  PRIMARY KEY (codigo)
);
CREATE TABLE IF NOT EXISTS fonte (
  id          INTEGER PRIMARY KEY,
  codigo_ibge INTEGER NOT NULL REFERENCES municipio,
  tipo        TEXT NOT NULL,
  url         TEXT NOT NULL,
  ativa       INTEGER NOT NULL DEFAULT 1 CHECK (ativa IN (0, 1)),
  pendencia   TEXT,
  UNIQUE (codigo_ibge, url)
);
CREATE TABLE IF NOT EXISTS documento (
  id            INTEGER PRIMARY KEY,
  fonte_id      INTEGER NOT NULL REFERENCES fonte,
  url           TEXT NOT NULL,
  coletado_em   TEXT NOT NULL,
  sha256        TEXT NOT NULL,
  tipo_mime     TEXT,
  caminho_local TEXT NOT NULL,
  pendencia     TEXT
);
CREATE TABLE IF NOT EXISTS trecho (
  id           INTEGER PRIMARY KEY,
  documento_id INTEGER NOT NULL REFERENCES documento,
  ordem        INTEGER NOT NULL,
  rotulo       TEXT,
  texto        TEXT NOT NULL,
  paginas_ocr  TEXT  -- páginas lidas por OCR de onde veio o texto, como "3,4"
);
-- cada página que passou pelo OCR local; situacao: lida, revisar ou em branco
CREATE TABLE IF NOT EXISTS ocr_pagina (
  documento_id INTEGER NOT NULL REFERENCES documento,
  pagina       INTEGER NOT NULL,
  confianca    REAL,
  cobertura    REAL,
  situacao     TEXT NOT NULL CHECK (situacao IN ('lida', 'revisar', 'em branco')),
  PRIMARY KEY (documento_id, pagina)
);
CREATE TABLE IF NOT EXISTS achado (
  id              INTEGER PRIMARY KEY,
  codigo_ibge     INTEGER NOT NULL REFERENCES municipio,
  subitem_lc116   TEXT NOT NULL REFERENCES servico,
  aliquota        REAL,
  base_legal      TEXT,
  vigencia_inicio TEXT,
  evidencia       TEXT,
  trecho_id       INTEGER REFERENCES trecho,
  confianca       TEXT,
  execucao_id     INTEGER NOT NULL REFERENCES execucao,
  situacao        TEXT NOT NULL CHECK (
    situacao IN ('com evidência', 'sem evidência', 'não encontrou', 'sem trechos', 'fora do esquema')
  ),
  motivo          TEXT,  -- por que a evidência não conferiu, ou o erro do servidor
  resposta        TEXT,  -- resposta do modelo como veio
  candidatos      TEXT   -- trechos que o modelo recebeu, como "12,15,3"
);
-- índice lexical (BM25) e vetorial dos trechos (C4); os gatilhos acompanham inclusão, troca e remoção
CREATE VIRTUAL TABLE IF NOT EXISTS trecho_fts USING fts5(
  texto, content='trecho', content_rowid='id', tokenize='unicode61 remove_diacritics 2'
);
CREATE TABLE IF NOT EXISTS trecho_vetor (
  trecho_id INTEGER PRIMARY KEY REFERENCES trecho ON DELETE CASCADE,
  modelo    TEXT NOT NULL,
  vetor     BLOB NOT NULL  -- float32, norma 1
);
CREATE TRIGGER IF NOT EXISTS trecho_fts_inclui AFTER INSERT ON trecho BEGIN
  INSERT INTO trecho_fts (rowid, texto) VALUES (new.id, new.texto);
END;
CREATE TRIGGER IF NOT EXISTS trecho_fts_remove AFTER DELETE ON trecho BEGIN
  INSERT INTO trecho_fts (trecho_fts, rowid, texto) VALUES ('delete', old.id, old.texto);
  DELETE FROM trecho_vetor WHERE trecho_id = old.id;
END;
CREATE TRIGGER IF NOT EXISTS trecho_fts_troca AFTER UPDATE OF texto ON trecho BEGIN
  INSERT INTO trecho_fts (trecho_fts, rowid, texto) VALUES ('delete', old.id, old.texto);
  INSERT INTO trecho_fts (rowid, texto) VALUES (new.id, new.texto);
  DELETE FROM trecho_vetor WHERE trecho_id = new.id;
END;
-- aliquota vazia registra que o cadastro nacional não tem alíquota vigente para o código
CREATE TABLE IF NOT EXISTS nfse_aliquota (
  codigo_ibge     INTEGER NOT NULL,
  codigo_nacional TEXT NOT NULL,
  aliquota        REAL,
  vigencia_inicio TEXT NOT NULL DEFAULT '',
  vigencia_fim    TEXT NOT NULL DEFAULT '',
  extraido_em     TEXT NOT NULL,
  origem          TEXT NOT NULL,
  PRIMARY KEY (codigo_ibge, codigo_nacional, vigencia_inicio)
);
-- prioridade vazia: o par não entrou na fila da tela
CREATE TABLE IF NOT EXISTS conciliacao (
  codigo_ibge   INTEGER NOT NULL REFERENCES municipio,
  subitem_lc116 TEXT NOT NULL REFERENCES servico,
  achado_id     INTEGER REFERENCES achado,
  aliquota_lei  REAL,
  aliquota_nfse REAL,
  situacao      TEXT NOT NULL CHECK (
    situacao IN ('DIVERGE', 'FORA_DA_FAIXA', 'AUSENTE_NA_BASE', 'SEM_EVIDENCIA', 'CONFERE')
  ),
  prioridade    INTEGER,
  PRIMARY KEY (codigo_ibge, subitem_lc116)
);
CREATE TABLE IF NOT EXISTS validacao (
  id               INTEGER PRIMARY KEY,
  codigo_ibge      INTEGER NOT NULL REFERENCES municipio,
  subitem_lc116    TEXT NOT NULL REFERENCES servico,
  decisao          TEXT NOT NULL CHECK (decisao IN ('confirmar', 'corrigir', 'rejeitar', 'adiar')),
  aliquota_final   REAL,
  base_legal_final TEXT,
  nota             TEXT,
  validado_em      TEXT NOT NULL
);
-- gabarito prata (D-27): refeito inteiro por `agents-iss gabarito`
CREATE TABLE IF NOT EXISTS gabarito (
  codigo_ibge   INTEGER NOT NULL REFERENCES municipio,
  subitem_lc116 TEXT NOT NULL REFERENCES servico,
  aliquota      REAL NOT NULL,
  origem        TEXT NOT NULL CHECK (origem IN ('cadastro', 'conferência', 'tela')),
  motivo        TEXT,
  PRIMARY KEY (codigo_ibge, subitem_lc116)
);
CREATE TABLE IF NOT EXISTS execucao (
  id               INTEGER PRIMARY KEY,
  iniciado_em      TEXT NOT NULL,
  modelo           TEXT NOT NULL,
  quantizacao      TEXT NOT NULL,
  tecnicas         TEXT NOT NULL,
  adaptador_sha256 TEXT,
  versao_spec      TEXT NOT NULL,
  origem_id        INTEGER REFERENCES execucao(id)  -- a execução reconferida, sem o modelo (E01)
);
-- cada chamada de um agente da equipe (F8, RF-29): o que ele recebeu e o que respondeu
CREATE TABLE IF NOT EXISTS passo (
  id          INTEGER PRIMARY KEY,
  execucao_id INTEGER NOT NULL REFERENCES execucao(id),
  codigo_ibge INTEGER NOT NULL REFERENCES municipio,
  agente      TEXT NOT NULL,
  entrada     TEXT NOT NULL,
  saida       TEXT NOT NULL,
  segundos    REAL NOT NULL
);
-- a fonte que o Investigador achou (F8); só entra no Registro depois de conferida
CREATE TABLE IF NOT EXISTS proposta (
  id            INTEGER PRIMARY KEY,
  execucao_id   INTEGER NOT NULL REFERENCES execucao(id),
  codigo_ibge   INTEGER NOT NULL REFERENCES municipio,
  tipo          TEXT NOT NULL,
  url           TEXT NOT NULL,
  motivo        TEXT,
  sha256        TEXT NOT NULL,
  tipo_mime     TEXT NOT NULL,
  caminho_local TEXT NOT NULL,
  situacao      TEXT NOT NULL DEFAULT 'proposta' CHECK (situacao IN ('proposta', 'aceita', 'recusada')),
  conferencia   TEXT  -- por que foi aceita ou recusada
);
-- B07: a busca pega os trechos do município pela fonte e pelo documento, e as partes do artigo pela ordem
CREATE INDEX IF NOT EXISTS documento_fonte ON documento (fonte_id);
CREATE INDEX IF NOT EXISTS trecho_documento ON trecho (documento_id, ordem);
"""


@contextmanager
def conectar(caminho: Path) -> Iterator[sqlite3.Connection]:
    """Abre o banco numa transação: grava tudo ou nada."""
    con = sqlite3.connect(caminho)
    try:
        con.execute("PRAGMA foreign_keys = ON")
        with con:
            yield con
    finally:
        con.close()


def _colunas(con: sqlite3.Connection, tabela: str) -> set[str]:
    return {c[1] for c in con.execute(f"PRAGMA table_info({tabela})")}


def esquema_atual(con: sqlite3.Connection) -> bool:
    return (
        bool(_colunas(con, "codigo_nacional"))
        and "vigencia_fim" in _colunas(con, "nfse_aliquota")
        and all("pendencia" in _colunas(con, tabela) for tabela in ("fonte", "documento"))
        and "paginas_ocr" in _colunas(con, "trecho")
        and bool(_colunas(con, "ocr_pagina"))
        and "situacao" in _colunas(con, "achado")
        and bool(_colunas(con, "trecho_vetor"))
        and bool(_colunas(con, "gabarito"))
        and "origem_id" in _colunas(con, "execucao")
        and bool(_colunas(con, "passo"))
        and "conferencia" in _colunas(con, "proposta")
    )


def _atualizar_esquema(con: sqlite3.Connection) -> None:
    """Leva um banco de uma fase anterior ao esquema atual."""
    if "codigo_nacional" in _colunas(con, "servico"):
        con.execute("ALTER TABLE servico DROP COLUMN codigo_nacional")
    antiga = _colunas(con, "nfse_aliquota")
    if antiga and "vigencia_fim" not in antiga:
        con.execute("DROP TABLE nfse_aliquota")  # cópia do extrato: `nfse carregar` refaz
    for tabela in ("fonte", "documento"):
        colunas = _colunas(con, tabela)
        if colunas and "pendencia" not in colunas:
            con.execute(f"ALTER TABLE {tabela} ADD COLUMN pendencia TEXT")
    trecho = _colunas(con, "trecho")
    if trecho and "paginas_ocr" not in trecho:
        con.execute("ALTER TABLE trecho ADD COLUMN paginas_ocr TEXT")
    execucao = _colunas(con, "execucao")
    if execucao and "origem_id" not in execucao:
        con.execute("ALTER TABLE execucao ADD COLUMN origem_id INTEGER REFERENCES execucao(id)")
    proposta = _colunas(con, "proposta")
    if proposta and "conferencia" not in proposta:
        con.execute("ALTER TABLE proposta ADD COLUMN situacao TEXT NOT NULL DEFAULT 'proposta'")
        con.execute("ALTER TABLE proposta ADD COLUMN conferencia TEXT")
    achado = _colunas(con, "achado")
    if achado and "situacao" not in achado:
        if con.execute("SELECT COUNT(*) FROM achado").fetchone()[0]:
            for coluna in ("situacao", "motivo", "resposta", "candidatos"):
                con.execute(f"ALTER TABLE achado ADD COLUMN {coluna} TEXT")
        else:
            con.execute("DROP TABLE achado")  # vazia até a F3: o ESQUEMA recria com a situação


def criar(caminho: Path, registro: Registro) -> list[str]:
    """Cria o que faltar e carrega o Registro. Pode ser repetido. Devolve avisos."""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with conectar(caminho) as con:
        _atualizar_esquema(con)
        tinha_indice = bool(_colunas(con, "trecho_fts"))
        con.executescript(ESQUEMA)
        if not tinha_indice:  # banco de uma fase anterior: o índice lexical nasce com os trechos que já existem
            con.execute("INSERT INTO trecho_fts (trecho_fts) VALUES ('rebuild')")
        con.executemany(
            "INSERT INTO municipio (codigo_ibge, nome, uf, grupo) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (codigo_ibge) DO UPDATE SET nome = excluded.nome, uf = excluded.uf, grupo = excluded.grupo",
            [(m.codigo_ibge, m.nome, m.uf, m.grupo) for m in registro.municipios],
        )
        con.executemany(
            "INSERT INTO servico (subitem_lc116, descricao) VALUES (?, ?) "
            "ON CONFLICT (subitem_lc116) DO UPDATE SET descricao = excluded.descricao",
            [(s.subitem_lc116, s.descricao) for s in registro.servicos],
        )
        _carregar_fontes(con, registro)
        return [
            *_retirar(con, "municipio", "codigo_ibge", {m.codigo_ibge for m in registro.municipios}),
            *_retirar(con, "servico", "subitem_lc116", {s.subitem_lc116 for s in registro.servicos}),
        ]


def _carregar_fontes(con: sqlite3.Connection, registro: Registro) -> None:
    """A fonte que saiu do Registro fica inativa. A pendência da inativa é o motivo do Registro;
    a da ativa é a que o Coletor anotou."""
    fontes = [
        (m.codigo_ibge, f.tipo, f.url, int(f.ativa), None if f.ativa else f.motivo)
        for m in registro.municipios
        for f in m.fontes
    ]
    registradas = {(codigo, url) for codigo, _, url, _, _ in fontes}
    saiu = [chave for chave in con.execute("SELECT codigo_ibge, url FROM fonte") if chave not in registradas]
    con.executemany("UPDATE fonte SET ativa = 0 WHERE codigo_ibge = ? AND url = ?", saiu)
    con.executemany(
        "INSERT INTO fonte (codigo_ibge, tipo, url, ativa, pendencia) VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT (codigo_ibge, url) DO UPDATE SET tipo = excluded.tipo, ativa = excluded.ativa, "
        "pendencia = CASE WHEN excluded.ativa = 0 THEN excluded.pendencia "
        "WHEN fonte.ativa = 0 THEN NULL ELSE fonte.pendencia END",
        fontes,
    )


def _retirar(con: sqlite3.Connection, tabela: str, chave: str, no_registro: set) -> list[str]:
    """Apaga o que saiu do Registro e não tem dados ligados; o resto fica, com aviso."""
    avisos = []
    sobras = [v for (v,) in con.execute(f"SELECT {chave} FROM {tabela}") if v not in no_registro]
    for valor in sobras:
        try:
            con.execute(f"DELETE FROM {tabela} WHERE {chave} = ?", (valor,))
        except sqlite3.IntegrityError:
            avisos.append(
                f"{tabela} {valor} saiu do Registro, mas tem dados no banco: foi mantido e segue contando"
            )
    return avisos
