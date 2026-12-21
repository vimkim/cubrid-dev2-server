# NVMe SSD Storage Allocation (`dev2`)

Languages: **English** | [한국어](README.ko.md)

Dedicated NVMe SSD storage is provisioned on `dev2` for builds, tests, and large-file workloads where SATA SSD disk I/O is a bottleneck ([RND-2534](http://jira.cubrid.com/browse/RND-2534)).

## Performance Expectations

By reference manufacturer specs, PCIe 4.0 NVMe SSD sequential read reaches up to **7,450 MB/s**, compared to up to **560 MB/s** on SATA SSD — up to roughly **13x** difference. Actual throughput and latency depend on the SSD model, workload pattern, concurrent usage across neighbors, and server configuration.

## Allocation Table

Each slot is provisioned at approximately **465.52 GiB** on physical device `nvme0n1` (~3.6 TiB), managed as Logical Volumes inside a single Volume Group (`nvme`), formatted with **XFS**, and mounted by UUID in `/etc/fstab` with `defaults,nofail,x-systemd.device-timeout=10s`. All mounts were initially configured for public access (`0777`, though individual owners may tighten directory permissions).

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

> **Note on `hgryoo` (`/mnt/nvme/data-4`)**: Although `hgryoo` is currently understood not to be actively using the server, `/mnt/nvme/data-4` remains reserved in case it is needed later. Obtain explicit approval before borrowing or reassigning it.

## How to Use

Use your assigned space freely in either of two ways:

1. **Mount into a new Podman container**: Bind-mount your host NVMe path into a folder inside your container:
   ```bash
   -v /mnt/nvme/data-N:/nvme
   ```
   Remember that roster containers derive their UID/GID from `11000 + last_octet(ip)`. Initial mount points are `0777` so container users can write directly; if you restrict host directory permissions (e.g., `chmod 700` like `data-5`), match ownership to the host or container UID (`11000 + last_octet(ip)`) as needed.
2. **Use directly on the `dev2` host**: SSH into `dev2` and read/write under `/mnt/nvme/data-N`.

If you want to create a new Podman container with an NVMe mount and are unsure about the configuration, ask the server maintainer (`vimkim`).

## Requesting More Space & LVM/XFS Reallocation Procedure

Needing more than the ~465.52 GiB baseline allocation should be rare. If you need extra space:

1. Obtain agreement from the other mount's owner first.
2. **Back up all required data** in both mounts A and B before any volume adjustment.
3. Reallocate via delete-and-recreate rather than shrinking:
   - Unmount and delete Logical Volumes **A** and **B**.
   - Create a new combined Logical Volume **C** spanning the sum of both spaces, format it with XFS (`mkfs.xfs`), and update `/etc/fstab` UUIDs.
   - When the temporary workload finishes, **back up all data on C**, unmount and delete **C**, and recreate **A** and **B** (plus restore `/etc/fstab` UUIDs).

### Why LVM/XFS Uses Delete-and-Recreate Instead of Shrinking

The NVMe SSD uses a single LVM Volume Group (`nvme`) divided into Logical Volumes (`data-1`..`data-8`), each formatted as **XFS**:

- Shrinking an in-use volume is generally risky to handle safely.
- **XFS does not support shrinking.**

Because neither merging nor splitting back can shrink an existing XFS volume in place, **mandatory backups of all required data must be taken both before merging (A + B → C) and before splitting back (C → A + B)**.

## Quick Host Verification Commands

```bash
df -h /mnt/nvme/data-*
lsblk -o NAME,SIZE,FSTYPE,MOUNTPOINT /dev/nvme0n1
grep nvme /etc/fstab
```

## References

- [RND-2534](http://jira.cubrid.com/browse/RND-2534) — Dev2 Team Server Status & Operational Notes
- Samsung 990 PRO NVMe SSD Specification — sequential read up to 7,450 MB/s
- Samsung 870 EVO SATA SSD Specification — sequential read up to 560 MB/s
- Red Hat LVM Documentation — LV and filesystem extend/reduce considerations
