set positional-arguments

# List available commands.
default:
    @just --list

# Sync locked Python environment and install bundled skills.
sync:
    uv sync --locked --project "{{justfile_directory()}}"
    "{{justfile_directory()}}/utils/sync-skills.sh"

alias install := sync

# Install bundled dev2 skills into ~/.agents/skills and link for Claude, Codex, and Antigravity.
sync-skills *args:
    "{{justfile_directory()}}/utils/sync-skills.sh" "$@"

# Run unit tests.
test:
    uv run --locked --project "{{justfile_directory()}}" python -m unittest discover -s "{{justfile_directory()}}/tests" -v

# Check uv lockfile and run unit tests.
check:
    uv lock --check --project "{{justfile_directory()}}"
    uv run --locked --project "{{justfile_directory()}}" python -m unittest discover -s "{{justfile_directory()}}/tests" -v

# Inspect configured roster container states.
status *args:
    @uv run --locked --project "{{justfile_directory()}}" python "{{justfile_directory()}}/run_dev_containers.py" status "$@"

# Plan container creation for enabled or selected names.
plan *args:
    @uv run --locked --project "{{justfile_directory()}}" python "{{justfile_directory()}}/run_dev_containers.py" plan "$@"

# Create missing containers for explicit names or --all.
apply *args:
    @uv run --locked --project "{{justfile_directory()}}" python "{{justfile_directory()}}/run_dev_containers.py" apply "$@"

# Preview or apply live resource limits on running containers.
update-limits *args:
    @uv run --locked --project "{{justfile_directory()}}" python "{{justfile_directory()}}/run_dev_containers.py" update-limits "$@"

# Alias for apply.
run-containers *args:
    @uv run --locked --project "{{justfile_directory()}}" python "{{justfile_directory()}}/run_dev_containers.py" apply "$@"

# Build unversioned Rocky 8 Docker image.
build:
    sudo docker build -t local/r8-systemd ./rocky8

# Build default Rocky 8 systemd Podman image.
build-rocky8-ubi-init:
    sudo podman build --format=docker -t local/r8-systemd:250708-ubi-init ./rocky8

# Build standalone Ubuntu 24 Podman image.
build-ubuntu24:
    sudo podman build -t localhost/cubrid-ubuntu24:latest ./ubuntu24/

# Run standalone Ubuntu 24 example container.
run-vk-ubun24:
    sudo podman run -d --name vk-ubun24 --network dev2-net --ip 192.168.4.159 --hostname vk-ubun24 --privileged -v "vol-vk-ubun24:/home" localhost/cubrid-ubuntu24:latest

# Run legacy CentOS 6 example container.
run-centos6-example:
    sudo podman run -d --name chijun0 --network dev2-net --ip 192.168.4.160 --hostname chijun0 --privileged -v vol-chijun0:/home localhost/cubridci:latest tail -f /dev/null
