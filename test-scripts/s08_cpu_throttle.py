#!/usr/bin/env python3
"""Scenario 8: resource starvation (CPU throttle).

Throttles the game container to 0.1 CPU, fires 24 concurrent requests against the
admin panel and prints the latency distribution. The reset uses `--force-recreate`
because `docker update --cpus 0` did not clear the limit on Docker Desktop.
"""
import time
from concurrent.futures import ThreadPoolExecutor

import labq

N = 24


def burst(n=N, workers=N):
    started = time.time()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(lambda _: labq.http(labq.PANEL, timeout=30), range(n)))
    wall = time.time() - started
    codes = {}
    times = []
    for code, seconds in results:
        codes[code] = codes.get(code, 0) + 1
        if code:
            times.append(seconds)
    times.sort()
    if not times:
        print(f"  n={n} wall={wall:.2f}s codes={codes} — no request got through")
        return
    print(f"  n={n} wall={wall:.2f}s codes={codes} min={times[0]:.3f}"
          f" p50={times[len(times) // 2]:.3f} max={times[-1]:.3f}")


print("== Scenario 8: CPU throttle ==")
print("nanocpus before:", labq.state()["nanocpus"])
print("baseline:")
burst()

print("\n-> docker update --cpus 0.1", labq.APP)
print(" ", labq.run("docker", "update", "--cpus", "0.1", labq.APP) or "ok")
print("nanocpus now:", labq.state()["nanocpus"])
try:
    for _ in range(3):
        burst()
        time.sleep(1)
    print("container CPU (docker stats):",
          labq.run("docker", "stats", "--no-stream", "--format", "{{.CPUPerc}}", labq.APP))
    logs = labq.loki_count('{service_name="openmu"}', "1m")
    errors = labq.loki_count('{service_name="openmu"} | detected_level="error"', "1m")
    spans = labq.prom('sum(rate(otelcol_receiver_accepted_spans_total[1m]))')
    print(f"logs 1m: {logs:g} | errors 1m: {errors:g} | spans/s {spans} (telemetry keeps flowing)")
finally:
    print("\n-> reset: docker compose up -d --force-recreate openmu-startup")
    print(" ", labq.compose("up", "-d", "--force-recreate", "openmu-startup") or "ok")
    print(f"ready after {labq.wait_app_ready()} s, panel up after {labq.wait_panel()} s"
          f" | nanocpus now: {labq.state()['nanocpus']}")
    print("after reset:")
    burst()
