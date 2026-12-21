# cubrid-dev2-server

Provisioning scripts for the **CUBRID dev2 team's** shared Linux host. Each developer
gets one or more long-lived **rootful podman** containers (Rocky 8 / Rocky 9 / Ubuntu 24)
that look and feel like real LAN machines: stable IPs, SSH, sudo, and a persistent
`/home` volume.

This repo is **not** CUBRID source — it is the infra recipe that lets each developer
build and test CUBRID inside an isolated, reproducible container.

---

## Mental model

```
host  ──┬── ipvlan L2 ──┬── vimkim1   192.168.4.151   (rocky8 + systemd + sshd)
        │  (dev2-net)   ├── vimkim2   192.168.4.152
        │               ├── hornetmj1 192.168.4.101
        │               └── ... (one per developer slot, see containers.yaml)
        │
        └── volumes: vol-<name> mounted at /home (survives container recreate)
```

- One container = one developer slot. IP and UID/GID are **derived from the YAML spec**, not from the host user.
- UID/GID scheme: `11000 + last_octet(ip)` — so `192.168.4.151` → UID/GID `11151`. Keeps file ownership stable across recreations and avoids host-UID collisions on shared mounts.
- `/home` is a named podman volume (`vol-<container>`), so destroying and recreating a container preserves the user's work.

---

## Core workflow

```bash
# 1. Create the shared L2 network (one-time, per host reboot if it was destroyed)
./podman-network.sh                 # creates ipvlan L2 network 'dev2-net'

# 2. Build the default roster image
just build-rocky8-ubi-init          # rocky8 + systemd, versioned Podman image
# or
just build-ubuntu24                 # separate Ubuntu example image

# 3. Inspect, preview, apply, and reconcile limits on an explicit roster selection
just status vimkim1
just plan vimkim1
just apply vimkim1
just update-limits vimkim1            # dry-run preview of live podman update
just update-limits --apply vimkim1    # apply live limits without container restart
```

The [README](README.md#run-containers) documents the command options, default
resource limits (`--memory 64g --memory-swap 64g --pids-limit 4096 --cpus 40`,
explicitly **no `MemoryHigh`** to avoid `reclaim_high` thrashing), YAML
overrides, locked Python environment, offline fixtures, and JSON output.
`just run-containers` is an alias for `just apply`.

The launcher creates missing containers and preserves every existing container.
Declaration drift compares the stored `spec-hash` label with the raw YAML
entry, while runtime resource drift compares `HostConfig` limits against the
declared defaults/overrides (`limits: match|drift`). It does not verify image
contents, mounts, account readiness, or SSH access. If provisioning fails after
creation, repair the account manually. A retry preserves the container.

---

## Why rootful `sudo podman` (the load-bearing decision)

- `--driver ipvlan --mode l2` requires the kernel `ipvlan` module and CAP_NET_ADMIN, which **rootless podman cannot give us**. So every `podman` call is `sudo podman`.
- The benefit is that each container gets a routable IP on the host's LAN — other dev2 hosts and CI can reach it like a normal machine. No port-forward gymnastics.
- Trade-off: containers run **privileged** (needed for systemd inside) and root inside the container is real root on shared resources. Treat the host as a trusted LAN-only box.

---

## File map

| Path                       | Purpose                                                                       |
| -------------------------- | ----------------------------------------------------------------------------- |
| `AGENTS.md`                | Concise agent workflow guidance for roster, checks, and reference docs        |
| `podman-network.sh`        | Creates the `dev2-net` ipvlan L2 network (idempotent; reads `DEV/SUBNET/GW`)  |
| `containers.yaml`          | Declarative roster: name → ip → user (+ optional resource limit overrides)   |
| `run_dev_containers.py`    | Roster observation, plan, create-or-preserve, and live `update-limits` CLI    |
| `justfile`                 | Locked roster commands, verification, image builds, and one-off examples      |
| `tests/`                   | CLI tests and offline inventory fixtures (`tests/fixtures/inventory.json`)    |
| `rocky8/Dockerfile`        | Rocky 8.10 + systemd + sshd + dev tools (`@Development Tools`, cmake, ninja, jdk8, systemtap, ncurses) |
| `rocky9/Dockerfile`        | Rocky 9.6 equivalent (uses `crb` repo where rocky8 used `powertools`)         |
| `rocky9-ubi-init/Containerfile` | Minimal UBI 9 `ubi-init` + `httpd` test container definition             |
| `ubuntu24/Dockerfile`      | **Non-systemd** Ubuntu 24 image — runs `sshd -D` via ENTRYPOINT; hardcodes user `vimkim` |
| `centos6/README.md`        | Legacy CentOS 6 one-off run, manual `sshd`, and CUBRID build caveats          |
| `cpu-performance/`         | Host CPU `performance` governor RCA (`README.md`) and TuneD/cpupower scripts  |
| `nvme/`                    | NVMe SSD allocation map (`/mnt/nvme/data-1`–`data-8`) and LVM/XFS runbook     |
| `skills/`                  | `npx skills`-installable dev2 operational skills (`dev2-*`)                   |
| `utils/sync-skills.sh`     | Installs `skills/` into `~/.agents/skills` and links Claude/Codex/Antigravity |
| `utils/podman-multiexec.sh`| Copy & run a shell script across containers matching a name filter            |
| `README.md`                | Human-facing setup notes + troubleshooting (IP-in-use, image-size FAQ)        |

---

## Image design conventions

- **Build cache over image size.** The Dockerfiles deliberately use many small `RUN` layers so that editing one package list doesn't reinstall the world. Final image ≈ 2 GB; that is intentional. Do not "optimize" with multi-stage / squashing unless you also retire the daily-rebuild workflow.
- **Default credentials are dev-only.** Rocky images: `root:changeme`. Ubuntu24: `vimkim:password` + NOPASSWD sudo, `PermitRootLogin no`. These are **safe only on a trusted LAN host** — never publish these images.
- **Rocky vs Ubuntu divergence is real.** Rocky containers boot `systemd` (and `sshd` is enabled via `systemctl`). Ubuntu24 container has no systemd and starts `sshd` directly. The roster provisioner uses `podman exec` after creation. The Ubuntu and CentOS example recipes remain separate from that workflow.
- **`MAKEFLAGS="-j $(($(nproc)/2))"`** is set in the Rocky images so naive `make` invocations don't OOM the shared host. Keep this in mind before "fixing" it.

---

## Known sharp edges (verify before relying on them)

- `run_dev_containers.py` supports an optional per-entry `image:` field, but none of the current entries in `containers.yaml` set it, so all roster containers — including `pgsql*` / `mysql*` — currently default to `localhost/local/r8-systemd:250708-ubi-init`. The "pgsql/mysql" naming is aspirational; the images are still Rocky 8.
- `podman-network.sh`'s header comment says the default `IP_RANGE` is `192.168.4.100/25`, but the code default is `/24`. Trust the code.
- `podman-multiexec.sh` redirects exec stderr to `/dev/null`, hiding *why* a remote script failed. Strip the `2>/dev/null` when debugging.

---

## Operational quick reference

```bash
# Enter a container as its dev user
sudo podman exec -it --user vimkim vimkim1 bash

# Run the same script in every container matching a name filter (dry-run by default)
./utils/podman-multiexec.sh -f vimkim -s setup.sh          # preview
./utils/podman-multiexec.sh -f vimkim -s setup.sh -x       # execute
# ⚠ ALWAYS include your username in -f. Never use '.*' with destructive scripts.

# Tear down + recreate a single container (preserves /home via vol-<name>)
sudo podman rm -f vimkim1
just apply vimkim1

# Reconcile resource limits on running containers without restarting them
just update-limits vimkim1 vimkim2           # dry-run preview
just update-limits --apply vimkim1 vimkim2   # apply live podman update

# Recover from "IP address already in use" after a network recreate
# (see README.md — involves stopping podman/conmon and flushing route + neigh caches)
```

---

## When working in this repo

- **Default to declarative changes.** If you need a new container, add it to `containers.yaml`, preview it with `just plan <name>`, and apply that name with `just apply <name>`.
- **Preserve containers with declaration drift.** If a spec change must be applied, document it, remove the affected container, and apply that name. The named `/home` volume survives.
- **Never `git add` accidental root-owned artifacts, `collected-*.txt` evidence outputs, or any `*.tar` / `*.img` build outputs.** This repo is configuration, not artifacts.
- **Don't add multi-stage or distroless images** without retiring the layer-cache rebuild workflow first — see the README FAQ.
- **Commit style follows conventional-commits**: `feat(<scope>):`, `fix(<scope>):`, `docs(<scope>):`, `refactor(<scope>):`, `clean(<scope>):`. Match it.
