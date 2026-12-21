---
name: dev2-host-triage
description: >-
  Diagnose slowness, swap thrashing, OOM kills, cgroup limit drift, or disk and
  NVMe exhaustion on the shared dev2 host (192.168.4.2). Use during host
  incident triage and owner attribution; use dev2-bench-check instead for
  benchmark go/no-go readiness gating.
---

# dev2-host-triage

Read-only incident triage playbook for `dev2` (80-core shared Rocky Linux 9 host running ~30 team Podman containers). Stay strictly read-only until the user approves remediation, and never kill another user's processes or delete another user's files without explicit consent.

## 1. Check Host Load and Pressure (SOS API + Kernel PSI)

```bash
BASE_URL="${DEV2_SOS_URL:-http://192.168.4.2:8773}"
curl -fsS "${BASE_URL}/api/bench-readiness?minutes=5"
curl -fsS "${BASE_URL}/api/history?window=1h" | tail -c 4000
cat /proc/pressure/cpu /proc/pressure/io /proc/pressure/memory
free -h && vmstat 1 3
```

Identify top `neighbors` (`by_cpu`, `by_io`, `spiking`), iowait, PSI stalls, and swap activity.

## 2. Check Memory, Swap, OOM, and Container Cgroup Drift

```bash
swapon --show
dmesg -T | grep -iE 'oom|killed process|reclaim_high' | tail -n 30
cd ~/gh/cubrid-dev2-server && just update-limits
```

- Flag any running container with `limits: "drift"` or missing `64g`/`0-swap`/`4096 pids`/`40 cpus` defaults.
- Flag any container or YAML entry with `MemoryHigh` (`reclaim_high` without `systemd-oomd` caused the 2026-12-11 `dev2` thrashing outage).

## 3. Check Disk and NVMe Usage by Physical Device and Owner

```bash
df -h / /home /mnt/nvme/data-*
iostat -xz 1 2
```

Physical device layout:
- `/` sits on `sdb`
- `/home` is an LVM volume over `sda` + `sdb`
- `/mnt/nvme/data-1`..`data-8` sit on `nvme0n1` (XFS, ~465.52 GiB each)

Attribute NVMe usage or I/O contention to the registered owner:

| Mount Path | Owner | Container Prefix |
|---|---|---|
| `/mnt/nvme/data-1` | `hornetmj` | `hornetmj` |
| `/mnt/nvme/data-2` | `lht1199` | `lht1199` |
| `/mnt/nvme/data-3` | `youngjun9072` | `youngjun` |
| `/mnt/nvme/data-4` | `hgryoo` | `hgryoo` (reserved) |
| `/mnt/nvme/data-5` | `vimkim` | `vimkim` |
| `/mnt/nvme/data-6` | `yeunjunlee` | `yeunjun` |
| `/mnt/nvme/data-7` | `H2SU` | `heexoo` |
| `/mnt/nvme/data-8` | `InChiJun` | `chijun` |

If `/` or `/home` is near capacity (>=90%), inspect `sudo podman system df` and large host directories read-only before recommending cleanup.

## 4. Check CPU Frequency Governor

```bash
cat /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor | sort -u
tuned-adm active
```

If any CPU shows `schedutil` or `powersave` instead of `performance`, hand off or switch to `dev2-cpu-governor` diagnostics (`cpuperf status` / `tuned-ppd.service` masking check).

## 5. Report Attribution and Safe Next Steps

Summarize findings in four ordered lines:
1. **Symptom & severity** (CPU/PSI/swap/disk/governor numbers actually observed).
2. **Primary source** (container name, physical disk/mount, or host service).
3. **Owner attribution** (container owner from `containers.yaml` or NVMe owner from the table above).
4. **Recommended safe action** (e.g., `just update-limits --apply <name>`, contacting the owner to clean `/mnt/nvme/data-N` or throttle jobs, or `cpuperf apply --mode server-performance`).

*Done when* every active bottleneck is tied to observed metrics, its owner/device is identified, and no unapproved host mutation occurred.
