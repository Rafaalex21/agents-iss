"""RF-01 e RF-02: validação do Registro pela linha de comando."""

import re

import pytest

from conftest import resposta_ibge

SERVICO = '  - subitem_lc116: "1.01"\n    descricao: Sistemas\n'
MUNICIPIO = "  - codigo_ibge: 3534401\n    nome: Osasco\n    uf: SP\n    grupo: Polo de serviços\n"


def validar(projeto, *args):
    return projeto.rodar("registro", "validar", *(args or ("--sem-ibge",)))


def deve_falhar(r, arquivo, linha=None, campo=None):
    assert r.returncode == 1, r.stdout + r.stderr
    assert arquivo in r.stderr
    if linha is not None:
        assert re.search(rf"linha {linha}\b", r.stderr), r.stderr
    if campo is not None:
        assert campo in r.stderr, r.stderr
    assert "Traceback" not in r.stderr


def test_registro_do_repositorio_passa_com_30_municipios_e_20_servicos(projeto, ibge):
    r = validar(projeto, "--ibge-url", ibge.url)
    assert r.returncode == 0, r.stderr
    assert "30 municípios" in r.stdout and "20 serviços" in r.stdout
    assert "IBGE" in r.stdout
    assert ibge.pedidos


def test_sem_ibge_avisa_que_nao_conferiu(projeto):
    r = validar(projeto)
    assert r.returncode == 0, r.stderr
    assert "não conferidos" in r.stdout


def test_r01_arquivo_ausente(projeto):
    (projeto.pasta / "config" / "servicos.yaml").unlink()
    deve_falhar(validar(projeto), "servicos.yaml")


def test_r02_arquivo_vazio(projeto):
    projeto.gravar("servicos.yaml", "")
    deve_falhar(validar(projeto), "servicos.yaml", 1)


def test_r03_sintaxe(projeto):
    projeto.gravar("servicos.yaml", 'servicos:\n  - subitem_lc116: "1.01\n')
    deve_falhar(validar(projeto), "servicos.yaml", 3)


def test_r04_nao_utf8(projeto):
    (projeto.pasta / "config" / "servicos.yaml").write_bytes(b"servicos:\n  - descricao: Sa\xfade\n")
    deve_falhar(validar(projeto), "servicos.yaml", 2)


@pytest.mark.parametrize(
    "arquivo, texto, linha, campo",
    [
        pytest.param("servicos.yaml", 'servicos:\n  - subitem_lc116: "1.01"\n', 2, "descricao", id="r05_ausente"),
        pytest.param("servicos.yaml", "servicos:\n" + SERVICO + "    descrição: x\n", 4, "descrição", id="r06_extra"),
        pytest.param(
            "municipios.yaml",
            "municipios:\n" + MUNICIPIO.replace("3534401", '"3534401"'),
            2,
            "codigo_ibge",
            id="r07_texto",
        ),
        pytest.param(
            "servicos.yaml", "servicos:\n" + SERVICO.replace('"1.01"', "10.05"), 2, "subitem_lc116", id="r08_numero"
        ),
        pytest.param(
            "municipios.yaml", "municipios:\n" + MUNICIPIO.replace("3534401", "353440"), 2, "codigo_ibge", id="r09_digitos"
        ),
        pytest.param("municipios.yaml", "municipios:\n" + MUNICIPIO.replace("SP", "XX"), 4, "uf", id="r10_uf"),
        pytest.param("municipios.yaml", "municipios:\n" + MUNICIPIO * 2, 6, "codigo_ibge", id="r11_municipio_repetido"),
        pytest.param("servicos.yaml", "servicos:\n" + SERVICO * 2, 4, "subitem_lc116", id="r12_subitem_repetido"),
        pytest.param("municipios.yaml", "municipios:\n" + MUNICIPIO + "    uf: RJ\n", 6, "uf", id="r13_chave_repetida"),
        pytest.param(
            "municipios.yaml",
            "municipios:\n" + MUNICIPIO + "    fontes:\n      - tipo: html\n        url: ftp://x\n",
            8,
            "url",
            id="r14_url",
        ),
        pytest.param(
            "municipios.yaml",
            "municipios:\n" + MUNICIPIO + "    fontes:\n" + "      - tipo: html\n        url: https://a.test/x\n" * 2,
            10,
            "url",
            id="r15_url_repetida",
        ),
        pytest.param("servicos.yaml", "servicos: []\n", 1, "servicos", id="r16_lista_vazia"),
        pytest.param(
            "municipios.yaml",
            "municipios:\n" + MUNICIPIO + "    fontes:\n      - tipo: lei\n        url: https://a.test/x\n        ativa: false\n",
            7,
            "motivo",
            id="r18_inativa_sem_motivo",
        ),
    ],
)
def test_arquivo_invalido_aponta_linha_e_campo(projeto, arquivo, texto, linha, campo):
    projeto.gravar(arquivo, texto)
    deve_falhar(validar(projeto), arquivo, linha, campo)


def test_r17_todos_os_erros_de_uma_vez(projeto):
    projeto.gravar("municipios.yaml", "municipios:\n" + MUNICIPIO.replace("SP", "XX"))
    projeto.gravar("servicos.yaml", "servicos: []\n")
    r = validar(projeto)
    deve_falhar(r, "municipios.yaml", 4, "uf")
    assert "servicos.yaml" in r.stderr


# ---------- IBGE ----------


def test_i01_codigo_inexistente(projeto, ibge):
    del ibge.municipios[3534401]
    deve_falhar(validar(projeto, "--ibge-url", ibge.url), "municipios.yaml", campo="3534401")


def test_i02_nome_divergente(projeto, ibge):
    ibge.municipios[3534401] = resposta_ibge(3534401, "Osascão", "SP")
    r = validar(projeto, "--ibge-url", ibge.url)
    deve_falhar(r, "municipios.yaml", campo="nome")
    assert "Osascão" in r.stderr and "'Osasco'" in r.stderr


def test_i03_uf_divergente(projeto, ibge):
    ibge.municipios[3534401] = resposta_ibge(3534401, "Osasco", "RJ")
    deve_falhar(validar(projeto, "--ibge-url", ibge.url), "municipios.yaml", campo="uf")


def test_i04_api_com_erro(projeto, ibge):
    ibge.status = 503
    r = validar(projeto, "--ibge-url", ibge.url)
    deve_falhar(r, "IBGE", campo="503")
    assert "válido" not in r.stdout


def test_i04_api_fora_do_ar(projeto):
    deve_falhar(validar(projeto, "--ibge-url", "http://127.0.0.1:9"), "IBGE")


@pytest.mark.parametrize("corpo", [b"<html>manutencao</html>", b'"texto"', b'[{"id": 1}]'])
def test_i05_resposta_inesperada(projeto, ibge, corpo):
    ibge.corpo = corpo
    deve_falhar(validar(projeto, "--ibge-url", ibge.url), "IBGE")


def test_i06_um_municipio_so(projeto, ibge):
    projeto.gravar("municipios.yaml", "municipios:\n" + MUNICIPIO)
    r = validar(projeto, "--ibge-url", ibge.url)
    assert r.returncode == 0, r.stderr
    assert "1 município," in r.stdout
