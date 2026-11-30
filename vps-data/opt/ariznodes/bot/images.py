"""Operating system catalog. `image` is the LXD image reference. Shown as `key` to users."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class OS:
    key: str      # what users see and type, e.g. ubuntu:22.04
    image: str    # LXD reference
    label: str    # select-menu label
    family: str   # debian / rhel / alpine / arch / suse / kali
    emoji: str = "🐧"


CATALOG: list[OS] = [
    OS("ubuntu:24.04", "ubuntu:24.04", "Ubuntu 24.04 LTS", "debian"),
    OS("ubuntu:22.04", "ubuntu:22.04", "Ubuntu 22.04 LTS", "debian"),
    OS("ubuntu:20.04", "ubuntu:20.04", "Ubuntu 20.04 LTS", "debian"),
    OS("debian:13", "images:debian/13", "Debian 13 (Trixie)", "debian", "🌀"),
    OS("debian:12", "images:debian/12", "Debian 12 (Bookworm)", "debian", "🌀"),
    OS("debian:11", "images:debian/11", "Debian 11 (Bullseye)", "debian", "🌀"),
    OS("kali:rolling", "images:kali", "Kali Linux (rolling)", "kali", "🐉"),
    OS("fedora:42", "images:fedora/42", "Fedora 42", "rhel", "🎩"),
    OS("fedora:41", "images:fedora/41", "Fedora 41", "rhel", "🎩"),
    OS("alma:9", "images:almalinux/9", "AlmaLinux 9", "rhel", "🏔️"),
    OS("alma:8", "images:almalinux/8", "AlmaLinux 8", "rhel", "🏔️"),
    OS("rocky:9", "images:rockylinux/9", "Rocky Linux 9", "rhel", "🪨"),
    OS("rocky:8", "images:rockylinux/8", "Rocky Linux 8", "rhel", "🪨"),
    OS("centos:9", "images:centos/9-Stream", "CentOS 9 Stream", "rhel", "💠"),
    OS("oracle:9", "images:oracle/9", "Oracle Linux 9", "rhel", "🔶"),
    OS("amazon:2023", "images:amazonlinux/2023", "Amazon Linux 2023", "rhel", "📦"),
    OS("alpine:3.21", "images:alpine/3.21", "Alpine 3.21", "alpine", "🏔️"),
    OS("alpine:edge", "images:alpine/edge", "Alpine Edge", "alpine", "🏔️"),
    OS("arch:latest", "images:archlinux", "Arch Linux", "arch", "🏹"),
    OS("opensuse:tumbleweed", "images:opensuse/tumbleweed", "openSUSE Tumbleweed", "suse", "🦎"),
    OS("opensuse:15.6", "images:opensuse/15.6", "openSUSE Leap 15.6", "suse", "🦎"),
    OS("devuan:daedalus", "images:devuan/daedalus", "Devuan Daedalus", "debian", "🌀"),
    OS("void:current", "images:voidlinux", "Void Linux", "void", "🕳️"),
    OS("gentoo:openrc", "images:gentoo/openrc", "Gentoo (OpenRC)", "gentoo", "🧬"),
    OS("nixos:unstable", "images:nixos/unstable", "NixOS Unstable", "nix", "❄️"),
]

BY_KEY = {o.key: o for o in CATALOG}
QUICK = ["ubuntu:24.04", "ubuntu:22.04", "debian:12", "kali:rolling", "alpine:3.21"]


def find(text: str) -> OS | None:
    t = text.strip().lower()
    if t in BY_KEY:
        return BY_KEY[t]
    for o in CATALOG:
        if t in (o.label.lower(), o.image.lower(), o.key.replace(":", "").lower(), o.key.replace(":", " ").lower()):
            return o
    for o in CATALOG:  # loose: "ubuntu" -> newest ubuntu
        if o.key.split(":")[0] == t:
            return o
    return None


# plan presets: name -> (ram_gb, cpu, disk_gb)
PLANS: dict[str, tuple[int, int, int]] = {
    "starter": (2, 1, 10), "basic": (4, 2, 20), "standard": (8, 2, 40), "pro": (16, 4, 80),
}


DEPLOY_STEPS = [
    "Reserving a slot on the node",
    "Downloading the OS image & creating the container",
    "Applying RAM / CPU / disk limits",
    "Starting the VPS",
    "Waiting for the network",
    "Installing and configuring SSH",
    "Publishing the SSH port",
    "Finalizing",
]
