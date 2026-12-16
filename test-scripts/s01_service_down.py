#!/usr/bin/env python3
"""Scenario 1: the game service is completely down.

Stops incident-lab-openmu, shows what "down" looks like in every signal, starts it
again and waits for the startup to finish. Restores the lab at the end.
"""
import time

import labq

SEL = '{service_name="openmu"}'
METRIC_AGE = 'time() - max(timestamp(db_client_connection_count{job="openmu"}))'

print("== Scenario 1: game service completely down ==")
code, seconds = labq.panel()
print(
    f"baseline panel: {code} in {seconds:.3f}s | log age {labq.loki_last_age(SEL)}s"
    f" | container {labq.state()['status']}"
)
print(f"baseline metric age: {labq.prom(METRIC_AGE)} s")

print("\n-> docker stop", labq.APP)
print(" ", labq.run("docker", "stop", labq.APP) or "stopped")
time.sleep(5)

code, seconds = labq.panel()
print(f"panel: {code} (0 = connection refused, not a 5xx) in {seconds:.3f}s")
print("game port 44405 open:", labq.port_open(44405))
info = labq.state()
print(f"container: status={info['status']} exit={info['exit']} restarts={info['restarts']}")
print("docker events (last 5m):", labq.events(since="5m"))
print(f"log age now: {labq.loki_last_age(SEL)}s")

time.sleep(30)
print(f"metric age after 30s: {labq.prom(METRIC_AGE)} s (grows while no samples arrive)")

print("\n-> restoring: docker start", labq.APP)
print(" ", labq.run("docker", "start", labq.APP) or "started")
print(f"ready after {labq.wait_app_ready()} s, panel up after {labq.wait_panel()} s")
code, seconds = labq.panel()
print(f"panel: {code} in {seconds:.3f}s | container {labq.state()['status']}")

