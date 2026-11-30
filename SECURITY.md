# Security policy

## Reporting a vulnerability

Please do not open a public issue. Use GitHub's private reporting instead: **Security → Report a vulnerability** on this repository. You should get an answer within a week.

## Scope

Agents ISS runs locally on one machine. Things worth reporting:

- code that sends a document, or any data, to a third-party service (all OCR and model inference must stay local);
- parsing of downloaded documents (HTML, PDF, Word) that can lead to code execution or path traversal;
- the collector ignoring `robots.txt`, the per-host interval, or TLS verification;
- secrets or personal data committed to the history.

Municipal law snapshots, the NFS-e extract and the database are never stored in this repository (`dados/` is ignored).

## Supported versions

Only the latest commit on `main`.
