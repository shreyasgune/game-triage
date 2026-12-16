#!/usr/bin/env python3
"""Scenario 6: observability stack down (blind spot).

Stops incident-lab-lgtm, shows that the game does not notice, starts the collector
again and watches which signals come back. Traces and metrics recover on their own;
the log stream stays silent until the exporter (the game container) is restarted.

Usage: s06_collector_down.py [seconds to wait for the log stream]   (default 150)
"""
import sys
import time

import labq

SEL = '{service_name="openmu"}'
WAIT = int(sys.argv[1]) if len(sys.argv) > 1 else 150

print("== Scenario 6: observability stack down ==")
code, seconds = labq.panel()
print(f"baseline: panel {code} in {seconds:.3f}s | log age {labq.loki_last_age(SEL)}s")

print("\n-> docker stop", labq.LGTM)
print(" ", labq.run("docker", "stop", labq.LGTM) or "stopped")
time.sleep(10)
for _ in range(3):
    code, seconds = labq.panel()
    print(f"  game panel while blind: {code} in {seconds:.3f}s")
    time.sleep(2)
print("openmu memory:", labq.run("docker", "stats", "--no-stream", "--format", "{{.MemUsage}}", labq.APP))
print("grafana health:", labq.http(labq.GRAFANA + "/api/health", timeout=5))
print("local fallback still works:", len(labq.app_logs(tail=20).splitlines()), "log lines via docker logs")

print("\n-> docker start", labq.LGTM)
restart_epoch = time.time()
print(" ", labq.run("docker", "start", labq.LGTM) or "started")
started = restart_epoch
collector_up = None
while time.time() - started < 120:
    code, _ = labq.http(labq.GRAFANA + "/api/health", timeout=5)
    if code == 200:
        collector_up = time.time() - started
        break
    time.sleep(2)
print(f"grafana healthy again after {collector_up:.0f} s" if collector_up is not None
      else "grafana did not come back within 120 s")

spans_first_seen = None
fresh_after_restart = False
deadline = time.time() + WAIT
while time.time() < deadline:
    spans = labq.prom_num('sum(rate(otelcol_receiver_accepted_spans_total[2m]))')
    age = labq.loki_last_age(SEL)
    since_restart = time.time() - restart_epoch
    # a log line is "new" when it is younger than the collector restart
    fresh_after_restart = age is not None and age < since_restart
    if spans > 0 and spans_first_seen is None:
        spans_first_seen = time.time() - started
    counts = labq.loki_count(SEL, "2m")
    print(f"  +{time.time() - started:3.0f}s: spans/s {spans:.3f} | logs in 2m {counts:g}"
          f" | newest log {age}s old | new since restart: {fresh_after_restart}")
    time.sleep(20)

resumed = f"{spans_first_seen:.0f}" if spans_first_seen is not None else "never"
print(f"\nfindings: spans resumed after {resumed} s, log stream is {labq.loki_last_age(SEL)}s old"
      f" | log entries since the collector restart: {fresh_after_restart}")
if not fresh_after_restart:
    print("-> logs did NOT resume on their own; restarting the exporter:")
    print(" ", labq.compose("restart", "openmu-startup") or "restarted")
    print(f"ready after {labq.wait_app_ready()} s, panel up after {labq.wait_panel()} s")
    started = time.time()
    while time.time() - started < 120 and labq.loki_count(SEL, "1m") == 0:
        time.sleep(5)
    print(f"logs flowing again {int(time.time() - started)} s after the restart"
          f" ({labq.loki_count(SEL, '1m'):g} lines in 1m)")
