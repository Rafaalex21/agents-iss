# Agents ISS

Agentic research of Brazilian municipal service tax (ISS) rates. A local model extracts each rate from municipal law, with literal evidence, and the result is reconciled with the national e-invoice (NFS-e) database and validated by a person.

The architecture and roadmap live in [SPEC.md](SPEC.md) (in Portuguese). `painel.html` is a dashboard that reads that file.

**Status:** phase F0 (foundation) is done; data collection (F1, F2) is next. The full installation guide is a deliverable of phase F7.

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

Rewrite municipality status and indicators in `SPEC.md` from the database:

```powershell
.venv\Scripts\agents-iss status
```

## Tests

The tests are end-to-end: they run the command line and open the dashboard in Microsoft Edge. External services are replaced by local fakes.

```powershell
.venv\Scripts\python -m pytest
```

Artifacts (JUnit report, screenshots and Playwright trace) are written to `test-results/`.

## License

[MIT](LICENSE). Third-party data (municipal law snapshots, the NFS-e extract) is never stored in this repository.
