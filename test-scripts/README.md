# Drill scripts

One script per scenario from the main [`readme.md`](../readme.md). They use only the Python 3
standard library and the `docker` CLI (no dependencies), and they print the same observations
the readme describes, so a drill can be replayed with one command instead of typing the steps.

Run them from the repository root:

```bash
python3 test-scripts/s11_go_nogo.py     # read-only go/no-go checklist
python3 test-scripts/s05_crashloop.py   # crash loop drill, restores the container afterwards
```

| Script | Scenario | Fault it injects | Restores | Notes |
| --- | --- | --- | --- | --- |
| `labq.py` | – | none | – | shared helpers + CLI: `python3 test-scripts/labq.py state\|prom\|loki\|last\|http\|events` |
| `s01_service_down.py` | 1 | `docker stop` the game container | `docker start`, waits for `Finished starting` | ~1 min |
| `s02_database_down.py` | 2 | `docker stop` PostgreSQL | starts it, waits for the healthcheck | ~1.5 min |
| `s03_recovery_verify.py` | 3 | none (read-only) | – | 10 checks, exit code 1 on FAIL |
| `s04_latency_toxiproxy.py` | 4 | 2 s latency per direction on the panel proxy | deletes the proxy (also on error) | needs the `toxiproxy` container |
| `s05_crashloop.py` | 5 | re-creates OpenMU with `DB_HOST=nonexistent` | `up -d --force-recreate` with default env | ~1.5 min |
| `s06_collector_down.py` | 6 | stops `incident-lab-lgtm` | starts it; restarts the game only if the log stream stays dead | arg: seconds to wait for logs (default 150) |
| `s07_telemetry_off.py` | 7 | re-creates OpenMU with an empty `OTEL_EXPORTER_OTLP_ENDPOINT` | `up -d --force-recreate` | arg: settle seconds (default 90) |
| `s08_cpu_throttle.py` | 8 | `docker update --cpus 0.1` | `up -d --force-recreate` (clears the limit) | 24 concurrent panel requests |
| `s09_db_brownout.py` | 9 | 1 s latency per direction on DB traffic | latency off, re-create off the proxy, delete the proxy | optional stage arg (`proxy-create`, `recreate-host`, `latency-on`, `latency-off`, `cleanup`) |
| `s10_pir_evidence.py` | 10 | none (read-only) | – | arg: hours to look back (default 2) |
| `s11_go_nogo.py` | 11 | none (read-only) | – | prints GO / NO-GO, exit code 1 on NO-GO |
| `oom_memory_limit.py` | extra | 420 MB memory limit | `up -d --force-recreate` | the OOM drill behind scenario 5 |

## Notes

- Every fault script restores the lab in a `finally` block. If a run is interrupted, reset with
  `docker compose up -d --force-recreate openmu-startup` (or `docker compose up -d`).
- Docker Desktop does not clear `docker update --cpus 0` / `--memory 0` limits, so the scripts
  reset with `--force-recreate`.
- Log freshness: OpenMU logs its startup burst and then stays silent while idle, so a fixed
  "newest entry < 180 s" rule would flag a healthy lab. `labq.logs_exported()` compares the
  newest Loki entry with the container uptime instead. That is also why the "no logs from game"
  alert in the readme needs a longer window or a combination with the metric/trace freshness
  alerts.
- `s09_db_brownout.py` runs `psql` through the proxy with the default credentials
  (`postgres` / `admin`); `.env` overrides are not read.
- The scripts read Grafana through the anonymous-admin datasource proxy on `localhost:3000`
  (`/api/datasources/proxy/uid/{prometheus,loki}`), so Grafana has to be up.
