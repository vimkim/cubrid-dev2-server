---
name: dev2-cpu-governor
description: >-
  Verify or switch the dev2 Rocky Linux 9 host CPU frequency governor across
  all 5 policy layers (TuneD, tuned-ppd, cpupower, force-cpu-performance, sysfs)
  and cpuperf-tui. Use when checking whether CPU governor is performance,
  investigating governor drift to schedutil/balanced, or safely changing or
  rolling back host CPU power policy.
---

# dev2-cpu-governor

On `dev2` (Rocky Linux 9.6, `intel_cpufreq` with passive `intel_pstate`), keeping every CPU at `performance` across reboots depends on 5 coordinated policy layers ([RND-2534](http://jira.cubrid.com/browse/RND-2534)).

## 5-Layer Policy Architecture (SSOT)

| Layer / Path | Expected `dev2` State | Role & Pitfall |
|---|---|---|
| `tuned.service` (`/etc/tuned/active_profile`) | `enabled` / `active`, `throughput-performance` | **Primary SSOT**. Manage via `sudo tuned-adm profile <profile>`. |
| `force-cpu-performance.service` (`/usr/local/sbin/force-cpu-performance`) | `enabled` / `active (exited)` | **Late-boot hard override** (`After=tuned.service ...`). Forces `scaling_governor=performance`, `energy_performance_preference=performance`, `min_perf_pct=100` on every boot. |
| `tuned-ppd.service` (`/etc/tuned/ppd_base_profile`, `/etc/tuned/ppd.conf`) | `masked` (`performance`) | D-Bus activation bridge for Power Profiles API. If unmasked with stale `balanced`, portal queries silently revert TuneD to `balanced` / `schedutil`. |
| `cpupower.service` (`/etc/sysconfig/cpupower`) | `disabled` | Conflicts with `tuned.service`. `CPUPOWER_START_OPTS="frequency-set -g performance"`, `CPUPOWER_STOP_OPTS=""`. |
| `/etc/default/cpupower` | Ignored | Legacy Debian/Ubuntu path; Rocky Linux 9 never reads it. |

## Preferred Tool: `cpuperf-tui`

When `cpuperf` (`vimkim/cpuperf-tui`) is installed, prefer it over manual layer edits because it checks all 5 layers and handles `tuned-ppd` masking and `force-cpu-performance` automatically:

```bash
cpuperf status
cpuperf verify --expect server-performance
cpuperf plan --mode server-performance   # or tuned:balanced, cpupower:schedutil, desktop-ppd
cpuperf apply --mode server-performance
```

Install if missing: `uv tool install git+https://github.com/vimkim/cpuperf-tui`.

## 1. Read-Only Verification

Run these commands to verify all 5 layers and kernel `sysfs` directly:

```bash
tuned-adm active
tuned-adm verify
cat /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor | sort -u
systemctl is-enabled tuned.service cpupower.service tuned-ppd.service force-cpu-performance.service
```

Expected healthy `dev2` output:
- `Current active profile: throughput-performance`
- `Verification succeeded, current system settings match the preset profile.`
- `performance`
- `enabled` / `disabled` / `masked` / `enabled`

If `scaling_governor` shows `schedutil` or `powersave`, check `journalctl -u tuned -u tuned-ppd -u force-cpu-performance -b` and `/etc/tuned/ppd_base_profile` before changing anything.

*Done when* all 5 layers and kernel `sysfs` values are verified and reported.

## 2. Policy Switching by Scenario

- **Scenario A — Other `performance` TuneD profile** (e.g., `latency-performance`, `hpc-compute`):
  ```bash
  sudo tuned-adm profile latency-performance
  ```
  Keep `force-cpu-performance.service` enabled and `tuned-ppd.service` masked.
- **Scenario B — Non-`performance` TuneD profile** (e.g., `balanced` / `schedutil` or `powersave`):
  Disable `force-cpu-performance.service` first (otherwise the next reboot silently forces `performance` back), then switch TuneD:
  ```bash
  sudo systemctl disable --now force-cpu-performance.service
  sudo tuned-adm profile balanced
  ```
  Keep `tuned-ppd.service` masked and `cpupower.service` disabled.
- **Scenario C — Manage directly via `cpupower.service` instead of TuneD**:
  Disable `force-cpu-performance.service`, run `sudo systemctl disable --now tuned.service`, set `CPUPOWER_START_OPTS="frequency-set -g <governor>"` and `CPUPOWER_STOP_OPTS=""` in `/etc/sysconfig/cpupower`, then run `sudo systemctl enable --now cpupower.service`.
- **Scenario D — Restore GNOME / desktop PPD switching (Rollback)**:
  ```bash
  sudo systemctl unmask tuned-ppd.service
  sudo systemctl disable --now force-cpu-performance.service
  sudo rm -f /etc/systemd/system/force-cpu-performance.service /usr/local/sbin/force-cpu-performance
  sudo systemctl daemon-reload
  sudo tuned-adm profile balanced
  printf 'balanced\n' | sudo tee /etc/tuned/ppd_base_profile
  ```

Note on legacy scripts in `~/gh/cubrid-dev2-server/cpu-performance/`: `apply-performance-governor-no-reboot.sh` alone does **not** mask `tuned-ppd.service` or install `force-cpu-performance.service`, and `collected-*.txt` outputs from `collect-cpupower-info.sh` must never be committed.

*Done when* `cpuperf verify` (or `tuned-adm verify` + `scaling_governor` + `systemctl is-enabled`) confirms the target mode persists.
