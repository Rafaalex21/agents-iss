"""Sorteia trechos de 20 documentos para a conferência dos rótulos (critério de saída da fase F2).

Uso: python scripts/amostra_rotulos.py [--banco CAMINHO] [--saida ARQUIVO] [--semente N]
O sorteio usa semente: o mesmo banco e a mesma semente devolvem a mesma amostra. Depois de corrigir
o Normalizador, use outra semente, para não medir só o que já foi corrigido.
"""

import argparse
import random
import re
import sqlite3
from pathlib import Path

DOCUMENTOS, POR_DOCUMENTO, SEMENTE = 20, 10, 20261130


def main() -> None:
    argumentos = argparse.ArgumentParser(description=__doc__)
    argumentos.add_argument("--banco", type=Path, default=Path("dados/agents_iss.db"))
    argumentos.add_argument("--saida", type=Path, default=Path("dados/relatorios/amostra-rotulos.md"))
    argumentos.add_argument("--semente", type=int, default=SEMENTE)
    args = argumentos.parse_args()
    sorteio = random.Random(args.semente)
    con = sqlite3.connect(f"{args.banco.resolve().as_uri()}?mode=ro", uri=True)
    documentos = con.execute(
        "SELECT DISTINCT d.id, m.nome || '/' || m.uf, f.tipo, d.url FROM trecho t "
        "JOIN documento d ON d.id = t.documento_id JOIN fonte f ON f.id = d.fonte_id "
        "JOIN municipio m USING (codigo_ibge) WHERE f.ativa = 1 ORDER BY d.id"
    ).fetchall()
    partes = [
        "# Amostra para conferência dos rótulos\n\n"
        f"{DOCUMENTOS} documentos e até {POR_DOCUMENTO} trechos de cada um, semente {args.semente}.\n"
    ]
    total = 0
    for ident, nome, tipo, url in sorted(sorteio.sample(documentos, min(DOCUMENTOS, len(documentos)))):
        trechos = con.execute(
            "SELECT ordem, rotulo, texto FROM trecho WHERE documento_id = ? ORDER BY ordem", (ident,)
        ).fetchall()
        partes.append(f"\n## Documento {ident}: {nome}, {tipo}\n\n{url}\n")
        for posicao in sorted(sorteio.sample(range(len(trechos)), min(POR_DOCUMENTO, len(trechos)))):
            ordem, rotulo, texto = trechos[posicao]
            total += 1
            contexto = ""
            if rotulo.startswith("art. ") and not re.match(r"(?:Art|ART)", texto):
                # o último trecho anterior que abre um artigo, e o fim do trecho vizinho
                abertura = next((t for t in reversed(trechos[:posicao]) if re.match(r"(?:Art|ART)", t[2])), None)
                if abertura:
                    contexto += f"abertura anterior [{abertura[1]}]: {abertura[2][:90]!r}\n"
            if posicao:
                contexto += f"fim do trecho anterior [{trechos[posicao - 1][1]}]: {trechos[posicao - 1][2][-90:]!r}\n"
            mostra = texto if len(texto) <= 420 else f"{texto[:300]} […] {texto[-110:]}"
            partes.append(f"\n### {total}. ordem {ordem}, rótulo `{rotulo}`\n\n{contexto}texto: {mostra!r}\n")
    con.close()
    args.saida.parent.mkdir(parents=True, exist_ok=True)
    args.saida.write_text("".join(partes), encoding="utf-8", newline="\n")
    print(f"{total} trechos em {args.saida.as_posix()}")


if __name__ == "__main__":
    main()
