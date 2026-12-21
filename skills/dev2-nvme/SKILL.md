---
name: dev2-nvme
description: >-
  Manage dev2 NVMe SSD storage (/mnt/nvme/data-1 to data-8) tracked in RND-2534.
  Use when looking up who owns an NVMe mount or which NVMe belongs to a teammate,
  checking NVMe free space or usage by owner, mounting an NVMe directory into a
  Podman container, or merging and splitting LVM/XFS NVMe volumes.
---

# dev2-nvme

Shared PCIe 4.0 NVMe SSD storage (`nvme0n1`, ~3.6 TiB) on `dev2` is partitioned via LVM (single VG `nvme`, 8 LVs `data-1`..`data-8`, ~465.52 GiB each, XFS, UUID-mounted in `/etc/fstab` with `defaults,nofail,x-systemd.device-timeout=10s`) for builds, tests, and large-file I/O workloads ([RND-2534](http://jira.cubrid.com/browse/RND-2534)).

Reference spec ceiling: PCIe 4.0 NVMe sequential read up to **7,450 MB/s** (Samsung 990 PRO) vs SATA SSD up to **560 MB/s** (Samsung 870 EVO), up to ~13x difference. Actual throughput depends on SSD model, workload, concurrency, and server configuration.

## Owner Lookup Table

| Mount Path | LVM Device (`VG/LV`) | Owner | Container User Prefix (`containers.yaml`) | Notes |
|---|---|---|---|---|
| `/mnt/nvme/data-1` | `/dev/mapper/nvme-data--1` (`nvme/data-1`) | `hornetmj` | `hornetmj` (`hornetmj1`–`hornetmj5`) | |
| `/mnt/nvme/data-2` | `/dev/mapper/nvme-data--2` (`nvme/data-2`) | `lht1199` | `lht1199` (`lht1199-1`–`lht1199-2`) | |
| `/mnt/nvme/data-3` | `/dev/mapper/nvme-data--3` (`nvme/data-3`) | `youngjun9072` | `youngjun` (`youngjun1`–`youngjun6`) | |
| `/mnt/nvme/data-4` | `/dev/mapper/nvme-data--4` (`nvme/data-4`) | `hgryoo` | `hgryoo` (`hgryoo1`–`hgryoo2`) | Reserved; currently not using the server |
| `/mnt/nvme/data-5` | `/dev/mapper/nvme-data--5` (`nvme/data-5`) | `vimkim` | `vimkim` (`vimkim1`–`vimkim2`) | |
| `/mnt/nvme/data-6` | `/dev/mapper/nvme-data--6` (`nvme/data-6`) | `yeunjunlee` | `yeunjun` (`yeunjun1`–`yeunjun2`) | |
| `/mnt/nvme/data-7` | `/dev/mapper/nvme-data--7` (`nvme/data-7`) | `H2SU` | `heexoo` (`heexoo1`–`heexoo4`) | |
| `/mnt/nvme/data-8` | `/dev/mapper/nvme-data--8` (`nvme/data-8`) | `InChiJun` | `chijun` (`chijun1`–`chijun4`) | |

Keep `hgryoo`'s `/mnt/nvme/data-4` reserved unless explicitly reassigned with owner approval.

## 1. Owner Lookup and Live Usage Check

When asked who owns `/mnt/nvme/data-N`, which NVMe belongs to `<user>`, or how full NVMe is:

1. Resolve the mount path or owner directly from the table above (match either the NVMe owner name such as `H2SU`/`InChiJun`/`yeunjunlee`/`youngjun9072` or the `containers.yaml` user prefix such as `heexoo`/`chijun`/`yeunjun`/`youngjun`).
2. Run live capacity and mount verification on `dev2`:
   ```bash
   df -h /mnt/nvme/data-*
   lsblk -o NAME,SIZE,FSTYPE,MOUNTPOINT /dev/nvme0n1
   ```
3. Present a single joined table showing Mount Path, Owner, Container Prefix, Size, Used, Avail, and Use%. If diagnosing a space spike on a mount with multiple user subdirectories (e.g., `ls -la /mnt/nvme/data-N`), check top-level directory ownership before attributing usage.

*Done when* every requested mount or owner is identified and live `df` numbers match what you report.

## 2. Direct Host Use and Podman Container Volume Mount

Teammates use their assigned `/mnt/nvme/data-N` directly on the `dev2` host or bind-mounted into a Podman container:

```bash
# Example bind-mount flag when launching a rootful Podman container
-v /mnt/nvme/data-N:/nvme
```

- **Permissions and UID/GID**: Initial `/mnt/nvme/data-*` directories were created with `0777` public access. Roster containers run with UID/GID `11000 + last_octet(ip)`. If an owner restricts permissions on their mount (such as `0700` on `data-5`), align host/container directory ownership or create a per-container subdirectory owned by `11000 + last_octet(ip)`.
- **Roster caveat**: `~/gh/cubrid-dev2-server/run_dev_containers.py` mounts only `vol-<name>:/home` by default (`-v` is not currently a YAML field in `containers.yaml`). For custom NVMe-backed containers or one-off mounts, use an explicit `sudo podman run ... -v /mnt/nvme/data-N:<target>` command or ask the server maintainer (`vimkim`) before changing shared roster scripts.

*Done when* the container or host user can read and write inside the target `/mnt/nvme/data-N` path with expected ownership.

## 3. Merging and Splitting LVM/XFS Volumes (RND-2534)

If ~465.52 GiB is insufficient:

1. **Consent**: Obtain explicit agreement from the other mount's owner before touching either volume.
2. **Pre-check active consumers**: Confirm nothing is open on A or B (`lsof +f -- /mnt/nvme/data-A /mnt/nvme/data-B`, `sudo podman ps -q | xargs -r sudo podman inspect --format '{{.Name}} {{range .Mounts}}{{.Source}} {{end}}'`).
3. **Mandatory backup**: Back up all required data from both A and B to safe storage, and verify the backup before running any LVM or `mkfs` command.
4. **Why delete-and-recreate**: Shrinking in-use volumes is unsafe, and **XFS does not support shrinking** (Red Hat LVM guidance). Never attempt to shrink an XFS logical volume.
5. **Merge (A + B -> C)**: With explicit user confirmation after backup verification, unmount A and B, remove LVs `nvme/data-A` and `nvme/data-B`, create combined LV `C` in VG `nvme`, format with `mkfs.xfs`, and update `/etc/fstab` UUID entries (`defaults,nofail,x-systemd.device-timeout=10s`).
6. **Split back (C -> A + B)**: When work completes, **back up all data on C first**, verify the backup, unmount and delete LV `C`, recreate LVs A and B (`mkfs.xfs`), restore `/etc/fstab` UUIDs, restore data, and verify `mount -a` and `df -h /mnt/nvme/data-*`.

*Done when* requested mounts are online in `df -h`, `/etc/fstab` UUIDs match `blkid`, and backups are verified prior to every destructive step.
