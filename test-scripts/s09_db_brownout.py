#!/usr/bin/env python3
"""Scenario 9: database brownout (slow, not down).

Puts a Toxiproxy proxy in front of Postgres, points OpenMU at it (DB_HOST=toxiproxy)
and adds 1 s latency per direction. The DB stays reachable, the game stays Up, and
the only visible symptom is the operation duration metric.

Usage: s09_db_brownout.py [stage]
stages: full (default) | proxy-create | recreate-host | latency-on | latency-off | cleanup
"""
import sys
import time

import labq

PROXY = "/proxies/postgres-proxy"
PSQL = "time PGPASSWORD=admin psql -h toxiproxy -U postgres -d openmu -tAc 'select 1'"
ERR = '{service_name="openmu"} | detected_level="error"'
DB_OP_AVG = ('sum(db_client_operation_duration_seconds_sum{job="openmu"}) '
             '/ sum(db_client_operation_duration_seconds_count{job="openmu"})')
DB_OP_P95 = 'histogram_quantile(0.95, sum by (le) (rate(db_client_operation_duration_seconds_bucket[2m])))'
HTTP_P95 = 'histogram_quantile(0.95, sum by (le) (rate(http_server_request_duration_seconds_bucket[2m])))'


def panel():
    for _ in range(3):
        code, seconds = labq.panel()
        print(f"  panel: {code} in {seconds:.3f}s")
        time.sleep(2)


def proxy_create():
    print("create proxy:", labq.toxi("POST", "/proxies", {
        "name": "postgres-proxy", "listen": "0.0.0.0:5432", "upstream": "database:5432",
    }))


def recreate_host():
    print(labq.compose("up", "-d", "openmu-startup", env={"DB_HOST": "toxiproxy"}) or "ok")
    print(f"ready after {labq.wait_app_ready()} s, panel up after {labq.wait_panel()} s")


def latency_on():
    print("downstream:", labq.toxi("POST", PROXY + "/toxics", {
        "name": "db-latency", "type": "latency", "stream": "downstream", "toxicity": 1.0,
        "attributes": {"latency": 1000},
    }) or "created")
    print("upstream:  ", labq.toxi("POST", PROXY + "/toxics", {
        "name": "db-latency-up", "type": "latency", "stream": "upstream", "toxicity": 1.0,
        "attributes": {"latency": 1000},
    }) or "created")


def latency_off():
    print("del downstream:", labq.toxi("DELETE", PROXY + "/toxics/db-latency"))
    print("del upstream:  ", labq.toxi("DELETE", PROXY + "/toxics/db-latency-up"))


def cleanup():
    # Leave the proxy FIRST, then delete it, so no connection dies during the switch.
    print(labq.compose("up", "-d", "--force-recreate", "openmu-startup") or "ok")
    print(f"ready after {labq.wait_app_ready()} s, panel up after {labq.wait_panel()} s")
    print("delete proxy:", labq.toxi("DELETE", PROXY))


def measure():
    panel()
    print(f"  db op avg (s): {labq.prom(DB_OP_AVG)}")
    print(f"  db op p95 (s): {labq.prom(DB_OP_P95)}")
    print(f"  http p95 (s):  {labq.prom(HTTP_P95)}")
    pools = [s["metric"].get("db_client_connection_pool_name")
             for s in labq.prom_series('db_client_connection_count{job="openmu"}')]
    print(f"  pool label (breadcrumb): {pools[:1] or 'none'}")
    print(f"  container: {labq.state()['status']} | errors 1m: {labq.loki_count(ERR, '1m'):g}")
    print("  psql through the proxy (expect ~10 s, ~0.05 s directly):")
    print(labq.run("docker", "exec", labq.DB, "bash", "-c", PSQL))


def full():
    proxy_create()
    try:
        recreate_host()
        latency_on()
        time.sleep(3)
        print("\nwith 1 s latency per direction:")
        measure()
        print("\n-> latency off (no restart needed, the app recovers on its own)")
        latency_off()
        time.sleep(5)
        print(f"after latency off: panel {labq.panel()}")
        print(f"  db op avg (s): {labq.prom(DB_OP_AVG)}")
    finally:
        print("\n-> cleanup")
        cleanup()


STAGES = {
    "proxy-create": proxy_create,
    "recreate-host": recreate_host,
    "latency-on": latency_on,
    "latency-off": latency_off,
    "cleanup": cleanup,
}

if __name__ == "__main__":
    print("== Scenario 9: database brownout ==")
    stage = sys.argv[1] if len(sys.argv) > 1 else "full"
    if stage == "full":
        full()
    elif stage in STAGES:
        STAGES[stage]()
    else:
        print(__doc__)
        sys.exit(2)
