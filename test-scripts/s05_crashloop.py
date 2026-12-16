#!/usr/bin/env python3
"""Scenario 5: bad configuration -> crash loop (broken deploy).

Re-creates OpenMU with DB_HOST=nonexistent, collects the docker-level evidence
(Restarting (139), RestartCount, startup exception, docker events) and proves that
telemetry is completely blind. Always restores the container afterwards.
"""
import time

import labq

SEL = '{service_name="openmu"}'

print("== Scenario 5: bad configuration -> crash loop ==")
print("before:", labq.state()["status"], "| restarts", labq.state()["restarts"])

print("\n-> DB_HOST=nonexistent docker compose up -d openmu-startup")
print(" ", labq.compose("up", "-d", "openmu-startup", env={"DB_HOST": "nonexistent"}) or "ok")
try:
    for round_no in range(9):
        time.sleep(5)
        info = labq.state()
        print(
            f"  {(round_no + 1) * 5:2d}s: status={info['status']} exit={info['exit']}"
            f" restarts={info['restarts']}"
        )

    env_lines = labq.run("docker", "inspect", labq.APP, "--format",
                         "{{range .Config.Env}}{{println .}}{{end}}")
    print("what changed:", [line for line in env_lines.splitlines() if line.startswith("DB_HOST")])

    print("startup exception:")
    for line in labq.app_logs(tail=120).splitlines():
        if "does not resolve" in line or "Unhandled exception" in line or "CreateHostAsync" in line:
            print("  ", line.strip()[:180])

    code, seconds = labq.panel()
    series = len(labq.prom_series('db_client_connection_count{job="openmu"}'))
    print(
        f"panel: {code} (the process never listens) | logs in Loki 5m: {labq.loki_count(SEL, '5m'):g}"
        f" | job=openmu series: {series}"
    )

    actions = [action for _, action in labq.events(since="10m")]
    print(
        f"docker events (10m): {len(actions)} events — die={actions.count('die')}"
        f" start={actions.count('start')} oom={actions.count('oom')}"
    )
finally:
    print("\n-> restoring: docker compose up -d --force-recreate openmu-startup")
    print(" ", labq.compose("up", "-d", "--force-recreate", "openmu-startup") or "ok")
    print(f"ready after {labq.wait_app_ready()} s, panel up after {labq.wait_panel()} s")
    env_lines = labq.run("docker", "inspect", labq.APP, "--format",
                         "{{range .Config.Env}}{{println .}}{{end}}")
    print("DB_HOST now:", [line for line in env_lines.splitlines() if line.startswith("DB_HOST")])
    code, seconds = labq.panel()
    print(f"panel: {code} in {seconds:.3f}s | container {labq.state()['status']}")

