# Agent guidance

Use `just status`, `just plan`, `just apply`, and `just update-limits` for the
container roster. Pass exact names to `just apply`, or pass `--all` for the
whole roster. `just update-limits` runs in dry-run preview mode by default and
reconciles running containers' resource limits without restarting them when
passed `--apply` with exact names or `--all`. Review the plan before applying
changes. Existing containers are preserved, including stopped and drifted
containers.

Use `just sync` (alias `just install`) for the locked Python environment and
bundled agent skills, `just sync-skills` to install only the bundled skills, and
`just check` to run the lock and CLI tests. The [README](README.md#run-containers) documents offline
fixtures, JSON output, sudo access, and partial provisioning failures. The
Ubuntu and CentOS example recipes are separate from the roster workflow.

See [cpu-performance/README.md](cpu-performance/README.md) ([한국어](cpu-performance/README.ko.md)) for the host CPU
`performance` governor configuration, SSOT guide, and RCA,
[nvme/README.md](nvme/README.md) ([한국어](nvme/README.ko.md)) for the NVMe SSD
allocation table (`/mnt/nvme/data-1`–`data-8`) and LVM/XFS reallocation runbook,
[centos6/README.md](centos6/README.md) for legacy CentOS 6 container notes, and
[skills/](skills/) for `npx skills`-installable server management skills. Keep
the NVMe and IP-band tables in `nvme/` and `skills/` in sync whenever
allocations change.
