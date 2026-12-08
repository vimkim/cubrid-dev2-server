# CentOS 6 Legacy Container

One-off example recipe for running a legacy CentOS 6 (`localhost/cubridci:latest`) container outside the `containers.yaml` roster workflow.

## Run container

From the repository root, run `just run-centos6-example`, or invoke Podman directly:

```bash
sudo podman run -d --name chijun0 --network dev2-net --ip 192.168.4.160 --hostname chijun0 --privileged -v vol-chijun0:/home localhost/cubridci:latest tail -f /dev/null
```

## Set up sshd

```bash
yum install -y openssh-server
sudo ssh-keygen -t rsa -f /etc/ssh/ssh_host_rsa_key -N ''
sudo ssh-keygen -t dsa -f /etc/ssh/ssh_host_dsa_key -N ''
/usr/sbin/sshd # for non-systemd containers, you need to run sshd manually
```

## SSH connection

```bash
ssh -oHostKeyAlgorithms=+ssh-rsa,ssh-dss hornetmj@192.168.4.100
```

CentOS 6 is EOL, so OpenSSH clients require `-oHostKeyAlgorithms=+ssh-rsa,ssh-dss` to connect.

## Known CUBRID build caveats

- **`./build.sh dist` stamps `0000` in the `tar.gz` filename**: the default `/usr/bin/git` (`1.7.1`) is too old. Add `export PATH=/opt/rh/sclo-git212/root/usr/bin:$PATH` to `.bashrc` so `git` resolves to `2.12.2`.
- **Building CUBRID `< 11.3` fails CPack RPM**: CMake `3.2x` is incompatible with older CPack RPM syntax. Downgrade CMake, use a dedicated `10.2`–`11.3` build container (see `cubrid/cubridci` branches), or remove RPM CPack from `build.sh`.
