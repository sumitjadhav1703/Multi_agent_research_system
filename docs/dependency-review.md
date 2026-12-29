# Python dependency review

The backend and optional evaluator use separate Python 3.13 environments. The backend lock now pins LiteLLM 1.115.1, filelock 4.3.0 and cachetools 7.3.6. The optional judge uses the same LiteLLM release. The earlier pass upgraded Soup Sieve to 4.0. V1 is unchanged.

## Audit results

After the Soup Sieve change, the backend scan reported 49 rows, including repeated advisory IDs. After the coordinated update it reported nine rows for five distinct package and advisory pairs. These results describe the local scan at review time. They do not establish which application paths are affected. The audit still exits with status 1.

| Installed dependency | Remaining IDs | Decision |
| --- | --- | --- |
| langgraph-sdk 0.3.15 | PYSEC-2026-4240 | The scanner names 0.4.4 as a fix. The installed LangGraph 1.1.10 requires a version below 0.4.0. Keep the resolver constraint and test a coordinated LangGraph upgrade separately, including old checkpoint resumption, interrupts and custom event delivery. |
| orjson 3.13.0 | PYSEC-2026-4403, 4404, 4405 and 4406 | The scanner supplied no fixed version. Retain the pin, limit external input, and review a patched release when available. An older version with overlapping advisories would leave outstanding risk. |

Run the following checks from the repository root with the backend environment activated. Use a separate environment for the audit tool if necessary.

```sh
python -m pip check
pip-audit --disable-pip --no-deps -r backend/requirements.txt
```

The scan covers the fully pinned backend package list. The optional evaluator had a dependency consistency check and dry-run tests. Its complete dependency tree was not separately audited. Both JavaScript package audits reported zero findings. The previous V1 scan reported ten rows. No deployment or hosted vulnerability testing was performed.
