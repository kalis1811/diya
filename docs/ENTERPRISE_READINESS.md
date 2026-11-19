# Enterprise readiness

Diya is a local, single-owner application. The changes below improve its release
and request safety, but do not make the current deployment a multi-user or
multi-replica service. Keep it on a trusted machine until the production gates
in this document are addressed.

## In place

- Pull requests and pushes to `main` run the Python suite, JavaScript suite,
  Flutter static analysis, and a locked Python dependency advisory audit.
- GitHub Actions use pinned action revisions and read-only repository
  permissions.
- Browser mutation requests with a mismatched `Origin` are rejected. Failed
  Basic Auth attempts are throttled per source address in the API process.
- DOCX extraction limits archive entries and expanded data before parsing.
- Software activity log reads and retained size are bounded.
- If Ollama rejects a requested thinking mode, Diya retries in ordinary mode
  and records that the model does not support thinking.

## Production blockers

1. **Authentication and transport:** direct HTTP binds are restricted to
   loopback, and the launcher no longer opens port 8400 on a LAN. Remote use
   must go through HTTPS. The API still has one shared Basic Auth owner
   account; a multi-user deployment needs a proper identity provider and
   per-user authorization.
2. **Encryption at rest:** Diya's data and the verified backup are on `C:`.
   Windows Device Encryption has not been confirmed or enabled. Enable it on a
   supported Windows Home device and secure its recovery key before treating
   these files as encrypted; see [the Windows encryption steps](diya-backups.md).
3. **Shared state:** task state, agent rate limits, and web-learning counters
   include process-local or local-file state. Multiple workers can diverge or
   overwrite each other. Move coordination and durable state to shared services
   with atomic updates before running multiple replicas.
4. **Database hardening:** the development Compose file starts MongoDB for a
   local installation. A production database needs dedicated credentials, TLS,
   network isolation, least-privilege roles, and a tested upgrade policy.
5. **Recovery:** a hash-verified backup and guarded restore tool now covers
   MongoDB plus Diya's local storage roots. A real restore drill has not been
   performed. Define retention and recovery objectives, use encrypted storage,
   and test restoration on a separate machine before storing important data;
   see [the backup guide](diya-backups.md).
6. **Work scheduling and retrieval scale:** knowledge indexing and some web
   research work run in request paths; the lexical retriever currently builds
   its corpus from indexed text. Move long-running work to a durable job queue
   and benchmark a persistent lexical index before serving a large corpus.
7. **Operations:** add centralized structured logs, metrics, alerting, and
   dependency/container scanning. Monitor backup completion, API latency,
   index freshness, storage capacity, and model availability.

## Validation scope

CI checks Flutter analysis and Flutter unit/widget tests. Python's live model
tests run only when the configured model services are available. CI should keep
offline checks deterministic and exercise service-dependent behavior with
explicit mocks or dedicated test services.
