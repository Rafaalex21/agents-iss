"""F3 · Índice de busca (RF-07): modos I01 a I18 de MODOS_DE_FALHA.md.

Os trechos vão direto para o banco; os modelos são o llama-swap falso do conftest.
"""

import json

import yaml

RIO_BRANCO, MACAPA = 1200401, 1600303
SUBITEM = "1.05"


def buscar(p, codigo=RIO_BRANCO, subitem=SUBITEM) -> list[int]:
    r = p.rodar("buscar", str(codigo), subitem, "--json")
    assert r.returncode == 0, r.stderr
    return [c["trecho_id"] for c in json.loads(r.stdout)]


def indexar(p, *extra):
    r = p.rodar("indexar", *extra)
    assert r.returncode == 0, r.stderr
    return r


def distratores(n: int) -> list[tuple[str, str]]:
    return [
        (f"art. {i}", f"Os programas de computador e o licenciamento de uso de programas seguem a regra {i}.")
        for i in range(1, n + 1)
    ]


def test_i01_so_a_fotografia_mais_nova_das_fontes_ativas_do_municipio(semente, llama):
    ativa = semente.fonte(RIO_BRANCO)
    semente.documento(ativa, ("art. 1", "Subitem 1.05, licenciamento: alíquota de 2% (redação antiga)."))
    (novo,) = semente.documento(ativa, ("art. 1", "Subitem 1.05, licenciamento: alíquota de 3%."))
    inativa = semente.fonte(RIO_BRANCO, url="https://exemplo.test/outra", ativa=0)
    semente.documento(inativa, ("art. 9", "Subitem 1.05, licenciamento: alíquota de 4%."))
    semente.documento(semente.fonte(MACAPA), ("art. 2", "Subitem 1.05, licenciamento: alíquota de 5%."))
    indexar(semente.projeto)
    assert buscar(semente.projeto) == [novo]


def test_i02_subitem_citado_so_pelo_numero(semente, llama):
    ids = semente.documento(semente.fonte(RIO_BRANCO), *distratores(40), ("tabela 1, linha 5", "01.05 | 3,00"))
    indexar(semente.projeto)
    assert ids[-1] in buscar(semente.projeto)
    assert "01.05 | 3,00" in llama.de("/v1/rerank")[-1]["documents"]


def test_i03_descricao_com_caracteres_do_fts5(semente, llama):
    semente.documento(semente.fonte(RIO_BRANCO), *distratores(3))
    with semente.projeto.sql() as con:
        con.execute(
            "UPDATE servico SET descricao = ? WHERE subitem_lc116 = ?",
            ('Programas "NEAR" AND (cessão) - OR NOT uso* de ^direito: x', SUBITEM),
        )
    indexar(semente.projeto)
    assert len(buscar(semente.projeto)) == 3


def test_i04_trecho_sem_vetor_e_indexacao_retomada(semente, llama):
    semente.documento(semente.fonte(RIO_BRANCO), *distratores(40))
    r = semente.projeto.rodar("buscar", str(RIO_BRANCO), SUBITEM, "--json")
    assert r.returncode == 1
    assert "agents-iss indexar" in r.stderr

    llama.falhar_depois["/v1/embeddings"] = 1  # o primeiro lote passa, o segundo cai
    r = semente.projeto.rodar("indexar")
    assert r.returncode == 1
    assert "qwen3-embed-0.6b-lote" in r.stderr
    del llama.falhar_depois["/v1/embeddings"]

    antes = len(llama.pedidos)
    indexar(semente.projeto)
    enviados = sum(len(c["input"]) for p, c in llama.pedidos[antes:] if p == "/v1/embeddings")
    assert enviados == 40 - 16
    assert len(buscar(semente.projeto)) == 5


def test_i05_outro_modelo_pede_refazer(semente, llama):
    semente.documento(semente.fonte(RIO_BRANCO), *distratores(3))
    indexar(semente.projeto)
    config = semente.projeto.ler_yaml("modelos.yaml")
    config["embeddings"]["modelo_lote"] = "outro-embed"
    semente.projeto.gravar("modelos.yaml", yaml.safe_dump(config, allow_unicode=True))
    r = semente.projeto.rodar("indexar")
    assert r.returncode == 1
    assert "--refazer" in r.stderr
    indexar(semente.projeto, "--refazer")
    with semente.projeto.sql() as con:
        assert con.execute("SELECT DISTINCT modelo FROM trecho_vetor").fetchall() == [("outro-embed",)]


def test_i05_vetor_com_dimensao_errada(semente, llama):
    semente.documento(semente.fonte(RIO_BRANCO), *distratores(3))
    llama.dimensoes = 32
    r = semente.projeto.rodar("indexar")
    assert r.returncode == 1
    assert "dimens" in r.stderr
    with semente.projeto.sql() as con:
        assert con.execute("SELECT COUNT(*) FROM trecho_vetor").fetchone() == (0,)


def test_i06_indice_acompanha_os_trechos(semente, llama):
    trocado, removido = semente.documento(
        semente.fonte(RIO_BRANCO),
        ("art. 1", "Texto antigo sobre taxas de coleta de lixo."),
        ("art. 2", "Subitem 1.05 revogado."),
    )
    indexar(semente.projeto)
    with semente.projeto.sql() as con:
        con.execute("UPDATE trecho SET texto = ? WHERE id = ?", ("Subitem 1.05, licenciamento: 3%.", trocado))
        doc = con.execute("SELECT documento_id FROM trecho WHERE id = ?", (trocado,)).fetchone()[0]
        novo = con.execute(
            "INSERT INTO trecho (documento_id, ordem, rotulo, texto) VALUES (?, 3, 'art. 3', 'Disposições finais.')",
            (doc,),
        ).lastrowid
        con.execute("DELETE FROM trecho WHERE id = ?", (removido,))
    r = semente.projeto.rodar("buscar", str(RIO_BRANCO), SUBITEM, "--json")
    assert r.returncode == 1  # o texto trocado e o trecho novo ainda não têm vetor

    antes = len(llama.pedidos)
    indexar(semente.projeto)
    enviados = [t for p, c in llama.pedidos[antes:] if p == "/v1/embeddings" for t in c["input"]]
    assert sorted(enviados) == sorted(["Subitem 1.05, licenciamento: 3%.", "Disposições finais."])
    assert buscar(semente.projeto) == [trocado, novo]
    with semente.projeto.sql() as con:
        assert con.execute("SELECT rowid FROM trecho_fts WHERE trecho_fts MATCH 'antigo'").fetchall() == []
        vetores = con.execute("SELECT trecho_id FROM trecho_vetor ORDER BY trecho_id").fetchall()
        assert vetores == con.execute("SELECT id FROM trecho ORDER BY id").fetchall()


def test_i07_reranker_com_erro(semente, llama):
    semente.documento(semente.fonte(RIO_BRANCO), *distratores(3))
    indexar(semente.projeto)
    llama.falhar["/v1/rerank"] = (500, '{"error": "Context size has been exceeded"}')
    r = semente.projeto.rodar("buscar", str(RIO_BRANCO), SUBITEM, "--json")
    assert r.returncode == 1
    assert "qwen3-rerank-0.6b" in r.stderr
    assert "500" in r.stderr
    assert r.stdout == ""


def test_i07_servidor_fora_do_ar(semente, llama):
    semente.documento(semente.fonte(RIO_BRANCO), *distratores(3))
    config = semente.projeto.ler_yaml("modelos.yaml")
    config["servidor"] = "http://127.0.0.1:9"
    semente.projeto.gravar("modelos.yaml", yaml.safe_dump(config, allow_unicode=True))
    r = semente.projeto.rodar("indexar")
    assert r.returncode == 1
    assert "127.0.0.1:9" in r.stderr


def test_i08_reranker_incoerente(semente, llama):
    semente.documento(semente.fonte(RIO_BRANCO), *distratores(3))
    indexar(semente.projeto)
    for resultados in (
        [{"index": 0, "relevance_score": 1}, {"index": 0, "relevance_score": 1}, {"index": 1, "relevance_score": 0}],
        [{"index": 0, "relevance_score": 1}, {"index": 1, "relevance_score": 1}, {"index": 7, "relevance_score": 0}],
        [{"index": 0, "relevance_score": 1}],
    ):
        llama.falhar["/v1/rerank"] = (200, json.dumps({"results": resultados}))
        r = semente.projeto.rodar("buscar", str(RIO_BRANCO), SUBITEM, "--json")
        assert r.returncode == 1, resultados
        assert "reranker" in r.stderr


def test_i09_empate_pelo_id(semente, llama):
    ids = semente.documento(semente.fonte(RIO_BRANCO), *[(f"art. {k}", "Alíquota do subitem 1.05: 3%.") for k in range(7)])
    indexar(semente.projeto)
    assert buscar(semente.projeto) == ids[:5]
    assert buscar(semente.projeto) == ids[:5]


def test_i10_municipio_sem_trechos(semente, llama):
    assert buscar(semente.projeto, MACAPA) == []


PARTE_1 = "Art. 16. As alíquotas são: I - 2% para os subitens 1.05 e 11.02;"
PARTE_2 = "II - 2,9% para os subitens do item 1; III - 5% para os demais."
REGRA_GERAL = "IV - 5% (cinco por cento) para os demais serviços."


def test_i11_partes_seguintes_do_mesmo_artigo(semente, llama):
    ids = semente.documento(
        semente.fonte(RIO_BRANCO),
        ("art. 16", PARTE_1),
        ("art. 16", PARTE_2),
        ("art. 17", "Art. 17. Disposições finais."),
        ("art. 16", "Art. 16 (redação antiga, revogada)."),
        *distratores(40),
    )
    parte_1, parte_2, _, antiga = ids[:4]
    indexar(semente.projeto)
    achados = buscar(semente.projeto)
    assert achados[0] == parte_1 and achados[1] == parte_2
    assert antiga not in achados
    assert len(achados) == len(set(achados))


def test_i11_parte_seguinte_ja_candidata_nao_repete(semente, llama):
    parte_1, parte_2 = semente.documento(
        semente.fonte(RIO_BRANCO), ("art. 16", PARTE_1), ("art. 16", "Subitem 1.05: veja o inciso I.")
    )
    indexar(semente.projeto)
    assert sorted(buscar(semente.projeto)) == [parte_1, parte_2]


def test_i12_regra_geral_entra_como_candidato_a_mais(semente, llama):
    ids = semente.documento(
        semente.fonte(RIO_BRANCO),
        *distratores(40),
        ("art. 20", REGRA_GERAL),
        ("art. 21", "As demais atividades pagam 4% (quatro por cento)."),
    )
    indexar(semente.projeto)
    achados = buscar(semente.projeto)
    assert len(achados) == 6
    assert achados[-1] in ids[-2:]
    assert achados[:5] == [i for i in achados if i not in ids[-2:]]


def test_i12_sem_regra_geral_nada_a_mais(semente, llama):
    semente.documento(semente.fonte(RIO_BRANCO), *distratores(40))
    indexar(semente.projeto)
    assert len(buscar(semente.projeto)) == 5


ARTIGO_57 = "Art. 57. Alíquota conforme Anexo II: I – 2% (dois por cento) para transporte coletivo;"


def test_i13_artigo_de_aliquota_entra_por_ultimo_com_as_partes(semente, llama):
    ids = semente.documento(
        semente.fonte(RIO_BRANCO),
        *distratores(40),
        ("art. 20", REGRA_GERAL),
        ("art. 57", ARTIGO_57),
        ("art. 57", "II – 5% (cinco por cento) nos casos não previstos."),
    )
    regra, parte_1, parte_2 = ids[-3:]
    indexar(semente.projeto)
    achados = buscar(semente.projeto)
    assert achados[-3:] == [regra, parte_1, parte_2]
    assert len(achados) == 8 and len(set(achados)) == 8


def test_i13_artigo_de_aliquota_ja_candidato_nao_repete(semente, llama):
    (artigo,) = semente.documento(
        semente.fonte(RIO_BRANCO), ("art. 57", "Art. 57. Alíquota de 2% para o subitem 1.05, conforme Anexo II.")
    )
    indexar(semente.projeto)
    assert buscar(semente.projeto) == [artigo]


def test_i14_artigo_de_aliquota_de_outro_tributo_nao_entra(semente, llama):
    semente.documento(
        semente.fonte(RIO_BRANCO),
        *distratores(40),
        ("art. 121", "Art. 121. Alíquota do IPTU: 1% (um por cento) do valor venal, conforme Anexo I."),
        ("art. 130", "Art. 130. Alíquota da contribuição de iluminação pública conforme a Tabela do Anexo X."),
    )
    indexar(semente.projeto)
    assert len(buscar(semente.projeto)) == 5


def test_i15_artigo_que_so_cita_o_anexo_nao_entra(semente, llama):
    semente.documento(
        semente.fonte(RIO_BRANCO),
        *distratores(40),
        ("art. 10", "Art. 10. Integra esta Lei o Anexo I; a alíquota segue o regulamento."),
        ("art. 11", "Art. 11. Os serviços do Anexo I pagam 5% (cinco por cento)."),
    )
    indexar(semente.projeto)
    assert len(buscar(semente.projeto)) == 5


def test_i16_so_um_artigo_de_aliquota_o_de_melhor_nota(semente, llama):
    ids = semente.documento(
        semente.fonte(RIO_BRANCO),
        *distratores(40),
        ("art. 87", "Art. 87. Alíquota: 3% (três por cento), conforme Anexo III."),
        ("art. 96", "Art. 96. Alíquota: 2% (dois por cento) na cessão de direito, conforme Anexo II."),
    )
    art_87, art_96 = ids[-2:]
    indexar(semente.projeto)
    achados = buscar(semente.projeto)
    assert len(achados) == 6 and achados[-1] == art_96 and art_87 not in achados
