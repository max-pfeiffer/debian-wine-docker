"""Utilities for image publishing."""

import gzip
import io
import os
import urllib.request
from pathlib import Path

import requests
import semver
from debian.deb822 import Packages
from python_on_whales import DockerClient


def get_podman_client() -> DockerClient:
    """Return the Python on Whales client configured for Podman.

    If the PODMAN_CONNECTION environment variable is set, the client uses
    that Podman system connection. This way a remote Podman host can build
    the linux/amd64 image, e.g. when working on an arm64 machine.

    :return:
    """
    client_call: list[str] = ["podman"]
    podman_connection: str | None = os.environ.get("PODMAN_CONNECTION")
    if podman_connection:
        client_call += ["--connection", podman_connection]
    return DockerClient(client_call=client_call, client_type="podman")


def get_context() -> Path:
    """Return container build context.

    :return:
    """
    return Path(__file__).parent.resolve()


def get_containerfile() -> Path:
    """Return path to the Containerfile.

    :return:
    """
    return get_context() / "Containerfile"


def get_image_reference(
    registry: str,
    tag: str,
) -> str:
    """Return image reference.

    :param registry:
    :param image_version:
    :return:
    """
    reference: str = f"{registry}/pfeiffermax/debian-wine:{tag}"
    return reference


def get_latest_wine_stable_version() -> str:
    """Pull the latest version from Debian package sources.

    :return:
    """
    url = "https://dl.winehq.org/wine-builds/debian/dists/trixie/main/binary-amd64/Packages.gz"
    with urllib.request.urlopen(url) as resp:
        data = io.BytesIO(gzip.decompress(resp.read()))

    winehq_stable_versions = []

    for pkg in Packages.iter_paragraphs(data):
        print(pkg["Package"], pkg["Version"])
        print("  Depends:", pkg.get("Depends", "—"))
        print("  Filename:", pkg["Filename"])  # path relative to repo root
        if pkg["Package"] == "winehq-stable" and pkg["Architecture"] == "amd64":
            version = pkg["Version"].split("~")[0]
            version_parts = version.split(".")[:3]
            final_version = ".".join(version_parts)
            winehq_stable_versions.append(final_version)

    latest_version = max(winehq_stable_versions, key=semver.Version.parse)
    return latest_version


def tag_exists(new_tag: str) -> bool:
    """Pull tag data from Docker Hub and check if tag already exists.

    :param new_tag:
    :return:
    """
    response = requests.get(
        "https://hub.docker.com/v2/namespaces/pfeiffermax/repositories/debian-wine/tags"
    )
    response.raise_for_status()
    tags: dict = response.json()["results"]
    matching_tags: list[dict] = [tag for tag in tags if (new_tag in tag["name"])]
    if matching_tags:
        return True
    else:
        return False
