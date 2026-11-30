# Agents ISS

Agentic research of Brazilian municipal service tax (ISS) rates. A local model extracts each rate from municipal law, with literal evidence, and the result is reconciled with the national e-invoice (NFS-e) database and validated by a person.

The architecture and roadmap live in [SPEC.md](SPEC.md) (in Portuguese). `painel.html` is a dashboard that reads that file.

**Status:** phases F0 (foundation) and F1 (national database) are done. In F2 (law collection), 17 of the 30 municipalities are collected and split into labelled passages; the other 13 have a recorded reason (see section 10 of the spec). The full installation guide is a deliverable of phase F7.

The output supports human review only. The legal source remains each municipality's law.

## Quick start (Windows, PowerShell)

Requires Python 3.12 or newer.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -c requirements.lock -e ".[dev]"
```

Before committing, enable the secret scan hook (requires [gitleaks](https://github.com/gitleaks/gitleaks)):

```powershell
git config core.hooksPath .githooks
```

Validate the registry (`config/`), checking municipality codes against the IBGE API:

```powershell
.venv\Scripts\agents-iss registro validar
```

Create the SQLite database and load the registry into it:

```powershell
.venv\Scripts\agents-iss banco criar
```

Download the public NFS-e rate extract and the official national service code list (about 19 MB), recording date and SHA-256 under `dados/`:

```powershell
.venv\Scripts\agents-iss nfse baixar
```

Check the extract layout and load the rates of the registry's municipalities and services into the database. It reads the file line by line, so memory use stays low:

```powershell
.venv\Scripts\agents-iss nfse carregar
```

`agents-iss nfse perfilar` writes only the profile report (columns, types, rows per state) to `dados/relatorios/`. The file addresses are in `config/nfse.yaml`; update them when the portal publishes a new version.

`agents-iss nfse api` is an optional adapter for the municipal parameters API. It does nothing unless an ICP-Brasil certificate in PEM format is set through `AGENTS_ISS_NFSE_CERTIFICADO` (plus `AGENTS_ISS_NFSE_CHAVE` and `AGENTS_ISS_NFSE_SENHA` when needed). It has never been run against the real API and only stores the raw responses.

Download each municipality's law as dated snapshots (SHA-256) under `dados/fotografias/`. The collector respects `robots.txt` and waits between requests to the same host (`config/coleta.yaml`); a full run takes several minutes:

```powershell
.venv\Scripts\agents-iss coletar
```

Split the snapshots into passages labelled by article, service list item or table row. Documents without a text layer are reported as pending OCR in `dados/relatorios/cobertura.md`:

```powershell
.venv\Scripts\agents-iss normalizar
```

Rewrite municipality status and indicators in `SPEC.md` from the database:

```powershell
.venv\Scripts\agents-iss status
```

## Tests

The tests are end-to-end: they run the command line and open the dashboard in Microsoft Edge. External services are replaced by local fakes. The API adapter tests need `openssl` on the path and are skipped without it.

```powershell
.venv\Scripts\python -m pytest
```

Artifacts (JUnit report, screenshots and Playwright trace) are written to `test-results/`.

## License

[MIT](LICENSE). Third-party data (municipal law snapshots, the NFS-e extract) is never stored in this repository.
