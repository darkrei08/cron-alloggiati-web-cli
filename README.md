# Alloggiati Archive CLI

Safe Python/Typer operator CLI for the pinned backend contract (`0.1.0`). It
uses the local API only; it does not connect to the portal or accept portal
credentials.

## Install and run

```sh
python -m pip install -e .
alloggiati --help
```

Set `ALLOGGIATI_API_URL` or pass `--base-url` to select the local backend.

```sh
alloggiati profile list
alloggiati date validate --from 2025-01-02 --to 2025-01-03
alloggiati job start --structure-id STRUCTURE_UUID --from 2025-01-02 --to 2025-01-03
alloggiati job status --job-id JOB_UUID
alloggiati archive search --structure-id STRUCTURE_UUID --from 2025-01-02 --to 2025-01-03
```

Date ranges are limited to the official 30-day receipt window and exclude
today. Job keys are generated locally for idempotent dispatch. Output projects
only contract metadata; response bodies and receipt contents are never printed.

`login`, `vault setup`, `export request`, and `backup verify` are explicit
non-zero local-safe placeholders because the pinned backend contract has no
endpoints for them. Configure secrets through an OS keychain or encrypted
local vault reference; never put credentials in command-line arguments.
