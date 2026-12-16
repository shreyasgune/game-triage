
# HELP! My game needs help.

> Sample game, running in docker, and me trying to break the game services, and learn how to fix 'em.

###  What This Is
A local environment for incident response drills: OpenMU (an open-source MMORPG server) pushes logs, metrics, and traces directly to an otel-lgtm container (which bundles Loki + Prometheus + Tempo + Grafana) via OpenTelemetry. You do not need to configure Promtail or Prometheus scrape targets; the game service produces observable data as soon as it starts.

The goal is not to "run a game," but to practice triage: when the game service has problems, can you determine "what happened and who needs to act" from logs, metrics, and alerts.


### Prerequisites
Docker + Compose plugin

Approximately 2–3 GB of available memory (OpenMU + otel-lgtm + PostgreSQL)


### Startup

```
docker compose up -d
```

The first start takes roughly a minute: PostgreSQL is initialized, OpenMU creates the
database schema and the Season 6 data, then starts the connect, game and chat servers.
Wait for `Finished starting` in the log before you start a drill:

```
docker compose logs -f incident-lab-openmu
```

### Service	Address

- OpenMU Admin Panel	`http://localhost:8080`	| Login: admin / openmu (bootstrap user, see note below)
- Grafana	`http://localhost:3000`	| Log/metric/trace queries — anonymous access with the Admin role
- OTLP gRPC	`localhost:4317`	| Target for OpenMU telemetry push
- OTLP HTTP	`localhost:4318`	| Only used if you set `OTEL_EXPORTER_OTLP_PROTOCOL=http/protobuf`
- PostgreSQL	`localhost:5432`	| User `postgres` / `admin`, database `openmu`
- Toxiproxy API	`localhost:8474`	| Fault injection (scenario 4)
- Toxiproxy proxy	`localhost:8475`	| The proxied admin panel, created in scenario 4 (published on 127.0.0.1 only, the toxiproxy listener is IPv4)
- Game ports	`localhost:44405`, `44406`, `45901`–`45906`, `45980`	| Connect, game and chat servers

Notes:
- `admin` / `openmu` is a *bootstrap* user (`OPENMU_ADMIN_USER` / `OPENMU_ADMIN_PASSWORD`).
  Changes to it are only kept in memory. Without it, the admin panel is reachable without a
  login until the first user is created.
- Grafana in `otel-lgtm` allows anonymous access with the Admin role by default — convenient
  for a local lab, but never expose port 3000.
- Optional overrides (database credentials, database name, bootstrap user) can be put into a
  `.env` file next to the compose file — see `.env.example`.
- The game ports are the defaults of a freshly initialized database. Older OpenMU versions
  used 55901/55902/55980; if you upgrade from such a database, keep the old ones published too
  or apply the *Move server ports out of the dynamic port range* configuration update.

### Reset the lab

```
docker compose down -v
```

Drops all volumes (database, admin panel key ring, Grafana/Loki/Prometheus/Tempo data) and
starts from scratch on the next `docker compose up -d`. Do this if the database volume was
created by an older PostgreSQL version or by an OpenMU version where the game ports differed.

### Arch
```
OpenMU (all-in-one) ──OTLP──▶ otel-lgtm
      │                         ├── Loki (logs)
      │                         ├── Prometheus (metrics)
      ▼                         ├── Tempo (traces)
  PostgreSQL                    └── Grafana (UI)
```

All OpenMU subsystems (connect, login, game, admin panel) run in a single container and push telemetry data to otel-lgtm via OTEL_EXPORTER_OTLP_ENDPOINT=http://otel-lgtm:4317 . otel-lgtm is Grafana's official all-in-one observability backend, designed for development and testing scenarios 

The OTLP endpoint is only enabled when that variable is set; OpenMU then exports the service
under the name `openmu`. The datasources (Loki, Prometheus, Tempo) are already provisioned in
Grafana, so you can start querying right away.

### Query cheat sheet

| Signal | Where | Example |
|---|---|---|
| Logs | Grafana → Explore → Loki | `{service_name="openmu"}` |
| Logs, filtered | Loki | `{service_name="openmu"} \|~ "(?i)(npgsql\|transient failure\|refused)"` |
| Logs, errors only | Loki | `{service_name="openmu"} \| detected_level="error"` |
| Metrics | Explore → Prometheus | `db_client_connection_count`, `db_client_connection_npgsql_create_time_seconds_bucket`, `dotnet_process_memory_working_set_bytes`, `dotnet_exceptions_total` |
| Traces | Explore → Tempo | Search by service `openmu` — spans are produced for ASP.NET Core requests, outgoing HTTP and Npgsql (`postgresql`) |
| Pipeline health | Prometheus | `otelcol_receiver_accepted_log_records_total`, `otelcol_receiver_refused_log_records_total`, `otelcol_exporter_sent_spans_total` |
| Data freshness (metric age) | Prometheus | `time() - max(timestamp(db_client_connection_count{job="openmu"}))` |
| DB operation latency | Prometheus | `sum(db_client_operation_duration_seconds_sum{job="openmu"}) / sum(db_client_operation_duration_seconds_count{job="openmu"})` |
| Telemetry flow rates | Prometheus | `sum(rate(otelcol_receiver_accepted_spans_total[2m]))`, `sum(rate(otelcol_receiver_accepted_metric_points_total[1m]))` |
| Container lifecycle | host | `timeout 5 docker events --since 1h --filter container=incident-lab-openmu --format '{{.Time}} {{.Action}}'` |

### Drill scripts

`test-scripts/` holds one Python script per scenario (standard library only, no dependencies), so
a drill can be replayed with one command instead of typing the steps. Each fault script prints
the measured evidence and restores the lab in a `finally` block:

```bash
python3 test-scripts/s11_go_nogo.py      # scenario 11, read-only checklist, GO / NO-GO, exit code
python3 test-scripts/s03_recovery_verify.py   # scenario 3, read-only recovery verification
python3 test-scripts/s05_crashloop.py    # scenario 5, injects the fault and restores
python3 test-scripts/labq.py state       # helper CLI: state | prom | loki | last | http | events
```

| Script | Scenario | Script | Scenario |
|---|---|---|---|
| `s01_service_down.py` | 1 | `s07_telemetry_off.py` | 7 |
| `s02_database_down.py` | 2 | `s08_cpu_throttle.py` | 8 |
| `s03_recovery_verify.py` | 3 | `s09_db_brownout.py` | 9 |
| `s04_latency_toxiproxy.py` | 4 | `s10_pir_evidence.py` | 10 |
| `s05_crashloop.py` | 5 | `s11_go_nogo.py` | 11 |
| `s06_collector_down.py` | 6 | `oom_memory_limit.py` | extra (OOM) |

Details, arguments and caveats: [`test-scripts/README.md`](test-scripts/README.md).


## Scenarios

| # | Scenario | Shape of the incident |
|---|---|---|
| 1 | Game service completely down | hard down, one container |
| 2 | Database down | hard down of a dependency, game process alive |
| 3 | Service recovery and verification | recovery path, idempotency |
| 4 | Latency injection (Toxiproxy → panel) | slow for users, green dashboards |
| 5 | Bad configuration → crash loop | broken deploy, blind telemetry |
| 6 | Observability stack down | monitoring incident, log export doesn't self-heal |
| 7 | Telemetry switched off | false green, no data at all |
| 8 | Resource starvation (CPU throttle) | slow, no errors |
| 9 | Database brownout (slow DB) | slow dependency inside the call path |
| 10 | Post-incident review from the data | analysis drill, no fault |
| 11 | Launch readiness (go/no-go) | pre-launch checklist + alert table |

### Scenario 1: Game Service Completely Down
Action:

```bash
docker stop incident-lab-openmu
```

Observation points:

- Grafana → Explore → Loki: the log stream `{service_name="openmu"}` stops at the moment of shutdown — note the timestamp of the last entry
- Grafana → Explore → Prometheus: OpenMU's series (`db_client_connection_count`, `dotnet_process_memory_working_set_bytes`, ...) stop receiving new samples
- OpenMU Admin Panel (http://localhost:8080): connection refused (`curl: (7) Failed to connect`) — not a 500, not a timeout
- The game ports (44405, 44406, 45901–45906, 45980) are closed as well
- On the host: `docker ps -a` shows the container as `Exited (143)` (SIGTERM) or `Exited (137)` if it had to be killed; `docker logs incident-lab-openmu` shows whether it logged a shutdown or just stops
- If you have configured alerts in Grafana on the absence of logs/metrics, they trigger roughly 30 seconds later

- Triage practice:
    - How do you know it is "service down" rather than "network problem"? (a refused connection and a container which is not running are different evidence than a hanging request)
    - What is the first troubleshooting action? (docker ps? docker logs? Check database?)
    - Do you need to declare an incident? What is the severity?

### Scenario 2: Database Down (Dependency Failure)
Action:

```bash
docker stop incident-lab-db
```

Observation points:

- Database connection errors appear in OpenMU logs. Query them with
  `{service_name="openmu"} | detected_level="error"` or
  `{service_name="openmu"} |~ "(?i)(npgsql|transient failure|refused)"`.
  Typical lines: `An exception has been raised that is likely due to a transient failure.` →
  `Npgsql.PostgresException ... 57P01: terminating connection due to administrator command`
  (a graceful stop) or `NpgsqlException ... Connection refused` (if the container was killed).
  The first errors show up within about 30 seconds, triggered by background plugins (for
  example the crywolf/castle siege state which is loaded periodically).
- The Admin Panel login page still answers `200` (the bootstrap user lives outside the
  database), but everything that needs data returns 500 or times out
- `docker ps` still shows `incident-lab-openmu` as `Up` — the game service has not exited, but
  it is degraded
- Grafana → Explore → Tempo: `postgresql` (Npgsql) spans appear with errors
- Prometheus: the Npgsql series (`db_client_connection_count{job="openmu"}`) stop getting new
  samples and go stale, while `dotnet_exceptions_total` climbs (`IOException`, ...).
  `otelcol_receiver_accepted_metric_points_total` keeps increasing — the telemetry pipeline is
  healthy, the dependency is not

- Triage practice:
    - Is this P1 or P2? The game is "alive" but players cannot log in/save; how do you assess business impact?
    - Is your first reaction to "restart the database" or "first confirm the scope of impact"?
    - How do you explain to a non-technical partner that "the game service is not down, but the database is down"?

### Scenario 3: Service Recovery and Verification
Action:

```bash
docker start incident-lab-db
docker compose up -d
```

`docker compose up -d` is idempotent — it restarts what is stopped and leaves running
containers alone, so it also works when you only did scenario 2 and OpenMU was never stopped.
(`docker start incident-lab-openmu` would answer "already running" in that case.)

Note: OpenMU reconnects to the database on its own; a restart of `incident-lab-openmu` is
usually not necessary. Give the database a few seconds to pass its healthcheck first.

Observation points:

- Logs resume in Loki: `{service_name="openmu"} | detected_level="error"` goes quiet, new
  `[Information]` entries appear
- Admin Panel is accessible and the pages which need data load again
- Grafana → Prometheus: `db_client_connection_count` is back above 0, the OpenMU series get
  new samples again; Tempo shows successful `postgresql` spans

- Triage practice:
    - After recovery, which three signals do you check to confirm it is "really fixed"? (logs, metrics, traces — plus an end-to-end request against the admin panel)
    - Do you need to write a post-incident review? What goes in it?

### Scenario 4: Latency Injection (Toxiproxy)
The Toxiproxy container ships with the stack and publishes the API on 8474 and the proxy port on
8475, but it has no proxies configured — you create them yourself. If you want to practice
"slow ≠ down" triage:

```bash
# Create proxy: forward 8475 to OpenMU's 8080
curl -X POST http://localhost:8474/proxies \
  -H "Content-Type: application/json" \
  -d '{"name":"openmu-proxy","listen":"0.0.0.0:8475","upstream":"openmu-startup:8080"}'

# Inject 2-second latency (downstream = server→client)
curl -X POST http://localhost:8474/proxies/openmu-proxy/toxics \
  -H "Content-Type: application/json" \
  -d '{"name":"latency","type":"latency","stream":"downstream","toxicity":1.0,"attributes":{"latency":2000}}'

# Same for the request direction — needs a different toxic name
curl -X POST http://localhost:8474/proxies/openmu-proxy/toxics \
  -H "Content-Type: application/json" \
  -d '{"name":"latency_upstream","type":"latency","stream":"upstream","toxicity":1.0,"attributes":{"latency":2000}}'
```

Verify the four seconds of round-trip delay without a browser:

```bash
curl -s -o /dev/null -w 'status=%{http_code} time=%{time_total}\n' http://localhost:8475/
# status=302 time=4.025305   (2s downstream + 2s upstream)
```

- Then access the Admin Panel via http://localhost:8475 to experience the latency
  (http://localhost:8080 stays fast — good for the "is it me or the service?" comparison).
  Toxiproxy's latency toxic is directional, so without the upstream toxic you only delay
  server→client; a single curl shows ~2s instead of ~4s.
- Telemetry is not routed through Toxiproxy: OpenMU pushes OTLP directly to
  `otel-lgtm:4317`. The server-side spans in Tempo (`GET /login`, `Route /login -> ...`) and the
  Prometheus metrics therefore keep their normal durations while the user experiences 4 seconds.
  That is the classic "dashboards are green, users say slow" situation — the HTTP latency is
  injected outside the process. This scenario mostly relies on subjective experience plus
  Loki/Tempo timestamps, not on Grafana alerts.
- Cleanup (removes the proxy and its toxics):

```bash
curl -X DELETE http://localhost:8474/proxies/openmu-proxy
```

- Other toxics worth trying: `timeout` (drops or hangs the connection — a "looks down" case),
  `reset_peer`, `bandwidth` (throttling).

### Scenario 5: Bad Configuration → Crash Loop (broken deploy)
A one-line configuration mistake, the kind that happens on launch day when a release changes an env
var or a connection string. Here `DB_HOST` points at a host that does not exist:

```bash
DB_HOST=nonexistent docker compose up -d openmu-startup
```

Observation points (all measured):
- `docker compose ps` → `Restarting (139)`; the container never stays up. With
  `restart: unless-stopped` the same broken config is retried forever.
- `docker inspect incident-lab-openmu --format '{{.State.Status}} exit={{.State.ExitCode}} restarts={{.RestartCount}}'`
  → `restarting exit=139 restarts=7` and still climbing.
- `docker logs incident-lab-openmu` → the useful part is at the top of the stack trace:
  `Unhandled exception. System.InvalidOperationException ... NpgsqlException: Name does not resolve`
  thrown from `MUnique.OpenMU.Startup.Program.CreateHostAsync`. It dies during **startup**, so the
  game servers and the telemetry exporter never come up.
- `docker inspect incident-lab-openmu --format '{{range .Config.Env}}{{println .}}{{end}}' | rg DB_HOST`
  → `DB_HOST=nonexistent` — the "what changed" evidence, without a change log.
- Observability is completely blind here: no logs in Loki, no spans, no `job="openmu"` metrics at
  all. Compare with scenario 2, where the DB dies *after* startup and the runtime errors are visible.
- Admin panel: `curl` returns `000` (connection refused) because the process is not listening.
- `timeout 5 docker events --since 1h --filter container=incident-lab-openmu --format '{{.Time}} {{.Action}}'`
  → repeated `die`/`start` pairs (timestamps are unix epoch, `date -r <epoch>` helps; the stream
  runs until the timeout/Ctrl-C). This is also
  the place where an OOM kill shows up as an `oom` event — `docker inspect` shows `OOMKilled=false`
  again after the automatic restart, so `RestartCount` + events are the durable evidence.

Recovery (drops the one-off env override and re-creates the container with `DB_HOST=database`):

```bash
docker compose up -d --force-recreate openmu-startup
```

- Triage practice:
  - Crash loop vs. "service down" (scenario 1): RestartCount + exit code + startup exception is a
    config/deploy problem, a stopped container with the last log line of normal operation is not.
  - Exit code 139 = 128 + 11 (SIGSEGV from the native runtime), 137 = SIGKILL/OOM, 1 = app exception.
  - "Who needs to act": whoever owns the last config/release change — roll the config back first,
    debug the typo afterwards. A crash loop also needs a decision on *when to stop retrying*.
  - Startup failures are invisible to metric/log/trace dashboards unless you alert on absence
    (scenario 7).

### Scenario 6: Observability Stack Down (blind spot)
Stop the monitoring instead of the game:

```bash
docker stop incident-lab-lgtm
```

Observation points (all measured):
- The game is completely unaffected: `curl -s -o /dev/null -w '%{http_code} %{time_total}\n' http://localhost:8080/`
  → `302` in 8–14 ms, and `docker stats` shows memory flat at ~545 MB (the OTLP exporter buffers
  and drops, it does not leak or block the request path). No exporter errors in `docker logs`.
- Grafana is unreachable, so you cannot see *anything*. This is a monitoring incident first, a game
  incident second — you don't yet know whether players are affected.
- Fallbacks while blind: `docker ps`, `docker logs incident-lab-openmu`, `docker stats`, `curl`
  against the panel and the game ports. Old Grafana data is still on disk; the LGTM volume survives.
- Recovery: `docker start incident-lab-lgtm` → Grafana healthy again within ~5 s; **traces and
  metrics resume within a minute or two** (observed: spans back at ~0.4/s two minutes after restart).
- **Logs do not resume on their own.** `{service_name="openmu"}` stays empty and the newest entry
  stays at the moment the collector was stopped (observed: still empty 8+ minutes after the
  collector came back). You have to restart the exporter — i.e. the game container:

```bash
docker compose restart openmu-startup   # logs flow again within ~45 s
```

- Triage practice:
  - "The collector is green again, but the log stream is still silent." How do you detect that?
    Per-signal freshness (`time() - max(timestamp(...))`, newest Loki entry), not the collector's
    own health check.
  - Design an alert that survives a collector restart: alert on the *age of data per signal*, and
    add "verify all three signals after pipeline recovery" to the runbook.
  - What order do you restore things in? Monitoring first (it's read-only for the game here), then
    verify the game through it.

### Scenario 7: Telemetry Switched Off (false green)
The pipeline is healthy and the collector is healthy, but the game never exports. This is the
dangerous version of "no alerts fired". Re-create OpenMU with an explicitly empty endpoint (the
compose default only applies when the variable is unset, see the `${OTEL_EXPORTER_OTLP_ENDPOINT-…}`
form in `docker-compose.yml`):

```bash
OTEL_EXPORTER_OTLP_ENDPOINT= docker compose up -d openmu-startup
```

Observation points (all measured):
- The game is completely healthy: `curl http://localhost:8080/` → `302` in ~20 ms, `docker logs`
  keeps showing startup and admin-panel lines.
- No spans: `sum(rate(otelcol_receiver_accepted_spans_total[1m]))` → `0`.
- No logs: `{service_name="openmu"}` stops (newest entry stays > 2 minutes old).
- No metrics: `count_over_time(db_client_connection_count{job="openmu"}[1m])` → empty.
- **The collector still looks perfectly healthy**:
  `sum(rate(otelcol_receiver_accepted_metric_points_total[1m]))` stays at ~42/s — those are the
  collector's own `otelcol_*` metrics. A "pipeline up" dashboard stays green while the service is
  dark, and a dashboard that only shows errors ("no errors") looks great too.
- Local fallback: `docker logs incident-lab-openmu` proves the app is fine and only the export is off.

Recovery (a plain `restart` would keep the empty env var, so re-create):

```bash
docker compose up -d --force-recreate openmu-startup
```

- Triage practice:
  - Which alert catches this? `time() - max(timestamp(db_client_connection_count{job="openmu"})) > 180`
    (data age, not data value) — see scenario 11 for the alert table.
  - "No data" vs. "zero" vs. "no error": how do you build each one so that a dashboard cannot be
    falsely green?
  - When you onboard a new title, what is the first check you ask the team for — a dashboard, or an
    assertion that data is flowing?

### Scenario 8: Resource Starvation (CPU Throttle)
"Slow, not down" from inside the container instead of outside (compare scenario 4):

```bash
docker update --cpus 0.1 incident-lab-openmu
```

Generate concurrent load in a second terminal:

```bash
for i in $(seq 24); do curl -s -o /dev/null -w '%{http_code} %{time_total}\n' http://localhost:8080/ & done; wait
```

Observation points (measured, 24 concurrent requests):
- Before: 24 × `302`, p50 3 ms, max 26 ms.
- With 0.1 CPU: still 24 × `302` (no errors, no crash), p50 50–90 ms, max 190–315 ms.
- `docker stats` shows the container pinned at its limit;
  `docker inspect incident-lab-openmu --format '{{.HostConfig.NanoCpus}}'` → `100000000` (0.1 CPU).
- Logs, metrics and traces keep flowing, the error rate stays at zero — the only symptom is latency,
  exactly like a noisy-neighbour / under-provisioned node at launch.
- Reset: `docker compose up -d --force-recreate openmu-startup`. (`docker update --cpus 0` did **not**
  clear the limit on Docker Desktop — `NanoCpus` stayed at `100000000`.)
- Triage practice:
  - How do you tell "the service is slow" from "this host/container is starved"? (CPU throttling and
    container-level CPU against request latency side by side.)
  - What is the difference in impact between this and scenario 1 — and which one pages at 3 a.m.?

### Scenario 9: Database Brownout (slow, not down)
The DB is reachable but every round trip costs 2 seconds — the dependency version of scenario 4, and
the most common shape of a "players say it's broken" launch morning. Put a Toxiproxy proxy in front
of Postgres and point OpenMU at it:

```bash
# 1. Proxy in front of postgres (inside the docker network, so the host port 5432 is untouched)
curl -X POST http://localhost:8474/proxies -H "Content-Type: application/json" \
  -d '{"name":"postgres-proxy","listen":"0.0.0.0:5432","upstream":"database:5432"}'

# 2. One-off env override -> re-creates OpenMU with DB_HOST=toxiproxy
DB_HOST=toxiproxy docker compose up -d openmu-startup
# wait for "Finished starting" in `docker logs incident-lab-openmu` (~10 s)

# 3. 1 s latency per direction on the DB traffic
curl -X POST http://localhost:8474/proxies/postgres-proxy/toxics -H "Content-Type: application/json" \
  -d '{"name":"db-latency","type":"latency","stream":"downstream","toxicity":1.0,"attributes":{"latency":1000}}'
curl -X POST http://localhost:8474/proxies/postgres-proxy/toxics -H "Content-Type: application/json" \
  -d '{"name":"db-latency-up","type":"latency","stream":"upstream","toxicity":1.0,"attributes":{"latency":1000}}'
```

Prove the dependency is slow but answerable:

```bash
docker exec incident-lab-db bash -c 'time PGPASSWORD=admin psql -h toxiproxy -U postgres -d openmu -tAc "select 1"'
# real 0m10.113s   (a handful of round trips x 2 s; the same query against `database` is ~0.05 s)
```

Observation points (measured):
- The container stays `Up`, there is no crash loop, and the admin panel still answers `302` fast —
  the bootstrap login user lives in memory, so the login itself is not a health signal.
- Prometheus shows the dependency latency:
  `sum(db_client_operation_duration_seconds_sum{job="openmu"}) / sum(db_client_operation_duration_seconds_count{job="openmu"})`
  rises from milliseconds to > 1 s per operation (measured while active: 34.2 s / 27 ops). The
  metric's `db_client_connection_pool_name` label reads `Host=toxiproxy;...` — that is the breadcrumb
  that tells you *which* dependency is slow.
- Logs stay clean: slow queries are not exceptions. Same "dashboards green, users unhappy" shape as
  scenario 4, but now the cause is inside the game's own call path (the periodic plugins, logins and
  saves that hit the DB block for seconds).
- Remove the latency (no restart needed, the app recovers on its own):

```bash
curl -X DELETE http://localhost:8474/proxies/postgres-proxy/toxics/db-latency
curl -X DELETE http://localhost:8474/proxies/postgres-proxy/toxics/db-latency-up
```

- Cleanup — leave the proxy *first*, then delete it, so no connections die during the switch:

```bash
docker compose up -d --force-recreate openmu-startup   # back to DB_HOST=database
curl -X DELETE http://localhost:8474/proxies/postgres-proxy
```

- Triage practice:
  - Distinguish "DB slow" (this), "DB down" (scenario 2) and "game slow" (scenario 4) using only
    metrics: operation duration vs. connection errors/exceptions vs. HTTP durations.
  - Which of the three is a launch blocker, which is a page at 3 a.m., which is a "watch for 10 more
    minutes"?
  - What would you have wanted on a dashboard to see this in under a minute?

### Scenario 10: Post-Incident Review from the Data
No fault to inject: take one of the drills above and build the evidence pack you would bring to a
post-incident review. Everything here is in the stack already.

Timeline building blocks (verified against this stack):

```bash
# 1. Container lifecycle — crashes, restarts, OOM, manual stops (epoch timestamps)
#    docker events streams until interrupted (and --until did not end it on Docker Desktop),
#    so wrap it in `timeout`
timeout 5 docker events --since 2h --filter container=incident-lab-openmu --format '{{.Time}} {{.Action}}'

# 2. Error mentions per minute (Loki / Grafana Explore) — widen by dropping the level filter
#    sum by (detected_level) (count_over_time({service_name="openmu"} | detected_level="error" [1m]))

# 3. Error families
#    {service_name="openmu"} | detected_level="error" |~ "(?i)npgsql|timeout|refused|resolve"

# 4. Exception volume (Prometheus)
#    sum(increase(dotnet_exceptions_total{job="openmu"}[15m]))

# 5. Data freshness per signal
#    time() - max(timestamp(db_client_connection_count{job="openmu"}))     # metric age, seconds
```

- What the signals gave in the drills: 415 exceptions accumulated over a 30-minute window after the
  crash-loop and brownout drills (`dotnet_exceptions_total`), a metric age of ~74 s when healthy vs.
  no samples at all in scenarios 5 and 7, and `die`/`start` pairs in `docker events` for the crash loop.
- Severity model to practice with (assign one per scenario *before* looking at the impact):

| Level | Definition | Example in this lab | Comms cadence |
| --- | --- | --- | --- |
| Sev 1 | Game unplayable / unavailable for a broad player set | scenario 1, scenario 5 (crash loop) | update every 15–30 min, dedicated owner |
| Sev 2 | Major feature or login broken for a subset, no workaround | scenario 2 (DB down while game is up) | update every 30–60 min |
| Sev 3 | Degraded experience, workaround or partial impact | scenarios 4, 8, 9 (latency, CPU, DB brownout) | update at milestones |
| Sev 4 | Internal-only / no player impact | scenarios 6, 7, 3 (pipeline down, telemetry off, recovery) | written update, no page |

- Blameless PIR template (fill it for one drill, one page):

```
Title / date / severity / incident owner:
Impact (who, how many, how long, what they experienced):
Detection (how we found out — alert, player report, dashboard; time to detect):
Timeline (UTC, one line per fact — from docker events + Loki timestamps):
Root cause (technical) and contributing factors (process, config, monitoring gaps):
What went well / what went badly:
Action items (owner, due date, one-line acceptance criteria) — monitoring, runbook, process:
Repeat pattern check (seen before in another title / earlier launch?):
```

- Example finding from scenario 6, usable as an interview story: "the collector restarted, health
  checks were green, traces and metrics returned, but the log stream stayed dark for 8+ minutes
  until the game was restarted" → action items: per-signal freshness alert, plus a runbook step that
  verifies each signal after pipeline recovery.
- Triage practice:
  - Turn the timeline into "time to detect / time to mitigate / time to recover".
  - Which single alert would have shortened this incident the most, and at what threshold?

### Scenario 11: Launch Readiness (pre-launch check and go/no-go)
Treat OpenMU as a title about to launch. Run the checklist, and deliberately break one line (e.g.
scenario 7 for stale telemetry, or scenario 5 for a crash loop) so you have to say "no-go" and
explain why. Every check below is a command or query that was verified on this stack.

| Check | How | Pass criteria |
| --- | --- | --- |
| Service up, panel responsive | `curl -s -o /dev/null -w '%{http_code} %{time_total}\n' http://localhost:8080/` | `302`, well under 100 ms |
| Game ports published | `docker port incident-lab-openmu` | 44405, 44406, 45901–45906, 45980 |
| DB reachable, pool healthy | `db_client_connection_count{job="openmu"}` in Prometheus (labels include `db_client_connection_state`) | idle connections > 0, no state other than `idle` |
| Telemetry fresh in all three signals | `sum(count_over_time({service_name="openmu"}[2m]))`; `sum(rate(otelcol_receiver_accepted_spans_total[2m]))`; `time() - max(timestamp(db_client_connection_count{job="openmu"}))` | spans > 0, metric age < 180 s, log entries exist for the running container (see note: the game is silent while idle) |
| No error storm | `sum(count_over_time({service_name="openmu"} \| detected_level="error" [15m]))` | `0` (or the known baseline) |
| Pipeline healthy | `sum(rate(otelcol_receiver_accepted_metric_points_total[5m]))` | > 0 |
| Alerts exist (not only dashboards) | build the rules from the table below in Grafana → Alerting | all rules Normal |
| Runbook exists | write a 10-line runbook for your own lab | someone else could follow it |
| Reset path known | `docker compose down -v && docker compose up -d` | lab returns to a known state |

Alerts to build in Grafana (Alerting → Alert rules; use the verified query as the condition):

| Alert | Query | Condition | Catches |
| --- | --- | --- | --- |
| No logs from game | `sum(count_over_time({service_name="openmu"}[5m]))` | `< 1` (treat No data as alerting) | scenarios 1, 5, 7 |
| Error spike | `sum(count_over_time({service_name="openmu"} \| detected_level="error" [5m]))` | `> 10` | scenarios 2, 5 |
| Metric staleness | `time() - max(timestamp(db_client_connection_count{job="openmu"}))` | `> 180` | scenarios 5, 6, 7 |
| Exceptions rising | `sum(increase(dotnet_exceptions_total{job="openmu"}[5m]))` | `> 0` | scenario 2, 5 |

- Caveat for the "no logs from game" rule (observed in this lab): OpenMU is silent while idle — after
  the startup burst there can be no log line for many minutes (measured: newest entry 7+ minutes old
  while healthy). A `count_over_time({service_name="openmu"}[5m]) < 1` alert therefore needs a longer
  window, or has to be paired with the metric/trace freshness alerts (which keep receiving samples),
  and it should be re-tested after a restart, which always produces a burst. The drill scripts use
  `uptime` instead: the startup burst of the running container must be in Loki.
- otel-lgtm has no Alertmanager, so alert rules are Grafana-managed: create them in the UI and add a
  contact point (Alerting → Contact points) if you want a notification. Without a contact point the
  rule state (`Normal` / `Pending` / `Firing`) is still visible in the UI and via the API
  (`/api/prometheus/grafana/api/v1/rules`), which is enough for a drill.
- Triage practice:
  - Say out loud *why* each check would be a no-go, and who you would tell.
  - Which check would you automate into the onboarding for a new title, and which stays a human
    judgment call?

### Using this lab in the interview
Map your drill notes to the job, so each answer starts with a real observation instead of a theory:

| Responsibility from the role | Where you practised it here |
| --- | --- |
| Get titles launch ready, support levels, checklists | scenario 11 (go/no-go checklist, alert table) |
| Triage health signals, translate them into what's happening and who acts | scenarios 1–9 triage practice lines |
| Build dashboards, alerts and thresholds that scale | scenario 11 alert table, scenario 6/7 freshness design |
| Keep incidents moving with a clear owner and severity | scenario 10 severity table, comms cadence |
| Run post-incident reviews and close follow-ups | scenario 10 PIR template + scenario 6 finding |
| Find repeat patterns across titles | scenario 10 "repeat pattern check", scenario 5 crash-loop + scenario 2 runtime failures |
| Reliability reporting for non-technical partners | drill log template, PIR template, timeline → TTD/TTM/TTR |
| Runbooks, checklists, knowledge base | scenario 11 runbook line; scenario 6 "verify all signals after recovery" |
| Automate with AI/scripts | the query snippets and the drill scripts you used to reproduce each scenario |

### Known Limitations
- No Alertmanager	otel-lgtm does not include Alertmanager. Alerts must be configured in the Grafana UI, or you must add an Alertmanager container yourself
- Incomplete latency metrics	OpenMU's OTLP metrics focus on player counts, resource usage, and throughput, and do not have fine-grained HTTP latency; for request durations use the traces in Tempo
- Memory usage	otel-lgtm requires an additional ~0.5–1 GB
- Single-container mode	In all-in-one mode, all subsystems are in one process, so you cannot kill a specific subsystem separately (e.g., only the game server)
- Anonymous Grafana	otel-lgtm runs Grafana with anonymous access in the Admin role. Fine for a local lab, never expose port 3000
- Lab-grade database credentials	`postgres` / `admin` and the bootstrap admin panel user `admin` / `openmu` are lab defaults — put your own values into a `.env` file (see `.env.example`) if you want to change them; note that `POSTGRES_*` only applies to a freshly created `dbdata` volume
- Game ports are database state	The published game ports match a freshly initialized database. If you reuse a `dbdata` volume from an older OpenMU version which still uses 55901/55902/55980, publish those ports as well or reset the lab with `docker compose down -v`
- Log export does not self-heal	After `otel-lgtm` restarts, spans and metrics come back within ~1 min, but the log stream stays silent until the OpenMU container is restarted (scenario 6). This is a property of the exporter, not of Loki
- `docker update` limits persist	`docker update --cpus 0` / `--memory 0` did not clear a limit on Docker Desktop (`HostConfig.NanoCpus` stayed set). Use `docker compose up -d --force-recreate openmu-startup` to return to the compose spec
- OOM evidence is transient	`docker inspect` reports `OOMKilled=false` again after the automatic restart. `RestartCount` and the `oom` event in `docker events` are the durable traces
- Env overrides last for the container's life	`DB_HOST=… docker compose up -d …` and `OTEL_EXPORTER_OTLP_ENDPOINT= docker compose up -d …` stick until the container is re-created without them (`--force-recreate`)

### Drill Log Template
After each scenario trigger, write a paragraph using this template:

```
Scenario:

Action:

Symptom (what you see first):

Signal source (logs/metrics/alerts/subjective experience):

Root cause assessment:

Recovery action:

If I did it again, what I would do first:

```