# Local history API

[AppSec Workbench](../README.md) · [Sentinel](../sast/) · [Workbench](../dast/) · [Tests](tests/)

Import finished runs from either CLI into one local SQLite database. The API reads JSON and never starts jobs, follows paths from a report or runs shell commands.

## Start from the repository root

Use Python 3.11+ on Linux or macOS. The server and examples below use port 8000.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
.venv/bin/python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

Open [Swagger UI](http://127.0.0.1:8000/docs) for interactive requests or [OpenAPI JSON](http://127.0.0.1:8000/openapi.json) for the API schema. Swagger UI loads assets from the internet. The JSON endpoints work offline.

## Try both formats

In a second terminal at the repository root, import the synthetic examples. Both examples are safe to import again.

```sh
api=http://127.0.0.1:8000/api/v1
curl -fsS -H 'Content-Type: application/json' --data-binary @sast/examples/saved/summary.json "$api/runs?project=demo"
curl -fsS -H 'Content-Type: application/json' --data-binary @backend/examples/dast.json "$api/runs?project=demo"
curl -fsS "$api/runs?project=demo" | python3 -m json.tool
```

Expect two records in a fresh database. The synthetic SAST run failed its quality gate. The DAST run completed. The time shown in **imported_at** is UTC import time, independent of the original execution time.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | /health | Check local storage and API version |
| GET | /api/v1/projects | List projects with counts and latest import |
| POST | /api/v1/runs?project=demo | Send one complete summary.json as the request body |
| GET | /api/v1/runs | Filter by project, kind or outcome. Paginate with limit (1–100) and offset |
| GET | /api/v1/runs/1 | Read a single imported record |

Project names start with a lowercase ASCII letter or digit and may contain dots, underscores or hyphens. Maximum length is 63 characters. Kinds are **sast** and **dast**. Outcomes are **completed**, **gate_failed**, **error** and **cancelled**.

New records return HTTP 201. Reimporting equivalent JSON into the same project returns HTTP 200 and the original ID. Object key order and whitespace are ignored. Two separate runs with identical JSON share one entry. Use HTTP 413 to identify oversized reports, 415 for incorrect content type and 422 for invalid, incomplete or unsupported reports.

## Storage and trust boundary

The default database is `~/.appsec-workbench/history.db`. Set `APPSEC_DB` to a separate file before starting the server to isolate a workspace. To back up, stop the server cleanly and copy the database. To restore, point APPSEC_DB at a trusted copy and restart.

Only selected metrics, status fields, project name, import time and a digest of the input are retained. The API does not store raw report JSON, logs, commands, findings text or paths. It currently accepts individual summaries from the bundled CLIs, up to 1 MiB. SARIF files and comparison directories are not valid input.

**Single-user service.** No authentication. Keep the loopback binding and use a trusted machine. Other processes on the same host may access the data. Avoid sensitive project names. Do not expose the port through a proxy or public network.

## Tests

```sh
.venv/bin/python -m pip install -r backend/requirements-test.txt
.venv/bin/python -m unittest discover -s backend/tests -v
```

For legacy Sentinel reports without `duration_seconds`, the importer calculates elapsed wall time from ISO 8601 `started_at` and `finished_at` values with explicit UTC offsets. It rejects missing offsets and reversed timestamps. Clock changes can affect this fallback. The explicit CLI duration always takes precedence.
