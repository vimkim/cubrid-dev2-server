---
name: dev2-member-lifecycle
description: >-
  Onboard new dev2 teammates, add or disable Podman developer slots, and safely
  offboard departing or inactive teammates. Use when allocating IP/UID bands in
  containers.yaml, provisioning new developer containers, retiring old slots
  without losing data, or updating NVMe/RND-2534 ownership records.
---

# dev2-member-lifecycle

Standard lifecycle checklists for adding, pausing, and retiring developer slots in `~/gh/cubrid-dev2-server` ([RND-2534](http://jira.cubrid.com/browse/RND-2534)).

## 1. Onboard a New Teammate

1. **Pick a free IP/UID band** in `~/gh/cubrid-dev2-server/containers.yaml` (convention: 10-IP block per user under `192.168.4.100/24`; currently `.170`–`.179` and `.190`–`.199` are free). UID/GID will be `11000 + last_octet(ip)`.
2. **Declare slots in `containers.yaml`** (work in a branch/worktree if making repo changes):
   - Add `name`, `ip`, and `user` entries; rely on default limits (`64g` / `64g` 0-swap / `4096` pids / `40` cpus) unless an explicit override is needed.
   - Never add `memory_high`, `memory-high`, or `memory_reservation`.
3. **Preview and apply**:
   ```bash
   cd ~/gh/cubrid-dev2-server
   just plan <new_names...> --json
   just apply <new_names...> --json
   just check
   ```
4. **Verify access**: Confirm `sshd` is reachable at the assigned IP and `wheel` sudo works (`changeme` default password — remind the teammate to change their password).
5. **Review NVMe allocation**: Check whether an NVMe slot (`/mnt/nvme/data-1`..`data-8`) should be assigned or shared. Do **not** reassign `hgryoo`'s reserved `/mnt/nvme/data-4` without explicit approval. If NVMe ownership changes, update `nvme/README.md`, `nvme/README.ko.md`, `skills/dev2-nvme/SKILL.md`, and `skills/dev2-host-triage/SKILL.md`.
6. Remind the user to record the new IP/container/NVMe allocation in [RND-2534](http://jira.cubrid.com/browse/RND-2534).

*Done when* `just status` shows the new slots `running` with `limits: "match"`, `just check` passes, and SSH login works.

## 2. Add or Pause Slots (`enabled: false`)

- **Add slots**: Append `<user><N>` in the teammate's existing IP band in `containers.yaml`, then run `just plan` -> `just apply` -> `just check`.
- **Pause creation without deleting history**: Set `enabled: false` on the entry in `containers.yaml` so `plan --all` / `apply --all` skip it while `status` still reports it.

## 3. Offboard a Departing or Inactive Teammate

Follow the `yahong` offboarding precedent (`8e297ed`):

1. **Backup and handover first**: Confirm with the user whether `/home` (`vol-<name>`) or `/mnt/nvme/data-N` contains anything to archive before touching containers or volumes.
2. **Stop and remove containers** (only after user confirmation):
   ```bash
   sudo podman stop <name...>
   sudo podman rm <name...>
   ```
3. **Volumes and NVMe data**: Only remove `vol-<name>` (`sudo podman volume rm vol-<name>`) or clean `/mnt/nvme/data-N` after explicit confirmation that backups are complete.
4. **Remove entries from `containers.yaml`**: Delete the retired entries so `run_dev_containers.py` cannot recreate them on a future `just apply --all`, then run `just check`.
5. **Update NVMe records**: If an NVMe slot is freed or reassigned, update `nvme/README*.md`, `skills/dev2-nvme/SKILL.md`, and `skills/dev2-host-triage/SKILL.md`, and remind the user to update [RND-2534](http://jira.cubrid.com/browse/RND-2534).

*Done when* retired entries are removed from `containers.yaml`, `just check` passes, and remaining volumes/NVMe state matches user confirmation.
