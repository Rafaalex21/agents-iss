"""Banco SQLite (T-04)."""

ENTIDADES = {
    "municipio": "codigo_ibge nome uf grupo situacao",
    "servico": "subitem_lc116 descricao",
    "codigo_nacional": "codigo subitem_lc116 descricao",
    "fonte": "id codigo_ibge tipo url ativa pendencia",
    "documento": "id fonte_id url coletado_em sha256 tipo_mime caminho_local pendencia",
    "trecho": "id documento_id ordem rotulo texto paginas_ocr",
    "ocr_pagina": "documento_id pagina confianca cobertura situacao",
    "achado": "id codigo_ibge subitem_lc116 aliquota base_legal vigencia_inicio evidencia trecho_id confianca execucao_id "
    "situacao motivo resposta candidatos",
    "trecho_vetor": "trecho_id modelo vetor",
    "nfse_aliquota": "codigo_ibge codigo_nacional aliquota vigencia_inicio vigencia_fim extraido_em origem",
    "conciliacao": "codigo_ibge subitem_lc116 achado_id aliquota_lei aliquota_nfse situacao prioridade",
    "validacao": "id codigo_ibge subitem_lc116 decisao aliquota_final base_legal_final nota validado_em",
    "execucao": "id iniciado_em modelo quantizacao tecnicas adaptador_sha256 versao_spec origem_id",
    "passo": "id execucao_id codigo_ibge agente entrada saida segundos",
    "proposta": "id execucao_id codigo_ibge tipo url motivo sha256 tipo_mime caminho_local situacao conferencia",
    "gabarito": "codigo_ibge subitem_lc116 aliquota origem motivo",
}
CHAVES = {
    "municipio": ["codigo_ibge"],
    "servico": ["subitem_lc116"],
    "codigo_nacional": ["codigo"],
    "nfse_aliquota": ["codigo_ibge", "codigo_nacional", "vigencia_inicio"],
    "conciliacao": ["codigo_ibge", "subitem_lc116"],
    "ocr_pagina": ["documento_id", "pagina"],
    "trecho_vetor": ["trecho_id"],
    "gabarito": ["codigo_ibge", "subitem_lc116"],
}
# o índice lexical: tabela virtual do FTS5 e as tabelas internas dela
FTS5 = {"trecho_fts", "trecho_fts_data", "trecho_fts_idx", "trecho_fts_docsize", "trecho_fts_config"}
FONTE = "    fontes:\n      - tipo: html\n        url: https://a.test/lei\n"
MUNICIPIO = "municipios:\n  - codigo_ibge: 3534401\n    nome: Osasco\n    uf: SP\n    grupo: Polo de serviços\n"


def contar(projeto, tabela):
    with projeto.sql() as con:
        return con.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0]


def test_b01_entidades_com_campos_e_chaves(com_banco):
    with com_banco.sql() as con:
        tabelas = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert tabelas == set(ENTIDADES) | FTS5
        for tabela, campos in ENTIDADES.items():
            info = con.execute(f"PRAGMA table_info({tabela})").fetchall()
            assert [c[1] for c in info] == campos.split(), tabela
            chave = [c[1] for c in sorted(info, key=lambda c: c[5]) if c[5]]
            assert chave == CHAVES.get(tabela, ["id"]), tabela
    assert contar(com_banco, "municipio") == 30
    assert contar(com_banco, "servico") == 20


def test_b02_registro_invalido_nao_cria_banco(projeto):
    projeto.gravar("servicos.yaml", "servicos: []\n")
    r = projeto.rodar("banco", "criar")
    assert r.returncode == 1 and "servicos.yaml" in r.stderr
    assert not projeto.banco.exists()


def test_b03_rodar_de_novo_nao_duplica_nem_apaga(com_banco):
    with com_banco.sql() as con:
        con.execute("INSERT INTO codigo_nacional VALUES ('01.01.01', '1.01', 'Análise')")
    r = com_banco.rodar("banco", "criar")
    assert r.returncode == 0, r.stderr
    assert contar(com_banco, "municipio") == 30 and contar(com_banco, "servico") == 20
    with com_banco.sql() as con:
        assert con.execute("SELECT codigo, subitem_lc116 FROM codigo_nacional").fetchall() == [("01.01.01", "1.01")]


def test_b04_fonte_retirada_fica_inativa(projeto):
    projeto.gravar("municipios.yaml", MUNICIPIO + FONTE)
    assert projeto.rodar("banco", "criar").returncode == 0
    assert projeto.rodar("banco", "criar").returncode == 0
    with projeto.sql() as con:
        assert con.execute("SELECT url, ativa FROM fonte").fetchall() == [("https://a.test/lei", 1)]
    projeto.gravar("municipios.yaml", MUNICIPIO)
    assert projeto.rodar("banco", "criar").returncode == 0
    with projeto.sql() as con:
        assert con.execute("SELECT url, ativa FROM fonte").fetchall() == [("https://a.test/lei", 0)]


def test_b05_municipio_retirado(com_banco):
    with com_banco.sql() as con:
        con.execute("INSERT INTO fonte (codigo_ibge, tipo, url) VALUES (3505708, 'html', 'https://a.test/b')")
    com_banco.gravar("municipios.yaml", MUNICIPIO)
    r = com_banco.rodar("banco", "criar")
    assert r.returncode == 0, r.stderr
    with com_banco.sql() as con:
        assert [x[0] for x in con.execute("SELECT codigo_ibge FROM municipio ORDER BY 1")] == [3505708, 3534401]
    assert "3505708" in r.stderr


def test_b06_banco_sem_origem_da_execucao(com_banco):
    with com_banco.sql() as con:
        con.execute(
            "INSERT INTO execucao (iniciado_em, modelo, quantizacao, tecnicas, versao_spec) "
            "VALUES ('2026-01-01T00:00:00', 'm', 'Q4', 'nível 2: x', '0.1')"
        )
        con.execute("ALTER TABLE execucao DROP COLUMN origem_id")
    r = com_banco.rodar("reconferir")
    assert r.returncode == 1 and "banco criar" in r.stderr
    assert com_banco.rodar("banco", "criar").returncode == 0
    with com_banco.sql() as con:
        assert con.execute("SELECT id, modelo, origem_id FROM execucao").fetchall() == [(1, "m", None)]


def _planos(con, chamada):
    """Os planos das consultas que a chamada faz na tabela de trechos."""
    consultas = []
    con.set_trace_callback(consultas.append)
    chamada()
    con.set_trace_callback(None)
    planos = []
    for sql in consultas:
        if "trecho" in sql and sql.lstrip().upper().startswith("SELECT"):
            planos += [linha[3] for linha in con.execute(f"EXPLAIN QUERY PLAN {sql}")]
    return planos


def test_b07_trechos_do_municipio_e_partes_do_artigo_com_indice(com_banco):
    from agents_iss.indice import busca

    with com_banco.sql() as con:
        con.execute("INSERT INTO municipio (codigo_ibge, nome, uf, grupo) VALUES (1, 'X', 'SP', 'g') "
                    "ON CONFLICT DO NOTHING")  # fmt: skip
        fonte = con.execute("INSERT INTO fonte (codigo_ibge, tipo, url) VALUES (1, 'html', 'https://x.test')").lastrowid
        doc = con.execute(
            "INSERT INTO documento (fonte_id, url, coletado_em, sha256, caminho_local) "
            "VALUES (?, 'https://x.test', '2026-01-01', 'h', 'x')", (fonte,)
        ).lastrowid  # fmt: skip
        con.executemany("INSERT INTO trecho (documento_id, ordem, rotulo, texto) VALUES (?, ?, 'Art. 1', 't')",
                        [(doc, k) for k in range(3)])  # fmt: skip
        # banco de antes do B07: sem os índices
        for (nome,) in con.execute("SELECT name FROM sqlite_master WHERE type = 'index' AND sql IS NOT NULL").fetchall():
            con.execute(f"DROP INDEX {nome}")
    assert com_banco.rodar("banco", "criar").returncode == 0
    with com_banco.sql() as con:
        assert contar(com_banco, "trecho") == 3
        primeiro = con.execute("SELECT MIN(id) FROM trecho").fetchone()[0]
        planos = _planos(con, lambda: busca.trechos_do_municipio(con, 1))
        planos += _planos(con, lambda: busca._partes_do_artigo(con, primeiro))
    assert planos
    assert not [p for p in planos if p.startswith("SCAN t") or p == "SCAN trecho"], planos
