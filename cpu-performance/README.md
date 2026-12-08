# CPU Performance Governor (`dev2` Rocky Linux 9.6)

Languages: **English** | [한국어](README.ko.md)

This directory documents how the `dev2` host (`Rocky Linux 9.6`, `intel_cpufreq` with passive `intel_pstate`) was permanently locked to the `performance` CPU frequency governor across reboots, along with the helper scripts created during the investigation ([RND-2534](http://jira.cubrid.com/browse/RND-2534)).

## Recommended Tool: `cpuperf-tui`

For inspecting, verifying, or safely switching CPU frequency policy across all 5 layers (`TuneD`, `tuned-ppd`, `cpupower.service`, `force-cpu-performance.service`, and kernel `sysfs`), use [vimkim/cpuperf-tui](https://github.com/vimkim/cpuperf-tui):

```bash
uv tool install git+https://github.com/vimkim/cpuperf-tui
cpuperf status
cpuperf verify --expect server-performance
cpuperf plan --mode server-performance   # or tuned:balanced, cpupower:schedutil, desktop-ppd
cpuperf apply --mode server-performance
cpuperf tui
```

It automatically handles `tuned-ppd.service` masking and disables `force-cpu-performance.service` when switching away from `performance` so reboots do not silently overwrite your change.

## Final Conclusion: How `performance` Was Fixed Across Reboots

### True Root Cause (`tuned-ppd` D-Bus Activation)

Rocky Linux 9 had two separate persistent power-policy layers:

1. **TuneD**: `/etc/tuned/active_profile`
2. **TuneD Power Profiles Daemon compatibility bridge (`tuned-ppd`)**: `/etc/tuned/ppd_base_profile` and `/etc/tuned/ppd.conf`

Even when `tuned-adm profile throughput-performance` was set, `multi-user.target` was active, and `cpupower.service` was disabled, D-Bus system activation files still pointed the Power Profiles API to `tuned-ppd.service`:

- `/usr/share/dbus-1/system-services/org.freedesktop.UPower.PowerProfiles.service` (`SystemdService=tuned-ppd.service`)
- `/usr/share/dbus-1/system-services/net.hadess.PowerProfiles.service` (`SystemdService=tuned-ppd.service`)

Whenever a desktop or portal process queried the Power Profiles D-Bus API, D-Bus started `tuned-ppd.service` on demand. Its `initialize()` path loaded the stale persisted `/etc/tuned/ppd_base_profile` (`balanced`), mapped it to TuneD profile `balanced`, and overwrote TuneD's active profile back to `balanced` — reverting every CPU to `schedutil` and persisting `balanced` into `/etc/tuned/active_profile` for subsequent reboots.

### Final Working Configuration on `dev2` (Applied 2026-07-15)

The durable fix uses `tuned.service` as the single boot-time CPU policy owner, neutralizes and blocks `tuned-ppd`, and adds a late-boot guard (verified active with `performance` across the `2026-12-07` reboot):

1. **Single primary owner (`tuned.service`)**:
   - `tuned.service` is enabled and active with `tuned-adm profile throughput-performance` (which sets `governor=performance`, `energy_perf_bias=performance`, `min_perf_pct=100`, `energy_performance_preference=performance`).
   - `cpupower.service` is kept disabled (`tuned.service` declares a conflict with `cpupower.service`), with `/etc/sysconfig/cpupower` set to:
     ```ini
     CPUPOWER_START_OPTS="frequency-set -g performance"
     CPUPOWER_STOP_OPTS=""
     ```
2. **Neutralize and block `tuned-ppd` (decisive fix)**:
   - Update `/etc/tuned/ppd_base_profile` to `performance`.
   - Update `/etc/tuned/ppd.conf` (`[main]`) to `default=performance`.
   - Disable and mask `tuned-ppd.service` so D-Bus activation cannot reset TuneD back to `balanced`:
     ```bash
     sudo systemctl disable --now tuned-ppd.service
     sudo systemctl mask tuned-ppd.service
     ```
3. **Late boot guard (`force-cpu-performance.service`)**:
   - `/usr/local/sbin/force-cpu-performance` writes `performance` to `/sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_governor` and `energy_performance_preference`, and `100` to `/sys/devices/system/cpu/intel_pstate/min_perf_pct`.
   - `/etc/systemd/system/force-cpu-performance.service` (`Type=oneshot`, `After=tuned.service cpupower.service power-profiles-daemon.service tuned-ppd.service`, `WantedBy=multi-user.target`) is enabled to enforce the policy after boot ordering completes.

## Maintainer Guide: SSOT & How to Change Policy

### What Is the SSOT on `dev2`?

- **Primary policy SSOT**: `tuned.service`, managed through `sudo tuned-adm profile <profile>` (persisted in `/etc/tuned/active_profile`, with `/etc/tuned/profile_mode` set to `manual`).
- **Critical boot-time override to be aware of**: `/etc/systemd/system/force-cpu-performance.service` runs `After=tuned.service ...` on every boot and executes `/usr/local/sbin/force-cpu-performance`, unconditionally writing `scaling_governor=performance`, `energy_performance_preference=performance`, and `intel_pstate/min_perf_pct=100`. **If you switch TuneD to a non-`performance` profile without disabling or removing `force-cpu-performance.service`, the next reboot will silently force `performance` back.**

### Layer Ownership Table

| Component / Path | Role on `dev2` | What Happens If You Change It |
|---|---|---|
| `tuned.service` (`/etc/tuned/active_profile`) | **Active SSOT** (`enabled` / `active`, `throughput-performance`) | Use `sudo tuned-adm profile <profile>` to switch TuneD profiles cleanly. |
| `force-cpu-performance.service` (`/usr/local/sbin/force-cpu-performance`) | **Boot-time hard override** (`enabled` / `active (exited)`) | Must be disabled (`systemctl disable --now force-cpu-performance.service`) or removed before switching to any non-`performance` governor. |
| `tuned-ppd.service` (`/etc/tuned/ppd_base_profile`, `/etc/tuned/ppd.conf`) | **Blocked (`masked`)** | Stays inactive and prevents D-Bus Power Profiles requests from resetting TuneD. Unmask only if re-enabling desktop GNOME/PPD power switching. |
| `cpupower.service` (`/etc/sysconfig/cpupower`) | **Inactive (`disabled`)** | Editing `/etc/sysconfig/cpupower` has no effect while `cpupower.service` is disabled (and `tuned.service` declares a conflict with it). |
| `/etc/default/cpupower` | **Ignored legacy file** | Left over from the `2025-09-11` Debian-style attempt; Rocky Linux 9 never reads it. |

### How to Change Policy by Scenario

- **Scenario A — Switch to another `performance`-governor TuneD profile** (for example `latency-performance` or `hpc-compute`):
  ```bash
  sudo tuned-adm profile latency-performance
  ```
  Nothing else needs to change; `force-cpu-performance.service` stays compatible and `tuned-ppd.service` remains masked.

- **Scenario B — Switch to a non-`performance` TuneD profile on a headless server** (for example `balanced` / `schedutil` or `powersave`):
  1. Disable (and optionally remove) the boot-time `performance` override so reboots do not undo your change:
     ```bash
     sudo systemctl disable --now force-cpu-performance.service
     # Optional full removal:
     # sudo rm -f /etc/systemd/system/force-cpu-performance.service /usr/local/sbin/force-cpu-performance
     # sudo systemctl daemon-reload
     ```
  2. Switch TuneD to the desired profile:
     ```bash
     sudo tuned-adm profile balanced
     ```
  3. Keep `tuned-ppd.service` masked and `cpupower.service` disabled so `tuned.service` remains the single SSOT.

- **Scenario C — Stop using TuneD and manage governor directly via `cpupower.service`**:
  1. Disable/remove `force-cpu-performance.service` (as in Scenario B).
  2. Disable TuneD:
     ```bash
     sudo systemctl disable --now tuned.service
     ```
  3. Edit `/etc/sysconfig/cpupower` with your target governor:
     ```ini
     CPUPOWER_START_OPTS="frequency-set -g <governor>"
     CPUPOWER_STOP_OPTS=""
     ```
  4. Enable and start `cpupower.service`:
     ```bash
     sudo systemctl enable --now cpupower.service
     ```

- **Scenario D — Restore GNOME / desktop Power Profiles (PPD) switching**:
  Follow the [Rollback](#rollback) procedure below.

## Chronology of Earlier Attempts (`RND-2534`)

| Date | Attempt | Why It Failed |
|---|---|---|
| `2025-09-11` | Configured `/etc/default/cpupower` (`governor='performance'`) and ran `systemctl enable cpupower` | Rocky Linux 9's `cpupower.service` reads `/etc/sysconfig/cpupower` (`CPUPOWER_START_OPTS`), not Debian/Ubuntu's `/etc/default/cpupower`. Moreover, `tuned.service` conflicts with `cpupower.service`. |
| `2025-11-19` & `2026-05-12` | Ran `sudo tuned-adm profile throughput-performance` alone | Updated only `/etc/tuned/active_profile`, leaving `/etc/tuned/ppd_base_profile=balanced` untouched. Later `tuned-ppd` D-Bus activation overwrote TuneD back to `balanced`/`schedutil`. |
| `2026-07-06` | Ran `apply-performance-governor-no-reboot.sh` (commit `fd300d4`) | Resolved the `cpupower.service` vs `tuned.service` conflict (`CPUPOWER_STOP_OPTS=""`, `cpupower.service` disabled, `tuned.service` set to `throughput-performance`), but did not update or mask `tuned-ppd`. Logs showed `throughput-performance` applied at `14:09` and reverted to `balanced` by `tuned-ppd` at `16:47` the same day. |
| `2026-07-15` | `tuned-ppd` RCA + masking + boot guard | Updated `ppd_base_profile` / `ppd.conf`, masked `tuned-ppd.service`, and enabled `force-cpu-performance.service`. Persisted across reboots (confirmed `performance` after the `2026-12-07` reboot). |

## Scripts in This Directory (Legacy Reference)

> **Note**: Both shell scripts below are **legacy/historical reference scripts** from the July 2026 investigation, kept for offline fallback. Prefer [cpuperf-tui](https://github.com/vimkim/cpuperf-tui) for ongoing host inspection, verification, and policy changes.

- `collect-cpupower-info.sh`: Collects CPUfreq, TuneD, `cpupower`, kernel, service state, boot ordering, and journal logs. Run before changes, after changes, and after reboot to compare effective governor and service ownership.
- `apply-performance-governor-no-reboot.sh`: The 2026-07-06 no-reboot TuneD handover script. It backs up existing `cpupower` and TuneD state under `/root/cpupower-fix-backup/<timestamp>/`, clears `CPUPOWER_STOP_OPTS`, disables `cpupower.service`, enables `tuned.service` with `throughput-performance`, and creates a local `server-performance` TuneD fallback profile if governors are still not `performance`.
  - **Limitation**: This script alone does not update `/etc/tuned/ppd_base_profile` or `/etc/tuned/ppd.conf`, mask `tuned-ppd.service`, or install `force-cpu-performance.service`. On Rocky 9 hosts with `tuned-ppd`, also apply the `tuned-ppd` masking steps (and optional `force-cpu-performance.service` boot guard) documented above.

### Usage

Collect current state:

```bash
./collect-cpupower-info.sh | tee collected-before.txt
```

Apply the no-reboot TuneD handover script:

```bash
sudo ./apply-performance-governor-no-reboot.sh
```

Neutralize and mask `tuned-ppd.service` (required on hosts where `tuned-ppd` is installed):

```bash
printf 'performance\n' | sudo tee /etc/tuned/ppd_base_profile
sudo sed -i 's/^default=.*/default=performance/' /etc/tuned/ppd.conf
sudo systemctl disable --now tuned-ppd.service
sudo systemctl mask tuned-ppd.service
```

Collect state again after reboot:

```bash
./collect-cpupower-info.sh | tee collected-after-reboot.txt
```

### Notes

- `apply-performance-governor-no-reboot.sh` must run as root and writes backups under `/root/cpupower-fix-backup/<timestamp>/`.
- Both scripts expect a systemd-based host with TuneD and `cpupower` tooling available.
- Generated `collected-*.txt` files are evidence outputs and should not be committed.

## Verification & Rollback

### Verification

```bash
tuned-adm active
tuned-adm verify
cat /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor | sort -u
systemctl is-enabled tuned.service cpupower.service tuned-ppd.service force-cpu-performance.service
```

Expected output on `dev2`:

```text
Current active profile: throughput-performance
Verification succeeded, current system settings match the preset profile.
performance
enabled
disabled
masked
enabled
```

### Rollback

If desktop power-profile switching via GNOME/PPD is ever needed again:

```bash
sudo systemctl unmask tuned-ppd.service
sudo systemctl disable --now force-cpu-performance.service
sudo rm -f /etc/systemd/system/force-cpu-performance.service /usr/local/sbin/force-cpu-performance
sudo systemctl daemon-reload
sudo tuned-adm profile balanced
printf 'balanced\n' | sudo tee /etc/tuned/ppd_base_profile
# Optional: restore /etc/tuned/ppd.conf from /etc/tuned/ppd.conf.bak.<timestamp>
```
