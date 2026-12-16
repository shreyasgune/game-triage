#!/usr/bin/env python3
"""Extra drill: memory limit -> OOM.

Sets a 420 MB memory limit on the game container and watches what docker reports.
In this lab the OOM did not produce a clean, repeatable crash loop; the durable
evidence is `RestartCount` and the `oom` event in `docker events` (see scenario 5 in
the readme, which is why the drill lives there). Restores the container afterwards.
"""
import time

import labq

print("== Extra drill: memory limit -> OOM ==")
info = labq.state()
print(f"before: status={info['status']} restarts={info['restarts']} memory={info['memory']}")

print("-> docker update --memory 420m --memory-swap 420m", labq.APP)
print(" ", labq.run("docker", "update", "--memory", "420m", "--memory-swap", "420m", labq.APP) or "ok")
try:
    for round_no in range(10):
        time.sleep(4)
        info = labq.state()
        print(
            f"  {(round_no + 1) * 4:2d}s: status={info['status']} exit={info['exit']}"
            f" oom={info['oom']} restarts={info['restarts']} memory={info['memory']}"
        )
    print("ps:", labq.run("docker", "ps", "-a", "--format", "{{.Names}} {{.Status}}",
                          "--filter", "name=" + labq.APP))
    print("docker events (10m):", labq.events(since="10m")[-12:])
finally:
    print("\n-> reset: docker compose up -d --force-recreate openmu-startup")
    print(" ", labq.compose("up", "-d", "--force-recreate", "openmu-startup") or "ok")
    print(f"ready after {labq.wait_app_ready()} s, panel up after {labq.wait_panel()} s"
          f" | memory limit now: {labq.state()['memory']}")
    code, seconds = labq.panel()
    print(f"panel: {code} in {seconds:.3f}s | container {labq.state()['status']}")

