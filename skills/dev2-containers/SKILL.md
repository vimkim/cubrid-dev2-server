---
name: dev2-containers
description: >-
  Manage rootful Podman developer containers on dev2 via ~/gh/cubrid-dev2-server.
  Use when inspecting status, planning or applying containers.yaml entries,
  reconciling cgroup v2 resource limits with update-limits, running
  podman-multiexec.sh, recreating containers safely, or building container images.
---

# dev2-containers

The `dev2` host runs rootful Podman developer containers (`localhost/local/r8-systemd:250708-ubi-init` by default) on the `dev2-net` ipvlan L2 network, managed from `~/gh/cubrid-dev2-server` via `just` and `run_dev_containers.py`.

## Core Invariants

- **Rootful Podman**: `dev2-net` (`ipvlan` L2) requires rootful `sudo podman`. In a TTY, `sudo` prompts; without a TTY, commands run `sudo -n` (run `sudo -v` first in an interactive session or configure noninteractive sudo).
- **UID/GID & Persistent Home**: Container user UID/GID = `11000 + last_octet(ip)` (e.g., `192.168.4.151` -> `11151`), and `vol-<name>` is mounted at `/home` so destroying/recreating a container preserves `/home`.
- **Resource Limits (2026-12-11 OOM Guardrail)**: Defaults are `memory: 64g`, `memory_swap: 64g` (`0` container swap), `pids_limit: 4096`, `cpus: 40` (50% of 80 host CPUs). When `memory` is overridden and `memory_swap` is omitted, `memory_swap` equals `memory`. **`memory_high`, `memory-high`, and `memory_reservation` are strictly forbidden** and rejected by `run_dev_containers.py` because `MemoryHigh` without `systemd-oomd` traps containers in hours-long `reclaim_high` swap thrashing.
- **Parallel Build Guard**: Rocky images set `MAKEFLAGS="-j $(($(nproc)/2))"` to limit OOM risk on shared builds.

## 1. Roster Status, Plan, and Apply

Run from `~/gh/cubrid-dev2-server` (run `just sync` once if `.venv` is missing):

```bash
just status --json
just plan <name...> --json
just apply <name...> --json       # or: just apply --all --json
```

- `status` inspects all configured entries (including `enabled: false`).
- `plan` defaults to enabled entries; `apply` (alias `run-containers`) requires explicit container names or `--all`.
- Disabled entries (`enabled: false`) are skipped by default/`--all` and fail validation if named explicitly to `plan`/`apply`.
- Offline dry-run fixture: `just plan hornetmj1 hornetmj2 hornetmj3 --offline tests/fixtures/inventory.json --json`.
- `apply` creates missing containers and **preserves existing containers** (even with `declaration` or `limits` drift). If post-create user provisioning fails, the container stays and subsequent `apply` calls preserve it; repair the user account manually via `sudo podman exec`.

*Done when* `just status` shows the target container `running` with matching `declaration` and `limits: "match"`.

## 2. Live Resource Limit Reconciliation (`update-limits`)

Reconcile running containers' cgroup limits **without restarting them**:

```bash
just update-limits                         # dry-run preview across enabled entries
just update-limits <name...>               # dry-run subset
just update-limits --apply <name...>       # apply live sudo podman update
just update-limits --apply --all           # apply across all running drifted containers
```

- Skips `missing` and `stopped` containers; leaves compliant running containers untouched.
- Reports `drifted_fields`, `action`, and `reason` in `--json` mode.

*Done when* `just update-limits` reports zero pending updates (`limits: "match"`) for all targeted running containers.

## 3. Recreate a Drifted Container Safely

Because `apply` preserves existing containers:

1. Confirm with the user before removing any running container (check for active processes inside first).
2. Remove the container (the named `/home` volume `vol-<name>` survives):
   ```bash
   sudo podman rm -f <name>
   ```
3. Recreate from `containers.yaml`:
   ```bash
   just apply <name>
   ```

*Done when* the recreated container is `running` with its `/home` data intact and `limits: "match"`.

## 4. Batch Script Execution (`podman-multiexec.sh`)

```bash
./utils/podman-multiexec.sh -f <username_filter> -s <script.sh>        # dry-run (default)
./utils/podman-multiexec.sh -f <username_filter> -s <script.sh> -x     # execute
```

- Always preview in dry-run mode first and include the owner username in `-f`. Never pass broad patterns like `'.*'` or `'*'` with destructive commands.
- Note that `podman-multiexec.sh` redirects `podman cp`/`exec` stderr to `/dev/null`; inspect manually with `sudo podman exec` if a step reports failure without details.

## 5. Image Builds and Repository Checks

- Build default Rocky 8 systemd Podman image: `just build-rocky8-ubi-init` (or `just build` for Docker `local/r8-systemd`).
- Build separate Ubuntu 24 image: `just build-ubuntu24` (runs `sshd -D` without systemd; hardcodes `vimkim`).
- Keep Dockerfile layer-cache structure intact (2 GB multi-layer builds are intentional for fast rebuilds); never publish dev-only credentials (`root:changeme`, `vimkim:password`).
- After editing `containers.yaml`, `run_dev_containers.py`, or `pyproject.toml`, run `just check` (`uv lock --check` + unit tests).

*Done when* `just check` passes with exit code 0.
