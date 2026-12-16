#!/usr/bin/env python3
"""Scenario 11: launch readiness (pre-launch check and go/no-go, read-only).

Runs the checklist from the readme against the running lab and prints GO or NO-GO.
Break one line first (e.g. scenario 7 for stale telemetry, scenario 5 for a crash
loop) to practise saying "no-go" and explaining why. Exit code 1 on NO-GO.
"""
import sys

import labq

SEL = '{service_name="openmu"}'
ERR = SEL + ' | detected_level="error"'
results = []

print("== Scenario 11: launch readiness / go-no-go ==")
info = labq.state()
results.append(labq.check("game container running", info.get("status") == "running", info.get("status", "-")))

code, seconds = labq.panel()
results.append(labq.check("admin panel 302, < 100 ms", code == 302 and seconds < 0.1,
                          f"{code} in {seconds:.3f}s"))

published = labq.run("docker", "port", labq.APP)
missing = [str(p) for p in labq.GAME_PORTS if f"{p}/tcp" not in published]
results.append(labq.check("game ports published", not missing,
                          f"all {len(labq.GAME_PORTS)} published" if not missing else f"missing: {missing}"))

db = labq.state(labq.DB)
results.append(labq.check("database healthy", db.get("health") == "healthy", db.get("health", "-")))

idle = labq.prom_num('sum(db_client_connection_count{job="openmu",db_client_connection_state="idle"})')
results.append(labq.check("db pool has idle connections", idle > 0, f"idle={idle:g}"))

logs_ok, logs_detail = labq.logs_exported()
results.append(labq.check("logs exported since startup", logs_ok, logs_detail))

spans = labq.prom_num('sum(rate(otelcol_receiver_accepted_spans_total[2m]))')
results.append(labq.check("traces flowing", spans > 0, f"spans/s {spans:.3f}"))

metric_age = labq.prom_num('time() - max(timestamp(db_client_connection_count{job="openmu"}))',
                           default=None)
age_ok = metric_age is not None and metric_age < 180
results.append(labq.check("metrics flowing", age_ok,
                          f"metric age {metric_age:.0f} s" if age_ok else f"metric age {metric_age}"))

errors = labq.loki_count(ERR, "15m")
results.append(labq.check("no error storm (15m)", errors < 10, f"{errors:g} error lines"))

points = labq.prom_num('sum(rate(otelcol_receiver_accepted_metric_points_total[5m]))')
results.append(labq.check("telemetry pipeline healthy", points > 0, f"metric points/s {points:.1f}"))

rules = labq.alert_rule_count()
results.append(labq.check("alert rules exist", rules > 0,
                          f"{rules} Grafana alert rules" if rules >= 0 else "Grafana unreachable",
                          warn=True))

runbook = (labq.REPO / "readme.md").is_file() and (labq.REPO / "test-scripts").is_dir()
results.append(labq.check("runbook / drill notes present", runbook, "readme.md + test-scripts/"))

failed = results.count("FAIL")
print(f"\n{len(results) - failed}/{len(results)} checks passed, {results.count('WARN')} warnings")
print("GO" if not failed else "NO-GO — fix the FAIL rows before launch (or state why they are accepted risk)")
sys.exit(1 if failed else 0)
