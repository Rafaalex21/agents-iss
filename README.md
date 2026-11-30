# Agents ISS

[![tests](https://github.com/Rafaalex21/agents-iss/actions/workflows/testes.yml/badge.svg)](https://github.com/Rafaalex21/agents-iss/actions/workflows/testes.yml)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)
![runs locally](https://img.shields.io/badge/runs-100%25%20local-brightgreen.svg)

Agentic research of Brazilian municipal service tax (ISS) rates. A local model extracts each rate from municipal law, with literal evidence, and the result is reconciled with the national e-invoice (NFS-e) database and validated by a person.

Everything runs on one Windows machine, with no paid service: collection, OCR, models and review.

The architecture and roadmap live in [SPEC.md](SPEC.md) (in Portuguese). `painel.html` is a dashboard that reads that file.

**Status:** phases F0 (foundation) and F1 (national database) are done. In F2 (law collection), 21 of the 30 municipalities are collected and split into labelled passages, scanned pages included (local OCR); the other 9 have a recorded reason (see section 10 of the spec). The full installation guide is a deliverable of phase F7.

The output supports human review only. The legal source remains each municipality's law.

## How it works

Two tracks meet at reconciliation: one reads the law, the other reads the national register. Nothing counts as validated until a person decides it on the review screen.

```mermaid
flowchart LR
  R[Registry<br/>YAML] --> C[Collector<br/>dated snapshots]
  C --> N[Normalizer<br/>passages + local OCR]
  N --> I[Search index]
  I --> A[Extraction agent<br/>local LLM, literal evidence]
  X[NFS-e extract<br/>national register] --> L[Loader]
  A --> K[Reconciler]
  L --> K
  K --> V[Review screen<br/>a person decides]
  V --> E[Export and evaluation]
```

| Phase | What it delivers | State |
|---|---|---|
| F0 · Foundation | Registry, SQLite database, status command, dashboard | Done |
| F1 · National database | NFS-e extract downloaded, profiled and loaded | Done |
| F2 · Collection | Law snapshots split into labelled passages, with local OCR | In progress |
| F3 · Extraction | Search index and agent with grammar-constrained output | Next |
| F4–F7 | Reconciliation, review screen, evaluation, training, publication | Planned |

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

Split the snapshots into passages labelled by article, service list item or table row. Pending documents and their reasons go to `dados/relatorios/cobertura.md`:

```powershell
.venv\Scripts\agents-iss normalizar
```

PDF pages without a text layer go through local OCR, on the CPU; no page leaves the machine. RapidOCR reads the page and Tesseract reads it again as a check. A page where RapidOCR missed text that Tesseract found, or where its confidence is low, becomes a pending item to review by hand instead of passages. Each OCR passage records its pages, and `ocr_pagina` keeps the confidence and coverage of each page. Thresholds are in `config/ocr.yaml`. A document already read by OCR is not read again unless you pass `--refazer`.

OCR needs Tesseract and the Portuguese model, installed once (without them, scanned documents stay pending with the reason):

```powershell
winget install --id UB-Mannheim.TesseractOCR
New-Item -ItemType Directory -Force dados\ocr\tessdata
Invoke-WebRequest https://github.com/tesseract-ocr/tessdata_best/raw/9ddc24e750eec0994223a9edc3fcb434a2244f3b/por.traineddata -OutFile dados\ocr\tessdata\por.traineddata
```

Rewrite municipality status and indicators in `SPEC.md` from the database:

```powershell
.venv\Scripts\agents-iss status
```

## Tests

The tests are end-to-end: they run the command line and open the dashboard in Microsoft Edge. External services are replaced by local fakes. The API adapter tests need `openssl` on the path and are skipped without it. The OCR tests that read pages need Tesseract and `dados/ocr/tessdata/por.traineddata`, and are skipped without them.

```powershell
.venv\Scripts\python -m pytest
```

Artifacts (JUnit report, screenshots and Playwright trace) are written to `test-results/`. GitHub Actions runs the same suite on Windows for every push to `main` and every pull request, with Tesseract installed, and keeps those artifacts for 14 days.

## Security

See [SECURITY.md](SECURITY.md) to report a vulnerability privately.

## License

[MIT](LICENSE). Third-party data (municipal law snapshots, the NFS-e extract) is never stored in this repository.
