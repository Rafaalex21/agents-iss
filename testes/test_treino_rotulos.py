"""Rótulos prata e exemplos de abstenção (T-25, RF-19, RF-20). Cada teste cobre um item P de MODOS_DE_FALHA.md.

O banco de treino é montado à mão com o esquema do projeto: um município fora dos 30, serviços, o extrato, trechos
e uma execução do nível 4 com achados no formato que o extrator grava. O comando roda pela linha de comando.
"""

import json
import sqlite3

import pytest

from agents_iss import banco, cli
from agents_iss.agente import extrator
from agents_iss.treino import rotulos

FORA = 2100055  # município fictício fora do Registro principal
TRINTA = 1200401  # Rio Branco, um dos 30
LEI = "Art. 10. Os serviços do subitem 1.05 pagam ISS à alíquota de 3% sobre o preço."
NADA = [
    "Art. 1º Esta lei institui o Código Tributário do Município.",
    "Art. 2º O lançamento será feito pela autoridade fiscal competente.",
    "Art. 3º Os prazos contam-se em dias corridos.",
]
NIVEL4 = "nível 4: gramática do esquema, evidência literal no trecho citado, autoconsistência, refinamento"


def resposta(aliquota=3, evidencia=LEI, trecho="1", encontrou=True):
    return json.dumps({
        "encontrou": encontrou, "aliquota_percentual": aliquota, "base_legal": "Lei 1, art. 10",
        "vigencia_inicio": None, "evidencia": evidencia, "trecho_id": trecho, "confianca": "alta",
        "observacao": None,
    })  # fmt: skip


@pytest.fixture
def db(tmp_path):
    caminho = tmp_path / "treino.db"
    con = sqlite3.connect(caminho)
    con.executescript(banco.ESQUEMA)
    con.execute("INSERT INTO municipio VALUES (?, 'Vila Nova', 'MA', 'Treino', 'Coletado')", (FORA,))
    for i in range(1, 9):
        subitem = f"1.0{i}"
        con.execute("INSERT INTO servico VALUES (?, ?)", (subitem, f"serviço {subitem}"))
        con.execute("INSERT INTO codigo_nacional VALUES (?, ?, 'x')", (f"0{i}0100", subitem))
        con.execute(
            "INSERT INTO nfse_aliquota (codigo_ibge, codigo_nacional, aliquota, extraido_em, origem) "
            "VALUES (?, ?, 3, '2026-09-03', 'extrato')", (FORA, f"0{i}0100"),
        )  # fmt: skip
    con.execute("INSERT INTO fonte VALUES (1, ?, 'lei_iss', 'https://x', 1, NULL)", (FORA,))
    con.execute("INSERT INTO documento VALUES (1, 1, 'https://x', '2026-12-15', 'h', 'application/pdf', 'x.pdf', NULL)")
    for i, texto in enumerate([LEI, *NADA], 1):
        con.execute("INSERT INTO trecho VALUES (?, 1, ?, NULL, ?, NULL)", (i, i, texto))
    con.execute("INSERT INTO execucao VALUES (1, '2026-12-15', 'bonsai.gguf', 'Q2_0', ?, NULL, '0.19.0', NULL)", (NIVEL4,))
    con.commit()
    con.close()
    return caminho


def achado(db, subitem, situacao="com evidência", motivo="votos 3: 3", aliquota=3.0, evidencia=LEI, trecho=1,
           bruta=None, candidatos="1,2,3,4", execucao=1):  # fmt: skip
    with sqlite3.connect(db) as con:
        con.execute(
            "INSERT INTO achado (codigo_ibge, subitem_lc116, aliquota, evidencia, trecho_id, execucao_id, situacao, "
            "motivo, resposta, candidatos) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (FORA, subitem, aliquota, evidencia, trecho, execucao, situacao, motivo,
             resposta(aliquota) if bruta is None else bruta, candidatos),
        )  # fmt: skip


def completar(db, execucao=1, inicio=1):
    """Os pares que faltam viram `não encontrou`, com os candidatos que não dão alíquota."""
    with sqlite3.connect(db) as con:
        feitos = {s for (s,) in con.execute("SELECT subitem_lc116 FROM achado WHERE execucao_id = ?", (execucao,))}
    for i in range(inicio, 9):
        if f"1.0{i}" not in feitos:
            achado(db, f"1.0{i}", "não encontrou", None, None, None, None, resposta(None, None, None, False),
                   "2,3,4", execucao)  # fmt: skip


def rodar(db, tmp_path, capsys, execucao=1):
    jsonl = tmp_path / "exemplos.jsonl"
    codigo = cli.main(["treino", "rotular", "--execucao", str(execucao), "--banco", str(db), "--jsonl", str(jsonl)])
    saida = capsys.readouterr()
    return codigo, saida.out + saida.err, jsonl


def exemplos(db):
    with sqlite3.connect(db) as con:
        return con.execute(
            "SELECT codigo_ibge, subitem_lc116, origem, prompt, resposta, filtros FROM exemplo_treino ORDER BY id"
        ).fetchall()


def test_p01_execucao_errada_ou_incompleta(db, tmp_path, capsys):
    codigo, saida, _ = rodar(db, tmp_path, capsys, execucao=9)
    assert codigo != 0 and "execução 9 não existe" in saida
    with sqlite3.connect(db) as con:
        con.execute("INSERT INTO execucao VALUES (2, 'x', 'bonsai.gguf', 'Q2_0', 'nível 2: gramática', NULL, 'x', NULL)")
    codigo, saida, _ = rodar(db, tmp_path, capsys, execucao=2)
    assert codigo != 0 and "não é do nível 4" in saida
    achado(db, "1.01")
    codigo, saida, _ = rodar(db, tmp_path, capsys)
    assert codigo != 0 and "faltam 7 pares" in saida
    with sqlite3.connect(db) as con:
        assert not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'exemplo_treino'").fetchone()


def test_p02_sem_evidencia_nao_vira_prata(db, tmp_path, capsys):
    achado(db, "1.01", "sem evidência", "evidência não está no trecho 1")
    completar(db)
    codigo, saida, _ = rodar(db, tmp_path, capsys)
    assert codigo == 0
    assert not [e for e in exemplos(db) if e[2] == "prata"]
    assert "sem evidência conferida: 8" in saida


@pytest.mark.parametrize(
    "motivo",
    ["votos 3: 2, 5: 1", "empate na votação (3: 1, 5: 1)", "votos 3: 1", "a evidência casou com tolerância"],
)
def test_p03_amostras_sem_concordancia(db, tmp_path, capsys, motivo):
    achado(db, "1.01", motivo=motivo)
    completar(db)
    rodar(db, tmp_path, capsys)
    assert not [e for e in exemplos(db) if e[2] == "prata"]


def test_p03_unanime_com_dois_votos_entra(db, tmp_path, capsys):
    achado(db, "1.01", motivo="votos 3: 2")
    completar(db)
    rodar(db, tmp_path, capsys)
    assert [e[1] for e in exemplos(db) if e[2] == "prata"] == ["1.01"]


def test_p04_extrato_confere(db, tmp_path, capsys):
    achado(db, "1.01", aliquota=2.0, motivo="votos 2: 3")  # extrato diz 3
    achado(db, "1.02")
    achado(db, "1.03")
    achado(db, "1.04", aliquota=3.004, motivo="votos 3.004: 3")  # dentro da tolerância
    with sqlite3.connect(db) as con:
        # 1.02: outro código nacional com alíquota diferente; 1.03: código sem linha no extrato
        con.execute("INSERT INTO codigo_nacional VALUES ('020200', '1.02', 'x')")
        con.execute("INSERT INTO nfse_aliquota (codigo_ibge, codigo_nacional, aliquota, extraido_em, origem) "
                    "VALUES (?, '020200', 5, 'x', 'x')", (FORA,))  # fmt: skip
        con.execute("INSERT INTO codigo_nacional VALUES ('030300', '1.03', 'x')")
    completar(db)
    rodar(db, tmp_path, capsys)
    prata = [e for e in exemplos(db) if e[2] == "prata"]
    assert [e[1] for e in prata] == ["1.04"]
    assert json.loads(prata[0][5])["aliquota_extrato"] == 3


def test_p05_p06_resposta_com_a_lei_e_pedido_do_extrator(db, tmp_path, capsys):
    copia = "Município: Vila Nova/MA " + LEI.replace("alíquota", "aliquota")
    achado(db, "1.01", bruta=resposta(3, copia, "[1]"))
    completar(db)
    rodar(db, tmp_path, capsys)
    _, _, _, prompt, resp, _ = next(e for e in exemplos(db) if e[2] == "prata")
    resp = json.loads(resp)
    assert resp["evidencia"] == LEI and resp["trecho_id"] == "1" and resp["aliquota_percentual"] == 3
    with sqlite3.connect(db) as con:
        candidatos = extrator._candidatos_gravados(con, "1,2,3,4")
    assert json.loads(prompt) == extrator.mensagens("Vila Nova/MA", "1.01", "serviço 1.01", candidatos)


def test_p07_abstencao_sem_candidato_que_de_aliquota(db, tmp_path, capsys):
    with sqlite3.connect(db) as con:
        for i, texto in enumerate([
            "Art. 20. Nos demais serviços, o imposto será calculado conforme a tabela.",
            "Art. 21. A alíquota será definida em regulamento.",
            "Art. 22. O subitem 1.05 terá tratamento próprio.",
        ], 5):  # fmt: skip
            con.execute("INSERT INTO trecho VALUES (?, 1, ?, NULL, ?, NULL)", (i, i, texto))
    for i in range(1, 5):
        achado(db, f"1.0{i}")  # 4 prata: cabe 1 negativo
    achado(db, "1.05", "não encontrou", None, None, None, None, resposta(None, None, None, False), "1,5,6,7,2,3")
    for i in (6, 7, 8):
        achado(db, f"1.0{i}", "não encontrou", None, None, None, None, resposta(None, None, None, False), "1,2")
    rodar(db, tmp_path, capsys)
    negativos = [e for e in exemplos(db) if e[2] == "negativo"]
    assert len(negativos) == 1
    _, subitem, _, prompt, _, filtros = negativos[0]
    texto = json.loads(prompt)[1]["content"]
    assert "3%" not in texto and "demais" not in texto and "alíquota será" not in texto
    if subitem == "1.05":
        assert "O subitem 1.05" not in texto
        assert set(json.loads(filtros)["removidos"]) == {"1", "5", "6", "7"}
    assert len(json.loads(filtros)["restantes"]) >= 2


def test_p07_menos_de_dois_candidatos_sem_negativo(db, tmp_path, capsys):
    for i in range(1, 5):
        achado(db, f"1.0{i}")
    for i in range(5, 9):
        achado(db, f"1.0{i}", "não encontrou", None, None, None, None, resposta(None, None, None, False), "1,2")
    rodar(db, tmp_path, capsys)
    assert not [e for e in exemplos(db) if e[2] == "negativo"]


def test_p08_proporcao_e_sorteio_fixo(db, tmp_path, capsys):
    for i in range(1, 5):
        achado(db, f"1.0{i}")
    completar(db)
    rodar(db, tmp_path, capsys)
    primeira = exemplos(db)
    assert sum(e[2] == "prata" for e in primeira) == 4
    assert sum(e[2] == "negativo" for e in primeira) == 1
    rodar(db, tmp_path, capsys)
    assert exemplos(db) == primeira
    prata = {e[1] for e in primeira if e[2] == "prata"}
    assert not prata & {e[1] for e in primeira if e[2] == "negativo"}


def test_p09_abstencao_no_esquema(db, tmp_path, capsys):
    for i in range(1, 5):
        achado(db, f"1.0{i}")
    completar(db)
    rodar(db, tmp_path, capsys)
    resp = json.loads(next(e for e in exemplos(db) if e[2] == "negativo")[4])
    assert extrator.fora_do_esquema(resp) is None
    assert resp["encontrou"] is False
    assert resp["aliquota_percentual"] is resp["evidencia"] is resp["trecho_id"] is None


def test_p10_municipio_dos_30(db, tmp_path, capsys):
    with sqlite3.connect(db) as con:
        con.execute("INSERT INTO municipio VALUES (?, 'Rio Branco', 'AC', 'Norte', 'Coletado')", (TRINTA,))
        con.execute("DELETE FROM servico WHERE subitem_lc116 <> '1.01'")
    achado(db, "1.01")
    with sqlite3.connect(db) as con:
        con.execute(
            "INSERT INTO achado (codigo_ibge, subitem_lc116, execucao_id, situacao, candidatos) "
            "VALUES (?, '1.01', 1, 'não encontrou', '2')", (TRINTA,),
        )  # fmt: skip
    codigo, saida, _ = rodar(db, tmp_path, capsys)
    assert codigo != 0 and "RF-19" in saida and str(TRINTA) in saida
    with sqlite3.connect(db) as con:
        assert not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'exemplo_treino'").fetchone()


def test_p11_p12_refeita_sem_duplicar_e_com_filtros(db, tmp_path, capsys):
    for i in range(1, 5):
        achado(db, f"1.0{i}")
    completar(db)
    codigo, saida, jsonl = rodar(db, tmp_path, capsys)
    assert codigo == 0 and "4 prata, 1 de abstenção" in saida
    rodar(db, tmp_path, capsys)
    assert len(exemplos(db)) == 5
    linhas = [json.loads(x) for x in jsonl.read_text(encoding="utf-8").splitlines()]
    assert len(linhas) == 5
    assert [m["role"] for m in linhas[0]["messages"]] == ["system", "user", "assistant"]
    for e in exemplos(db):
        filtros = json.loads(e[5])
        if e[2] == "prata":
            assert filtros == {"votos": 3, "aliquota_extrato": 3, "codigos_nacionais": [f"0{e[1][-1]}0100"]}
        else:
            assert "removidos" in filtros and len(filtros["restantes"]) >= 2


def test_rf19_nenhum_exemplo_dos_30(db, tmp_path, capsys):
    for i in range(1, 5):
        achado(db, f"1.0{i}")
    completar(db)
    rodar(db, tmp_path, capsys)
    from agents_iss.registro import carga

    dos30 = {m.codigo_ibge for m in carga.carregar(rotulos.Path("config")).municipios}
    assert dos30 and not {e[0] for e in exemplos(db)} & dos30
