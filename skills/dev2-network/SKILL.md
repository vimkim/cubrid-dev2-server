---
name: dev2-network
description: >-
  Manage dev2 ipvlan L2 networking (dev2-net), teammate IP and UID/GID bands,
  "IP address already in use" recovery, and container SSH troubleshooting
  including legacy CentOS 6. Use when setting up dev2-net, looking up a
  teammate's IP/UID range, diagnosing IP collisions, or fixing container SSH.
---

# dev2-network

`dev2` containers share the host's physical LAN through a rootful Podman `ipvlan` L2 network (`dev2-net`), giving each container a directly reachable IP without port forwarding.

## 1. `dev2-net` Setup

Run `~/gh/cubrid-dev2-server/podman-network.sh` (idempotent; skips creation if `dev2-net` already exists):

```bash
cd ~/gh/cubrid-dev2-server && ./podman-network.sh
```

- Uses `sudo podman network create --driver ipvlan --opt parent="$DEV" --opt mode=l2` with auto-detected `DEV`, `SUBNET`, and `GW`.
- Code default for `IP_RANGE` is `192.168.4.100/24` (note: the header comment says `/25`, while the executable default is `/24`).

## 2. Teammate IP & UID/GID Band Lookup

Every roster container derives `UID = GID = 11000 + last_octet(ip)`. Always verify current live entries in `~/gh/cubrid-dev2-server/containers.yaml` before allocating a new IP.

| User (`containers.yaml`) | IP Range (`192.168.4.X`) | Derived UID/GID Range | Declared Slots / Notes |
|---|---|---|---|
| `hornetmj` | `.101`–`.105` | `11101`–`11105` | `hornetmj1`–`hornetmj5` |
| `hgryoo` | `.111`–`.112` | `11111`–`11112` | `hgryoo1`–`hgryoo2` |
| `youngjun` | `.121`–`.126` | `11121`–`11126` | `youngjun1`–`youngjun6` |
| `yeunjun` | `.131`–`.132` | `11131`–`11132` | `yeunjun1`–`yeunjun2` |
| `heexoo` | `.141`–`.144` | `11141`–`11144` | `heexoo1`–`heexoo4` |
| `vimkim` | `.151`–`.152` (`.159` one-off) | `11151`–`11152` (`11159`) | `vimkim1`–`vimkim2`; `.159` is `vk-ubun24` |
| `chijun` | `.161`–`.164` (`.160` one-off) | `11161`–`11164` (`11160`) | `chijun1`–`chijun4`; `.160` is `chijun0` (CentOS 6) |
| `lht1199` | `.181`–`.182` | `11181`–`11182` | `lht1199-1`–`lht1199-2` |
| `pgsql` / `mysql` | `.201`–`.202` / `.203`–`.204` | `11201`–`11204` | `pgsql1`–`2`, `mysql1`–`2` |

(Note: `.170`–`.179` and `.190`–`.199` are currently unused in `containers.yaml`.)

## 3. Diagnose and Recover `"IP address already in use"`

Run read-only diagnostics first:

```bash
sudo podman network inspect dev2-net
sudo podman ps -a --format 'table {{.Names}}\t{{.Status}}\t{{.Networks}}'
sudo ip netns list
ip neigh show | grep 192.168.4.
```

If an IP remains stuck after recreating `dev2-net` or a crashed container:

> **High blast-radius guardrail**: Stopping Podman/conmon processes affects **all running team containers** on `dev2`. Obtain explicit user confirmation before restarting network services or stopping `podman`/`conmon`, and verify exact PIDs with `ps -o pid,ppid,user,lstart,args -p <pid>` rather than running blind pattern kills.

1. Remove any orphaned network namespace reported by `sudo ip netns list`: `sudo ip netns delete <namespace_name>`.
2. With explicit confirmation, stop stale `podman`/`conmon` PIDs verified via `ps`, reload network services (`sudo systemctl restart NetworkManager systemd-networkd`), and flush caches:
   ```bash
   sudo ip route flush cache
   sudo ip neigh flush all
   ```
3. Verify `dev2-net` exists (`~/gh/cubrid-dev2-server/podman-network.sh`) and restart affected containers.

## 4. Container SSH and Legacy CentOS 6

- **Rocky 8/9 containers**: Run systemd and enable `sshd` automatically; default roster account password is `changeme`.
- **Ubuntu 24 (`ubuntu24/Dockerfile`)**: Non-systemd container running `/usr/sbin/sshd -D` as entrypoint (`PermitRootLogin no`, user `vimkim`).
- **Legacy CentOS 6 (`centos6/README.md`)**:
  - Client SSH requires legacy algorithms: `ssh -oHostKeyAlgorithms=+ssh-rsa,ssh-dss <user>@<ip>`.
  - Inside non-systemd CentOS 6, generate RSA/DSA host keys and start `/usr/sbin/sshd` manually.
  - `./build.sh dist` stamping `0000`: add `export PATH=/opt/rh/sclo-git212/root/usr/bin:$PATH` so `git` uses `2.12.2` instead of `1.7.1`.
  - Building CUBRID `< 11.3`: CMake `3.2x` breaks CPack RPM; downgrade CMake, use a dedicated `10.2`–`11.3` container, or skip RPM CPack.

*Done when* the target IP is conflict-free in `dev2-net` and SSH/reachability to the container succeeds.
