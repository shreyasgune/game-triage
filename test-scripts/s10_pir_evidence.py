#!/usr/bin/env python3
"""Scenario 10: post-incident review from the data (read-only).

Collects the evidence pack you would bring to a post-incident review: container
lifecycle, error mentions per family, exception volume and the freshness of every
signal. No fault is injected.

Usage: s10_pir_evidence.py [hours]   (default 2)
"""
import sys
import time

import labq

SEL = '{service_name="openmu"}'
ERR = SEL + ' | detected_level="error"'
HOURS = int(sys.argv[1]) if len(sys.argv) > 1 else 2
WINDOW = f"{HOURS}h"
EXC_INCREASE = 'sum(increase(dotnet_exceptions_total{job="openmu"}[15m]))'
EXC_TOTAL = 'sum(dotnet_exceptions_total{job="openmu"})'
METRIC_AGE = 'time() - max(timestamp(db_client_connection_count{job="openmu"}))'
SPANS = 'sum(rate(otelcol_receiver_accepted_spans_total[2m]))'

print(f"== Scenario 10: PIR evidence pack (last {WINDOW}) ==")

rows = labq.events(since=WINDOW)
counts = {}
for _, action in rows:
    counts[action] = counts.get(action, 0) + 1
print("\ncontainer lifecycle (docker events, newest last):")
for epoch, action in rows[-40:]:
    stamp = time.strftime("%H:%M:%S", time.localtime(epoch))
    print(f"  {stamp}  {action}")
print(f"  {len(rows)} events: {counts or 'none'}")

print(f"\nerror families (Loki, last {WINDOW}):")
for pattern in ("npgsql", "timeout", "refused", "resolve", "exception"):
    count = labq.loki_count(SEL + f' |~ "(?i){pattern}"', WINDOW)
    print(f"  {pattern:<10} {count:g}")
print(f"  {'errors':<10} {labq.loki_count(ERR, WINDOW):g}")

print("\nexception volume (Prometheus):")
print(f"  increase 15m: {labq.prom(EXC_INCREASE)}")
print(f"  counter now:  {labq.prom(EXC_TOTAL)}")

print("\nper-signal freshness:")
print(f"  logs:    newest entry {labq.loki_last_age(SEL)}s old")
print(f"  metrics: age {labq.prom(METRIC_AGE)} s")
print(f"  traces:  spans/s {labq.prom(SPANS)}")

print("\nturn this into time-to-detect / time-to-mitigate / time-to-recover, then fill")
print("the blameless PIR template in readme.md (scenario 10).")
