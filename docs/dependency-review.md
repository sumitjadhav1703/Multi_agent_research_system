# Python dependency review

The backend and optional evaluator use separate Python 3.13 environments. The backend lock now pins LiteLLM 1.115.1, filelock 4.3.0 and cachetools 7.3.6. The optional judge uses the same LiteLLM release. The earlier pass upgraded Soup Sieve to 4.0. V1 is unchanged.

## Audit results

After the Soup Sieve change, the backend scan reported 49 rows, including repeated advisory IDs. After the coordinated update it reported nine rows for five distinct package and advisory pairs. These results describe the local scan at review time. They do not establish which application paths are affected. The audit still exits with status 1.

## Release decision at `d68c4f3`

**Hold public deployment** until the critical serialization risk is fixed, the affected paths are demonstrably isolated, or the owner explicitly accepts the residual risk. Re-run the audit when changing pins. Ratings describe library severity. Reachability depends on which integrations execute.

| Advisory | Severity | Exposure and mitigation |
| --- | --- | --- |
| [PYSEC-2026-4240](https://osv.dev/vulnerability/PYSEC-2026-4240) | High 7.6 | LangGraph SDK 0.3.15 can ignore the action filter on custom resource authorization decorators. ResearchMind uses FastAPI guest credentials and database ownership checks. No such decorators were found. Keep the SDK's custom auth out of this path. Upgrade to at least 0.4.4 with a compatible LangGraph and retest checkpoint resumption. The current LangGraph 1.1.10 requires SDK below 0.4.0. |
| [PYSEC-2026-4403](https://github.com/advisories/GHSA-8w9h-qcf8-jg86) | High 8.2 | orjson decoding can misassign fields, with potential authorization consequences. No application use of this decoder was found. Retain standard JSON handling and explicit ownership checks. Review remote SDK and tracing clients before enabling them. |
| [PYSEC-2026-4404](https://github.com/advisories/GHSA-gxwc-9pfr-x84p) | High 8.4 | Compact serialization can corrupt memory, expose data or terminate a worker. Do not pass externally influenced mixed lists to the affected serializer. Review transitive serialization and isolate or replace the affected path. |
| [PYSEC-2026-4405](https://github.com/advisories/GHSA-xx49-6mph-j9xm) | Moderate 6.8 | Decoding a released memory view risks data disclosure or a crash. No such use was identified. Use owned bytes and the standard decoder at trust boundaries. |
| [PYSEC-2026-4406](https://github.com/advisories/GHSA-x24x-6cph-g679) | Critical 9.8 | Compact serialization of nested arrays can corrupt memory. Avoid orjson for user, page, tool and model content. Treat unverified production serialization paths as a release blocker. Input length limits alone cannot establish safety. |

The lock includes orjson 3.13.0 through the PostgreSQL checkpoint package, SDK and LangSmith. No fixed release was identified by the scanner for these four advisories. No direct application calls were found. The installed LangSmith client references the serializer and the remote SDK uses the decoder. The application runs local graphs and stores checkpoints in PostgreSQL. A dependency declaration does not prove execution. Restrict tracing and remote integration paths and prefer a fixed dependency set before public rollout. An unverified path still requires an explicit security decision. This review involved no exploitation or production traffic.

A local profiler with a positive control observed zero `orjson.loads` or `orjson.dumps` calls during mocked PostgreSQL checkpoint resume and loopback SSE through revision. These two paths leave live provider integrations and production tracing unverified.

## Recheck the lock

Run the following checks from the repository root with the backend environment activated. Use a separate environment for the audit tool if necessary.

```sh
python -m pip check
pip-audit --disable-pip --no-deps -r backend/requirements.txt
```

The scan covers the fully pinned backend package list. The optional evaluator had a dependency consistency check and dry-run tests. Its complete dependency tree was not separately audited. Both JavaScript package audits reported zero findings. The previous V1 scan reported ten rows. No deployment or hosted vulnerability testing was performed.
