#!/usr/bin/env python3
"""Scenario 3: service recovery and verification (read-only checklist).

Run this after recovering from scenario 1 or 2: it verifies that the game, the
database and all three telemetry signals are really back, and that the documented
`docker compose up -d` recovery step is idempotent (no container gets restarted).
Exit code 1 when a check fails.
"""
import sys
import time

import labq

SEL = '{service_name="openmu"}'
ERR = SEL + ' | detected_level="error"'
results = []

print("== Scenario 3: recovery verification ==")
info = labq.state()
results.append(labq.check("game container running", info.get("status") == "running", info.get("status", "-")))

code, seconds = labq.panel()
results.append(labq.check("admin panel answers 302", code == 302 and seconds < 1.0,
                          f"{code} in {seconds:.3f}s"))

closed = [p for p in labq.GAME_PORTS if not labq.port_open(p)]
results.append(labq.check("game ports open", not closed,
                          f"all {len(labq.GAME_PORTS)} open" if not closed else f"closed: {closed}"))

results.append(labq.check("database healthy", labq.state(labq.DB).get("health") == "healthy",
                          labq.state(labq.DB).get("health", "-")))

idle = labq.prom_num('sum(db_client_connection_count{job="openmu",db_client_connection_state="idle"})')
results.append(labq.check("db pool has idle connections", idle > 0, f"idle={idle:g}"))

logs_ok, logs_detail = labq.logs_exported()
results.append(labq.check("logs exported for this run", logs_ok, logs_detail))

metric_age = labq.prom_num('time() - max(timestamp(db_client_connection_count{job="openmu"}))',
                           default=None)
fresh = metric_age is not None and metric_age < 180
results.append(labq.check("metrics fresh (< 180 s)", fresh,
                          f"metric age {metric_age:.0f} s" if fresh else f"metric age {metric_age}"))

spans = labq.prom_num('sum(rate(otelcol_receiver_accepted_spans_total[2m]))')
results.append(labq.check("traces flowing", spans > 0, f"spans/s {spans:.3f}"))

errors = labq.loki_count(ERR, "5m")
results.append(labq.check("no error storm (5m)", errors < 10, f"{errors:g} error lines in 5m"))

before = labq.state().get("restarts")
print("\n-> idempotency check: docker compose up -d")
print(" ", labq.compose("up", "-d") or "ok")
time.sleep(5)
after = labq.state()
results.append(labq.check("compose up is idempotent",
                          after.get("status") == "running" and after.get("restarts") == before,
                          f"status={after.get('status')} restarts {before} -> {after.get('restarts')}"))

failed = results.count("FAIL")
print(f"\n{len(results) - failed}/{len(results)} checks passed")
sys.exit(1 if failed else 0)
