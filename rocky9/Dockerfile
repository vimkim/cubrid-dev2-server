# ──────────────────────────────────────────────────────────────
# Rocky 9.6 + systemd + OpenSSH + basic dev tooling
# ──────────────────────────────────────────────────────────────
FROM quay.io/rockylinux:9

# Let systemd know it is running in a container
ENV container docker

# -----------------------------------------------------------------------------
# Ensure full systemd is available – the minimal Rocky image may omit it
# -----------------------------------------------------------------------------
RUN [ -f /usr/sbin/init ] || dnf -y install systemd

# -----------------------------------------------------------------------------
# Trim default systemd units that are not useful inside a container
# -----------------------------------------------------------------------------
RUN (cd /lib/systemd/system/sysinit.target.wants; \
        for i in *; do [ "$i" = systemd-tmpfiles-setup.service ] || rm -f "$i"; done) && \
    rm -f /lib/systemd/system/multi-user.target.wants/* \
          /etc/systemd/system/*.wants/* \
          /lib/systemd/system/local-fs.target.wants/* \
          /lib/systemd/system/sockets.target.wants/*udev* \
          /lib/systemd/system/sockets.target.wants/*initctl* \
          /lib/systemd/system/basic.target.wants/* \
          /lib/systemd/system/anaconda.target.wants/*

# -----------------------------------------------------------------------------
# Base OS refresh + enable EPEL
# -----------------------------------------------------------------------------
RUN dnf -y update && dnf -y install epel-release

# -----------------------------------------------------------------------------
# Core packages: OpenSSH, sudo and common development tools
# -----------------------------------------------------------------------------
RUN dnf -y install \
        openssh-server sudo which git vim-enhanced less \
        @"Development Tools" \
        htop \
        xclip \
        cmake \
        systemtap-devel \
        systemtap-sdt-devel \
        ncurses-devel \
        java-1.8.0-openjdk-devel \
        perl \
        util-linux-user

# -----------------------------------------------------------------------------
# CRB (Code Ready Builder) repo replaced the old "powertools"; enable it for
# static C++ libs & Ninja.
# -----------------------------------------------------------------------------
RUN dnf -y --enablerepo=crb install libstdc++-static ninja-build

# Clean RPM cache to keep the image small
RUN dnf clean all

# -----------------------------------------------------------------------------
# Security: set a (change‑me) root password
# -----------------------------------------------------------------------------
RUN echo 'root:changeme' | chpasswd

# -----------------------------------------------------------------------------
# Prepare OpenSSH server
# -----------------------------------------------------------------------------
RUN mkdir -p /var/run/sshd && \
    ssh-keygen -A

# Enable SSHD within the systemd namespace
RUN systemctl enable sshd

# Remove the nologin file that blocks log‑ins when the image boots quickly
RUN rm -f /run/nologin

# Preferred editor inside the container
ENV EDITOR=vim

# Parallel make: job slots = half the available CPU cores
ENV MAKEFLAGS="-j $(($(nproc)/2))"

# Expose systemd cgroup FS and SSH port
VOLUME ["/sys/fs/cgroup"]
EXPOSE 22

# Boot systemd by default
CMD ["/usr/sbin/init"]
