#!/usr/bin/env python3
"""Scenario 2: database down (dependency failure).

Stops incident-lab-db while the game container keeps running, shows the error
signals that appear in Loki/Prometheus, then starts the database again and verifies
that OpenMU recovers on its own (no game restart needed).
"""
import time

import labq

SEL = '{service_name="openmu"}'
ERR = SEL + ' | detected_level="error"'
NPGSQL = SEL + ' |~ "(?i)(npgsql|transient failure|refused)"'
IDLE = 'sum(db_client_connection_count{job="openmu",db_client_connection_state="idle"})'
POINTS = 'sum(rate(otelcol_receiver_accepted_metric_points_total[1m]))'


def exceptions():
    return labq.prom_num('sum(dotnet_exceptions_total{job="openmu"})')


code, seconds = labq.panel()
print("== Scenario 2: database down ==")
print(
    f"baseline: panel {code} in {seconds:.3f}s | errors(1m) {labq.loki_count(ERR, '1m')}"
    f" | idle connections {labq.prom(IDLE)}"
)
exceptions_before = exceptions()

print("\n-> docker stop", labq.DB)
print(" ", labq.run("docker", "stop", labq.DB) or "stopped")
time.sleep(40)  # the background plugins hit the DB within ~30 s

code, seconds = labq.panel()
print(f"panel: {code} in {seconds:.3f}s (bootstrap login lives in memory)")
print(f"game container: {labq.state()['status']} (still running, degraded)")
print(f"errors in last 1m: {labq.loki_count(ERR, '1m')} | last 2m: {labq.loki_count(ERR, '2m')}")
print(f"npgsql/refused lines in last 2m: {labq.loki_count(NPGSQL, '2m')}")
print(f"exceptions added: {exceptions() - exceptions_before}")
states = [
    s["metric"].get("db_client_connection_state")
    for s in labq.prom_series('db_client_connection_count{job="openmu"}')
]
print(f"db_client_connection_count series: {states or 'stale / none'}")
print(f"collector still receiving metric points: {labq.prom(POINTS)}/s")

print("\n-> restoring: docker start", labq.DB)
print(" ", labq.run("docker", "start", labq.DB) or "started")
print(f"db healthy after {labq.wait_db_healthy()} s")
time.sleep(20)
print(f"errors in last 1m after recovery: {labq.loki_count(ERR, '1m')}")
print(f"idle connections: {labq.prom(IDLE)}")
print(f"panel: {labq.panel()}")
print(f"container: {labq.state()['status']} (no game restart was needed)")

