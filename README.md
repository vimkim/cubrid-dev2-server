# cubrid-dev2-server

Provisioning and host tuning recipes for the CUBRID dev2 team's shared Linux server (`dev2`) and rootful Podman developer containers.
Server-wide operational notes, IP allocations, and incident references are tracked in [RND-2534](http://jira.cubrid.com/browse/RND-2534).

## Repository Guide

| Path | Purpose |
|---|---|
| `podman-network.sh` | Creates the `dev2-net` ipvlan L2 network for Podman |
| `containers.yaml` | Declarative container roster (`name`, `ip`, `user`, `enabled`, optional limit overrides) |
| `run_dev_containers.py` | Roster observation, planning, create-or-preserve, and live limit reconciliation CLI |
| `justfile` | Locked Python (`uv`) recipes for roster ops, tests, and image builds |
| `rocky8/`, `rocky9/`, `rocky9-ubi-init/`, `ubuntu24/` | Container image definitions (default roster image uses `rocky8`) |
| [centos6/README.md](centos6/README.md) | Legacy CentOS 6 container run, SSH, and CUBRID build caveats |
| [cpu-performance/README.md](cpu-performance/README.md) ([한국어](cpu-performance/README.ko.md)) | Host CPU `performance` governor RCA, TuneD/`tuned-ppd` fix, SSOT guide, and scripts |
| [nvme/README.md](nvme/README.md) ([한국어](nvme/README.ko.md)) | NVMe SSD allocation map (`/mnt/nvme/data-1`–`data-8`), usage, and LVM/XFS merge-split runbook |
| [skills/](skills/) | `npx skills`-installable agent skills for dev2 operations |
| `utils/podman-multiexec.sh` | Batch script runner across filtered containers |

## Configure podman network (ipvlan)

You might want to change the `IP_RANGE`.

```bash
./podman-network.sh
```

Network drivers such as `ipvlan` require rootful Podman, so `podman-network.sh` uses `sudo podman`.

## Build container images

```bash
just build
```

or:

```bash
sudo docker build -t local/r8-systemd ./rocky8
```

Both commands build the unversioned Docker image. The roster launcher defaults
to `localhost/local/r8-systemd:250708-ubi-init`. To build that Podman image, run
`just build-rocky8-ubi-init` (or `just build-ubuntu24` for the separate Ubuntu 24 image).

## Run containers

Install [uv](https://docs.astral.sh/uv/) and `just`. Run `just sync` (or `just install`) to create
the project-local Python environment from `uv.lock` and install the bundled
agent skills (`just sync-skills` installs only the skills). The recipes use this
environment without activation or an ambient PyYAML installation.

```bash
just status --json
just plan hornetmj1 hornetmj2 --json
just apply hornetmj1 hornetmj2 --json
just update-limits vimkim1 vimkim2
just update-limits --apply vimkim1 vimkim2
```

Edit `containers.yaml` before planning a roster change. `status` inspects all
configured names by default. `plan` inspects enabled names. Pass exact names
to select a subset.
`apply` requires exact names or `--all`. It observes the selection again before
creating any container. `just run-containers` is an alias for `just apply` and
has the same selection requirement. Use `--config PATH` to select another YAML
roster. Run `just` to list the available recipes.

### Default resource limits and live reconciliation

Every newly created container receives default cgroup v2 resource caps via
`podman run` without needing extra YAML fields:

- `--memory 64g` (`memory: 64g`)
- `--memory-swap 64g` (`memory_swap: 64g`, i.e., `0` container swap so runaway builds fail fast in RAM instead of thrashing shared SATA swap)
- `--pids-limit 4096` (`pids_limit: 4096`)
- `--cpus 40` (`cpus: 40`, 50% of 80 host CPUs)

`MemoryHigh` (`memory_high` / `memory_reservation`) is **explicitly omitted and
rejected** in `containers.yaml`. The 2026-12-11 `dev2` outage showed that a
`MemoryHigh` soft throttle without `systemd-oomd` traps containers in hours-long
`reclaim_high` / swap thrashing without triggering an OOM kill; using a hard
`MemoryMax` (`--memory 64g`) with workload OOM score adjustments lets the kernel
reclaim immediately from runaway build/DB workers.

Optional per-container overrides (`memory`, `memory_swap`, `pids_limit`, `cpus`)
can be set on any entry in `containers.yaml`. When `memory` is overridden and
`memory_swap` is omitted, `memory_swap` defaults to that container's `memory`
value so swap remains `0`.

Existing containers are preserved by `apply`, including uncapped or drifted
containers. To inspect and align limits on running containers **without
restarting them**, use `just update-limits`:

```bash
# Dry-run preview (default): inspects HostConfig and prints sudo podman update commands
just update-limits
just update-limits vimkim1 vimkim2

# Apply non-destructive live updates (requires explicit names or --all)
just update-limits --apply vimkim1 vimkim2
just update-limits --apply --all
```

`update-limits` compares `HostConfig` (`Memory`, `MemorySwap`, `PidsLimit`,
`NanoCpus` / `CpuQuota`) against the desired YAML defaults/overrides, skips
`missing` and `stopped` containers safely, keeps compliant running containers
untouched, and emits or runs `sudo podman update --memory ... --memory-swap ... --pids-limit ... --cpus ... <name>` for running containers with limit drift. Offline preview also works with `--offline`:

```bash
just update-limits hornetmj1 hornetmj2 hornetmj3 hornetmj4 vimkim1 yeunjun1 --offline tests/fixtures/inventory.json
```

Each entry accepts `enabled`, a Boolean that defaults to `true`. To retain a
declaration without allowing creation, set `enabled: false`:

```yaml
  - name: vimkim1
    ip: 192.168.4.151
    user: vimkim
    enabled: false
```

`status` includes disabled entries and marks them as disabled. Default and
`--all` selections for `plan` and `apply` skip them. Naming a disabled entry
explicitly for `plan` or `apply` fails before Podman runs. Set `enabled: true`
to allow creation again. Use Podman to stop or remove an existing container;
`enabled` controls which entries the launcher can create.

Live commands use rootful Podman because the containers use an ipvlan network.
Run `just status`, `just plan`, and `just apply` as your normal user. When
standard input is a terminal, sudo prompts for your password if needed. Sudo
reads the password from the terminal separately from any provisioning script.

Without a terminal on standard input, commands use `sudo -n` and fail if
authentication is required. Configure noninteractive sudo access for unattended
use. To authenticate manually for a terminal session, run:

```bash
sudo -v
just plan
```

An inspection error stops the command. It does not mean that containers are
missing. Preview commands do not create containers or change accounts.

The JSON output has `schema_version`, `operation`, `source`, and sorted
`containers` fields (`update-limits` also includes `mode`: `"dry-run"` or
`"apply"`). Each container row includes its Boolean `enabled` setting,
`desired_limits`, `observed_limits`, and `limits` (`"match"`, `"drift"`, or
`null` for missing containers; `update-limits` rows also include
`drifted_fields`, `action`, and `reason`). States are `missing`, `running`, or
`stopped`.
`declaration` compares the stored `spec-hash` label with the YAML entry. A
matching label does not verify the actual image, mounts, account, or SSH access.
`plan` includes the proposed command arguments and provisioning script. Errors
include an `error` object. A mutation failure also reports completed operations
and the failed creation attempt. If `podman run` fails, the partial report marks
creation as `unknown` because Podman can create a container before it fails to
start. Inspect its state before retrying.

Existing containers are preserved whether running, stopped, matching, or
drifted. If account provisioning fails after creation, the container remains.
A later `apply` preserves it and does not retry account setup. Inspect the
reported failure and repair the account manually.

To exercise the planner without Podman, use the included fixture with its
explicit missing and present observations:

```bash
just plan hornetmj1 hornetmj2 hornetmj3 --offline tests/fixtures/inventory.json --json
```

Offline output is labeled `offline` and does not report live state. A fixture
must include every selected name. Offline apply is not available.

Run `just check` for the lock check and CLI behavior tests. The tests use fake
sudo and Podman executables and do not modify host containers. The
`run-vk-ubun24` and `run-centos6-example` recipes are separate one-off image
examples. They do not use the roster workflow.

## Host CPU Performance Governor

On Rocky Linux 9 (`dev2`), keeping the CPU governor at `performance` across
reboots requires:

- Using `tuned.service` with `throughput-performance` as the single primary policy owner (`cpupower.service` disabled because `tuned.service` conflicts with it).
- Setting `/etc/tuned/ppd_base_profile` and `/etc/tuned/ppd.conf` (`default`) to `performance` and masking `tuned-ppd.service` so D-Bus Power Profiles activation cannot revert TuneD to `balanced`/`schedutil`.
- Running `force-cpu-performance.service` as a late-boot guard.

See [cpu-performance/README.md](cpu-performance/README.md) ([한국어](cpu-performance/README.ko.md)) for the full RCA,
maintainer SSOT guide, chronology of earlier attempts, verification commands, and legacy helper scripts.

For interactive or scripted inspection, verification, and safe mode switching across all 5 CPU policy layers, use [cpuperf-tui](https://github.com/vimkim/cpuperf-tui) (`uv tool install git+https://github.com/vimkim/cpuperf-tui`, then `cpuperf status` / `plan` / `apply` / `tui`).

## NVMe SSD Storage

`dev2` provides 8 dedicated ~465.52 GiB XFS Logical Volumes (`nvme/data-1`–`data-8` on `nvme0n1`) for I/O-heavy builds, tests, and large files ([RND-2534](http://jira.cubrid.com/browse/RND-2534)):

| Mount Path | Owner | Container Prefix | Notes |
|---|---|---|---|
| `/mnt/nvme/data-1` | `hornetmj` | `hornetmj` | |
| `/mnt/nvme/data-2` | `lht1199` | `lht1199` | |
| `/mnt/nvme/data-3` | `youngjun9072` | `youngjun` | |
| `/mnt/nvme/data-4` | `hgryoo` | `hgryoo` | Reserved; currently not using the server |
| `/mnt/nvme/data-5` | `vimkim` | `vimkim` | |
| `/mnt/nvme/data-6` | `yeunjunlee` | `yeunjun` | |
| `/mnt/nvme/data-7` | `H2SU` | `heexoo` | |
| `/mnt/nvme/data-8` | `InChiJun` | `chijun` | |

XFS does **not** support shrinking; merging or splitting volumes requires deleting and recreating LVs after backing up all data. See [nvme/README.md](nvme/README.md) ([한국어](nvme/README.ko.md)) for performance expectations, Podman bind-mount usage, and the full LVM/XFS reallocation procedure.

## Agent Skills (`npx skills`)

Install all `dev2` operational skills from this repository via `npx skills` or
from a local checkout via `just`:

```bash
# Via npx skills (from GitHub)
npx skills add vimkim/cubrid-dev2-server
npx skills add vimkim/cubrid-dev2-server --skill dev2-nvme

# From a local checkout (~/.agents/skills + symlinks for Claude, Codex, Antigravity)
just sync-skills        # skills only (supports --dry-run)
just sync               # locked Python env + skills (alias: just install)
```

| Skill | Purpose |
|---|---|
| [`dev2-nvme`](skills/dev2-nvme/SKILL.md) | NVMe owner lookup (`/mnt/nvme/data-1`–`data-8`), live usage checks, Podman mounts, and LVM/XFS merge/split runbook |
| [`dev2-containers`](skills/dev2-containers/SKILL.md) | Roster `status`/`plan`/`apply`, live `update-limits`, 64G/0-swap policy, `podman-multiexec.sh`, and image builds |
| [`dev2-cpu-governor`](skills/dev2-cpu-governor/SKILL.md) | Rocky 9 CPU `performance` governor 5-layer SSOT verification, `cpuperf-tui`, and policy switching/rollback |
| [`dev2-network`](skills/dev2-network/SKILL.md) | `dev2-net` ipvlan L2 setup, teammate IP/UID bands, `"IP address already in use"` recovery, and CentOS 6 SSH |
| [`dev2-host-triage`](skills/dev2-host-triage/SKILL.md) | Read-only incident diagnosis for slowness, PSI/swap thrashing, OOM, cgroup drift, and disk/NVMe usage by owner |
| [`dev2-member-lifecycle`](skills/dev2-member-lifecycle/SKILL.md) | Teammate onboarding, slot expansion/pausing (`enabled: false`), and safe offboarding checklists |

## Utility Scripts

### podman-multiexec.sh

In order to execute a script in multiple containers that match a specific filter, you can use the `podman-multiexec.sh` utility script.

```bash
Usage: ./utils/podman-multiexec.sh -f <filter> -s <script> [options]

Options:
  -f, --filter <filter>    Filter containers by name pattern
  -s, --script <script>    Shell script to execute
  -v, --verbose           Enable verbose output
  -x, --execute           Actually execute the script (default is dry-run)
  -h, --help              Show this help message

Examples:
  ./utils/podman-multiexec.sh -f vimkim -s abc.sh                    # Dry run (default)
  ./utils/podman-multiexec.sh -f vimkim -s abc.sh --execute          # Actually execute
  ./utils/podman-multiexec.sh -f nginx -s abc.sh -x                  # Actually execute
```

#### Important Warnings

- **Always include your username in the filter** to avoid affecting other users' containers
- The filter supports regular expressions and wildcards due to podman's filtering capabilities
- **DO NOT use broad patterns** like `'.*'` or `'*'` with destructive commands (e.g., `/bin/rm -rf`) as this can damage all matching containers
- Always test with dry-run mode first (default behavior) before using the `-x` flag to execute
- Use caution when executing system-level commands across multiple containers

## Q & A

### Why is the Docker image so large and why are there so many layers (2 GB)?

The Dockerfile is intentionally structured with many layers and a larger final image size **not to optimize for the minimal image size**, but to **optimize for faster iterative development and rebuild times**.

During development, we prioritize **build efficiency** over the final image size. By keeping more layers and structuring the Dockerfile to maximize the use of Docker's layer cache, we can:

- Avoid redoing expensive steps when only a small part of the code or configuration changes
- Reuse previous build artifacts as much as possible
- Speed up feedback cycles and local testing
- Improve CI performance when caching is available

This trade-off is intentional and helps improve developer productivity and iteration speed.

If a smaller image is desired for production deployment, a separate, more optimized Dockerfile (e.g., using multi-stage builds or distroless images) can be used.

### IP address already in use

Once I recreated the ipvlan network, and created a container with the previously used IP address, I got the following error:

```text
IP address already in use ...
```

Solution is the following. Caution: this will stop all podman processes and clear the network cache. Know what you are doing.

```bash
# Restart network namespace
sudo ip netns list  # check for any leftover namespaces
sudo ip netns delete <namespace_name>  # if any exist

# Reload network modules
sudo systemctl restart NetworkManager
sudo systemctl restart systemd-networkd
```

```bash
# Stop all podman processes
sudo pkill -f podman
sudo pkill -f conmon
```

Clear any remaining network cache.

```bash
# Flush route cache
sudo ip route flush cache

# Clear ARP/neighbor cache
sudo ip neigh flush all
```
