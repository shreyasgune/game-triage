#!/usr/bin/env python3
"""Scenario 7: telemetry switched off (false green).

Re-creates OpenMU with an explicitly empty OTEL_EXPORTER_OTLP_ENDPOINT. The game is
healthy, the collector is healthy, and no data arrives for the service. Always
restores the container afterwards.

Usage: s07_telemetry_off.py [settle seconds]   (default 90)
"""
import sys
import time

import labq

SEL = '{service_name="openmu"}'
SETTLE = int(sys.argv[1]) if len(sys.argv) > 1 else 90


def endpoint():
    env_lines = labq.run("docker", "inspect", labq.APP, "--format",
                         "{{range .Config.Env}}{{println .}}{{end}}")
    return [line for line in env_lines.splitlines() if line.startswith("OTEL_EXPORTER_OTLP_ENDPOINT")]


SPANS = 'sum(rate(otelcol_receiver_accepted_spans_total[1m]))'
POINTS = 'sum(rate(otelcol_receiver_accepted_metric_points_total[1m]))'
REFUSED_LOGS = 'sum(rate(otelcol_receiver_refused_log_records_total[1m]))'
METRIC_SAMPLES = 'sum(count_over_time(db_client_connection_count{job="openmu"}[1m]))'
METRIC_AGE = 'time() - max(timestamp(db_client_connection_count{job="openmu"}))'

print("== Scenario 7: telemetry switched off (false green) ==")
print(f"baseline: spans/s {labq.prom(SPANS)} | logs 1m {labq.loki_count(SEL, '1m'):g}"
      f" | panel {labq.panel()}")

print("\n-> OTEL_EXPORTER_OTLP_ENDPOINT= docker compose up -d openmu-startup")
print(" ", labq.compose("up", "-d", "openmu-startup", env={"OTEL_EXPORTER_OTLP_ENDPOINT": ""}) or "ok")
print(f"ready after {labq.wait_app_ready()} s | endpoint in container: {endpoint()}")
try:
    time.sleep(SETTLE)
    code, seconds = labq.panel()
    print(f"panel: {code} in {seconds:.3f}s (game is fine)")
    print(f"spans/s: {labq.prom(SPANS)}")
    print(f"logs in 1m: {labq.loki_count(SEL, '1m'):g} | newest entry {labq.loki_last_age(SEL)}s old")
    print(f"metric samples in 1m: {labq.prom(METRIC_SAMPLES)}")
    print(f"collector looks healthy: metric points/s {labq.prom(POINTS)}"
          f" | refused logs {labq.prom(REFUSED_LOGS)}")
    lines = len(labq.app_logs(tail=25).splitlines())
    print(f"local proof that only the export is off: {lines} lines via docker logs")
finally:
    print("\n-> restoring: docker compose up -d --force-recreate openmu-startup")
    print(" ", labq.compose("up", "-d", "--force-recreate", "openmu-startup") or "ok")
    print(f"ready after {labq.wait_app_ready()} s")
    time.sleep(60)
    print(f"after recovery: spans/s {labq.prom(SPANS)} | newest log {labq.loki_last_age(SEL)}s old"
          f" | metric age {labq.prom(METRIC_AGE)} s")
    code, seconds = labq.panel()
    print(f"panel: {code} in {seconds:.3f}s")

