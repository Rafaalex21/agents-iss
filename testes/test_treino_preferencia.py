"""Pares de preferência do DPO do Bonsai: modos D01 a D08 de MODOS_DE_FALHA.md."""

import json
import random
import sqlite3
from collections import defaultdict

import pytest

from agents_iss import banco
from agents_iss.agente import extrator
from agents_iss.indice.busca import Candidato
from agents_iss.treino import preferencia
from agents_iss.treino.ajuste import LIMITE, ErroAjuste
from agents_iss.treino.rotulos import ABSTENCAO

PROPRIA = "Art. 10. Os serviços do subitem 1.05 pagam ISS à alíquota de 5% sobre o preço."
GERAL = "Art. 11. Os demais serviços da lista pagam ISS à alíquota de 5% sobre o preço."
OUTRO = "Art. 12. O lançamento será feito pela autoridade fiscal competente no prazo de trinta dias."
CODIGOS = [2100055 + i for i in range(60)]


class Contador:
    def pedido(self, mensagens):
        return "\n".join(m["content"] for m in mensagens)

    def contar(self, texto):
        return list(range(len(texto.split())))


def criar(caminho, textos):
    con = sqlite3.connect(caminho)
    con.executescript(banco.ESQUEMA)
    con.execute("INSERT INTO servico VALUES ('1.05', 'licenciamento de programas')")
    for i, codigo in enumerate(CODIGOS):
        con.execute("INSERT INTO municipio VALUES (?, ?, 'MA', 'Treino', 'Coletado')", (codigo, f"Vila {i}"))
    con.execute("INSERT INTO fonte VALUES (1, ?, 'lei_iss', 'https://x', 1, NULL)", (CODIGOS[0],))
    con.execute("INSERT INTO documento VALUES (1, 1, 'https://x', '2026-12-15', 'h', 'application/pdf', 'x.pdf', NULL)")
    for i, texto in enumerate(textos):
        con.execute("INSERT INTO trecho VALUES (?, 1, ?, ?, ?, NULL)", (101 + i, i, f"art. {10 + i}", texto))
    con.commit()
    con.close()


def exemplo(codigo, tipo, parte="treino", aliquota=5):
    texto, tid = {"propria": (PROPRIA, 101), "geral": (GERAL, 102), "nada": (None, None)}[tipo]
    certa = dict(ABSTENCAO) if texto is None else {
        "encontrou": True, "aliquota_percentual": aliquota, "base_legal": "art. 10",
        "evidencia": texto.replace("5%", f"{aliquota}%"), "trecho_id": str(tid), "confianca": "alta", "observacao": None,
    }  # fmt: skip
    ids = [i for i in (101, 102, 103) if texto is not None or i == 103]
    return {"codigo_ibge": codigo, "subitem": "1.05", "origem": "prata", "candidatos": ids, "resposta": certa, "parte": parte}


def exemplos():
    tipos = ["propria", "geral", "nada"]
    return [exemplo(c, tipos[i % 3], "treino" if i < 45 else "validacao") for i, c in enumerate(CODIGOS)]


def rodar(tmp_path, linhas, treino=24, validacao=8, excluir=frozenset(), principal=(OUTRO,), limite=LIMITE):
    criar(tmp_path / "treino.db", [PROPRIA, GERAL, OUTRO])
    criar(tmp_path / "principal.db", principal)
    entrada, saida = tmp_path / "ajuste.jsonl", tmp_path / "contrastes.jsonl"
    entrada.write_text("".join(json.dumps(x) + "\n" for x in linhas), encoding="utf-8")
    r = preferencia.contrastes(
        entrada, tmp_path / "treino.db", tmp_path / "principal.db", Contador(), set(excluir), saida, treino, validacao, limite
    )
    return r, [json.loads(x) for x in saida.read_text(encoding="utf-8").splitlines()]


def test_d01_municipio_dos_30(tmp_path):
    with pytest.raises(ErroAjuste, match=str(CODIGOS[3])):
        rodar(tmp_path, exemplos(), excluir={CODIGOS[3]})
    assert not (tmp_path / "contrastes.jsonl").exists()


def test_d02_redacao_igual_a_de_um_dos_30(tmp_path):
    copia = "Art. 77. Aplica-se a alíquota de 2% a eles, aos prestadores que não tenham débito inscrito em dívida ativa municipal."
    with pytest.raises(ErroAjuste, match="adimplência"):
        rodar(tmp_path, exemplos(), principal=(OUTRO, copia))
    assert not (tmp_path / "contrastes.jsonl").exists()


def test_d03_certa_confere_e_errada_tem_outra_aliquota(tmp_path):
    _, pares = rodar(tmp_path, exemplos())
    assert pares
    for p in pares:
        enviados = [Candidato(i, r, t, 0.0) for i, r, t in p["enviados"]]
        esperado = "com evidência" if p["certa"]["encontrou"] else "não encontrou"
        assert extrator.conferir(p["certa"], enviados, p["subitem"]).situacao == esperado
        assert p["certa"]["aliquota_percentual"] != p["errada"]["aliquota_percentual"]
        if p["tipo"] == "condicao":
            assert p["errada"]["trecho_id"] == str(p["inserido"])
            if p["certa"]["encontrou"]:
                assert p["errada"]["aliquota_percentual"] < p["certa"]["aliquota_percentual"]
        else:
            assert p["certa"]["trecho_id"] == str(p["inserido"])


def test_d03_sem_aliquota_menor_nao_ha_condicao(tmp_path):
    r, pares = rodar(tmp_path, [exemplo(c, "propria", aliquota=2) for c in CODIGOS[:10]])
    assert pares == []


def test_d04_especifica_so_contra_regra_geral_ou_abstencao(tmp_path):
    _, pares = rodar(tmp_path, exemplos())
    especificas = [p for p in pares if p["tipo"] == "especifica"]
    assert especificas
    assert all(not p["errada"]["encontrou"] or p["errada"]["evidencia"] == GERAL for p in especificas)


def test_d05_contrapeso_posicao_e_numero(tmp_path):
    _, pares = rodar(tmp_path, exemplos())
    for parte in ("treino", "validacao"):
        n = {t: sum(p["parte"] == parte and p["tipo"] == t for p in pares) for t in ("condicao", "especifica")}
        assert n["especifica"] > 0 and n["condicao"] <= 3 * n["especifica"]
    posicoes = {[e[0] for e in p["enviados"]].index(p["inserido"]) for p in pares}
    assert len(posicoes) > 2
    for p in pares:
        ids = [e[0] for e in p["enviados"]]
        assert len(ids) == len(set(ids)) and p["inserido"] not in (101, 102, 103)
        assert min(abs(p["inserido"] - i) for i in (101, 102, 103)) <= 25


def test_d05_sem_especifica_possivel_a_condicao_nao_entra_sozinha(tmp_path):
    r, pares = rodar(tmp_path, [exemplo(c, "propria") for c in CODIGOS[:20]])
    assert pares == [] and r.fora["condição acima de 3 para 1"] > 0


def test_d06_partes_sem_municipio_nem_redacao_em_comum(tmp_path):
    _, pares = rodar(tmp_path, exemplos())
    for campo in ("codigo_ibge", "molde"):
        lados = defaultdict(set)
        for p in pares:
            lados[p["parte"]].add(p[campo])
        assert lados["treino"] and lados["validacao"] and not lados["treino"] & lados["validacao"]


def test_d07_corta_os_reais_do_fim_e_guarda_citado_e_inserido(tmp_path):
    _, livres = rodar(tmp_path, exemplos())
    maior = max(len(p["ids_pedido"]) + max(len(p["ids_certa"]), len(p["ids_errada"])) for p in livres)
    outra = tmp_path / "outra"
    outra.mkdir()
    r, pares = rodar(outra, exemplos(), limite=maior - 10)
    assert any(len(p["enviados"]) < 4 for p in pares)
    for p in pares:
        assert len(p["ids_pedido"]) + max(len(p["ids_certa"]), len(p["ids_errada"])) <= maior - 10
        ids = {e[0] for e in p["enviados"]}
        assert p["inserido"] in ids
        assert not p["certa"]["encontrou"] or int(p["certa"]["trecho_id"]) in ids


@pytest.mark.parametrize(
    ("aliquota", "encontrou", "bruta", "troca"),
    [(2, True, None, True), (5, True, None, False), (None, False, None, True), (None, None, "não é json", False)],
)
def test_d08_errada_do_proprio_modelo(tmp_path, aliquota, encontrou, bruta, troca):
    _, pares = rodar(tmp_path, exemplos())
    par = next(p for p in pares if p["tipo"] == "condicao" and p["certa"]["encontrou"])
    if bruta is None:
        base = {**par["errada"], "aliquota_percentual": aliquota} if encontrou else dict(ABSTENCAO)
        bruta = json.dumps(base, ensure_ascii=False)
    antes = par["errada"]
    assert preferencia.trocar_errada(par, bruta, Contador()) is troca
    assert par["origem_errada"] == ("modelo" if troca else "escrita")
    assert (par["errada"] == antes) is (not troca)


def test_mesma_semente_mesmos_pares(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    assert rodar(tmp_path / "a", exemplos())[1] == rodar(tmp_path / "b", exemplos())[1]


def test_validacao_nao_muda_com_o_tamanho_do_treino(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    a, b = (
        [p for p in rodar(tmp_path / d, exemplos(), treino=n)[1] if p["parte"] == "validacao"] for d, n in (("a", 24), ("b", 8))
    )
    assert a == b and a


def test_moldes_tem_uma_frase_com_a_aliquota():
    sorteio = random.Random(1)
    for m in preferencia.MOLDES:
        for v in preferencia.ALIQUOTAS:
            _, texto, frase = preferencia.artigo(m, "1.05", v, sorteio)
            assert frase in texto and extrator.contem_aliquota(frase, v), (m.nome, v)
            assert "«" not in texto and "{" not in texto
            assert " de os " not in texto and " a os " not in texto
