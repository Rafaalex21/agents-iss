# Agents ISS

[![tests](https://github.com/Rafaalex21/agents-iss/actions/workflows/testes.yml/badge.svg)](https://github.com/Rafaalex21/agents-iss/actions/workflows/testes.yml)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)
![runs locally](https://img.shields.io/badge/runs-100%25%20local-brightgreen.svg)

Agentic research of Brazilian municipal service tax (ISS) rates. A local model extracts each rate from municipal law, with literal evidence, and the result is reconciled with the national e-invoice (NFS-e) database and validated by a person.

Everything runs on one Windows machine, with no paid service: collection, OCR, models and review.

The architecture and roadmap live in [SPEC.md](SPEC.md) (in Portuguese). `painel.html` is a dashboard that reads that file.

**Status:** phases F0 (foundation) and F1 (national database) are done. In F2 (law collection), 21 of the 30 municipalities are collected and split into labelled passages, scanned pages included (local OCR); the other 9 have a recorded reason (see section 10 of the spec). F3 (extraction) has its search index and agent built and tested against a fake model server; the first real run over the 600 pairs is next. The full installation guide is a deliverable of phase F7.

The output supports human review only. The legal source remains each municipality's law.

## How it works

Two tracks meet at reconciliation: one reads the law, the other reads the national register. The reference answers that measure the agent are silver: the national register, checked against the law wherever the two disagree. A local review screen lets a person confirm or correct any pair, and that decision wins.

```mermaid
flowchart LR
  R[Registry<br/>YAML] --> C[Collector<br/>dated snapshots]
  C --> N[Normalizer<br/>passages + local OCR]
  N --> I[Search index]
  I --> A[Extraction agent<br/>local LLM, literal evidence]
  X[NFS-e extract<br/>national register] --> L[Loader]
  A --> K[Reconciler]
  L --> K
  K --> G[Silver reference set<br/>register, checked where it diverges]
  K -.-> V[Review screen<br/>optional, a person decides]
  V -.-> G
  G --> E[Evaluation]
```

| Phase | What it delivers | State |
|---|---|---|
| F0 · Foundation | Registry, SQLite database, status command, dashboard | Done |
| F1 · National database | NFS-e extract downloaded, profiled and loaded | Done |
| F2 · Collection | Law snapshots split into labelled passages, with local OCR | Done |
| F3 · Extraction | Search index and agent with grammar-constrained output | Done |
| F4 · Reconciliation and reference set | Reconciler, optional review screen and silver reference set | Done |
| F5 · Evaluation | Experiment matrix over five harness levels, with confidence intervals | Done |
| F6 · Training | Reranker and main model fine-tuned at no cost and compared with the originals; neither is in use | Done |
| F7 · Publication | Export, documentation and release | Planned |
| F8 · Agent team | Five agents and an orchestrator on the same local model | Done |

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

### Extraction (local models)

Models run on this machine through [llama-swap](https://github.com/mostlygeek/llama-swap) and [llama.cpp](https://github.com/ggml-org/llama.cpp); no text leaves it. `config/modelos.yaml` lists the server address, the embedding and reranker models (Qwen3-Embedding-0.6B and Qwen3-Reranker-0.6B) and the extraction models (Ternary Bonsai 2.5 27B, the main one; Qwen3 4B and 14B, used in the experiment matrix; and Qwen 4 35B-A3B), each with its source commit and SHA-256. The model names in that file must match profiles in your llama-swap configuration.

Compute the vectors of the passages that do not have one yet. It resumes where it stopped; `--refazer` starts over, which is needed after changing the embedding model:

```powershell
.venv\Scripts\agents-iss indexar
```

See the candidate passages for one municipality and service (IBGE code and LC 116 subitem). The search combines the subitem number and the description words in SQLite FTS5 (BM25) with the vector search, and the reranker orders the result:

```powershell
.venv\Scripts\agents-iss buscar 1200401 1.05
```

Run the agent over the pairs and record one finding per pair, linked to a run in the `execucao` table (model, quantization, techniques and spec version). The answer is constrained by the JSON schema in section 6 of the spec, and the cited evidence must appear in the cited passage and contain the rate; otherwise the finding is marked `sem evidência`. Each pair is saved when it finishes, so an interrupted run continues with `--continuar <run id>`:

```powershell
.venv\Scripts\agents-iss extrair --modelo bonsai-27b
```

`--municipio` and `--subitem` (both repeatable) limit the run to some pairs.

### Agent team

Five agents with separate prompts and separate context share the same local model: one reads the rates, one reads annex tables that use the city's own codes, one removes rates that only apply under a condition, one searches government websites for a missing law, and one checks which law a document is and whether it is still in force. An orchestrator runs them in rounds and, when a law turns out to be replaced, sends the name of the new one back to the search. Code runs every tool and has the last word: only `.gov.br` and `.leg.br` pages are opened, `robots.txt` is respected, and nothing enters without a literal quote from the law.

```powershell
.venv\Scripts\agents-iss equipe orquestrar --modelo bonsai-27b --partir-de 6
```

The rate agent runs at harness level 4 inside the team. `--partir-de` takes the run whose rates should be kept: pairs that already have evidence are never changed, and if that run used a lower level, the pairs without evidence are read again. Each agent also has its own command: `equipe tabela`, `equipe excecoes`, `equipe investigar` and `equipe metadados`. Laws found this way stay in the working database until someone writes them in `config/municipios.yaml`.

### Reconciliation

Compare, for each pair, the rate the agent found in the law with the national register, and build the review queue. Each pair gets one of five situations (`DIVERGE`, `FORA_DA_FAIXA`, `AUSENTE_NA_BASE`, `SEM_EVIDENCIA`, `CONFERE`), with a 0.01 percentage point tolerance; rates outside 2% to 5% are flagged, never dropped, and a fixed 10% sample of the matching pairs also goes to the queue. It uses the most recent run that covers every pair, or the one given with `--execucao`, and rebuilds the `conciliacao` table each time without touching past decisions:

```powershell
.venv\Scripts\agents-iss conciliar
```

### Review screen

Open the review screen in your browser. It runs only on this machine (127.0.0.1), with no login and nothing loaded from the internet:

```powershell
.venv\Scripts\agents-iss tela --abrir
```

The queue on the left follows the reconciliation priority and filters by municipality, service and situation. The middle shows the law: the rate, the legal basis and the evidence highlighted inside its passage, with links to the dated snapshot and to the official source. The right shows the national register for every national code of the service. Decide with the buttons or the keyboard: `C` confirms the law, `R` corrects (rate and legal basis), `X` rejects the finding, `A` postpones, arrows move through the queue. Every decision adds a row to `validacao` with date and time; nothing is overwritten.

### Silver reference set

Build the reference set that measures the agent. For each pair of a municipality whose law was collected, it takes the national register rate when every national code of the service has the same one; `config/gabarito.yaml` holds the checks against the law for the pairs in `DIVERGE`, each with its reason, and overrides the register (an empty rate drops the pair); a decision on the review screen overrides both. Pairs in `DIVERGE` with no check are left out and listed:

```powershell
.venv\Scripts\agents-iss gabarito
```

### Evaluation

Measure every complete run against the reference set: exact accuracy, coverage, precision, valid evidence and retrieval, each with a 95% bootstrap interval (1,000 resamples, fixed seed). By default it takes the newest complete run of each configuration; `--execucao` picks runs, `--json` prints machine-readable output, and `--comparar A B` gives the paired difference B − A:

```powershell
.venv\Scripts\agents-iss avaliar
```

To see where each reference pair is lost (law not collected, law without the rate, rate not among the passages sent to the model, no answer, wrong rate, right rate rejected by the evidence check, delivered) and the recall per municipality, add `--funil`:

```powershell
.venv\Scripts\agents-iss avaliar --funil
```

Runs are made at one of five harness levels with `extrair --nivel N`: 0 free text, 1 grammar, 2 grammar and literal evidence check (the default), 3 adds self-consistency over 3 samples, 4 adds a refinement pass that shows the model why its answer was rejected.

The full experiment matrix (both models at the five levels, listed under `matriz` in `config/modelos.yaml`) runs with one command. Cells that already have a complete run are skipped and an unfinished one is continued, so the same command also resumes:

```powershell
.venv\Scripts\agents-iss matriz
```

To get the machine back during a long `extrair` or `matriz`, ask it to pause from another terminal. It finishes the pair in progress, saves it, unloads the models from llama-swap and exits, printing how to resume. Killing the process or shutting the PC down is also safe: only the pair in progress is lost and redone on resume. Only one `extrair` or `matriz` runs per database at a time; a second one stops at once and says which command holds the lock.

```powershell
.venv\Scripts\agents-iss pausar
```

The evidence check tolerates imperfect copies (the request header or legal reference pasted in front, accents, case, punctuation, line-break hyphens, or a copy at least 90% equal to the passage) but never a different number, and it always stores the passage as written in the law. To apply the current check to runs already made, without calling the model, run the command below. It creates a new run for each level 0 to 2 run and leaves the original untouched; levels 3 and 4 keep only the chosen sample, so they must be run again with `matriz`.

```powershell
.venv\Scripts\agents-iss reconferir
```

The results of the first full matrix (December 2026), with every metric, the paired comparisons and their limits, are in [RESULTADOS.md](RESULTADOS.md) (Portuguese).

Rewrite municipality status and indicators in `SPEC.md` from the database:

```powershell
.venv\Scripts\agents-iss status
```

## Tests

The tests are end-to-end: they run the command line and open the dashboard and the review screen in Microsoft Edge. External services, the model server included, are replaced by local fakes. The API adapter tests need `openssl` on the path and are skipped without it. The OCR tests that read pages need Tesseract and `dados/ocr/tessdata/por.traineddata`, and are skipped without them.

```powershell
.venv\Scripts\python -m pytest
```

Artifacts (JUnit report, screenshots and Playwright trace) are written to `test-results/`. GitHub Actions runs the same suite on Windows for every push to `main` and every pull request, with Tesseract installed, and keeps those artifacts for 14 days.

## Security

See [SECURITY.md](SECURITY.md) to report a vulnerability privately.

## License

[MIT](LICENSE). Third-party data (municipal law snapshots, the NFS-e extract) is never stored in this repository.
