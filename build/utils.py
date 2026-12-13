"""Utilities for image publishing."""

import gzip
import io
import os
import subprocess
import urllib.request
from pathlib import Path

import requests
import semver
from debian.deb822 import Packages
from python_on_whales import DockerClient

GHCR: str = "ghcr.io"
IMAGE_REPOSITORY: str = "max-pfeiffer/debian-wine"
MANIFEST_MEDIA_TYPES: tuple[str, ...] = (
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
    "application/vnd.docker.distribution.manifest.v2+json",
)
REQUEST_TIMEOUT: float = 30.0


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


def get_git_revision() -> str | None:
    """Return the commit the image is built from.

    Uses GITHUB_SHA in GitHub Actions, the local git checkout otherwise.

    :return: The commit SHA, or None if it cannot be determined.
    """
    github_sha: str | None = os.environ.get("GITHUB_SHA")
    if github_sha:
        return github_sha
    try:
        completed_process = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=get_context(),
            capture_output=True,
            check=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return completed_process.stdout.strip()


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
    reference: str = f"{registry}/{IMAGE_REPOSITORY}:{tag}"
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


class RegistryAccessError(Exception):
    """GHCR refused access to the image repository."""


def _get_ghcr_pull_token(username: str | None, token: str | None) -> str | None:
    """Request a GHCR pull token for the image repository.

    :param username: Optional GHCR username.
    :param token: Optional GHCR token, e.g. the GitHub Actions GITHUB_TOKEN.
    :return: The bearer token, or None if the package does not exist yet.
    :raises RegistryAccessError: If GHCR refuses authenticated access.
    """
    auth: tuple[str, str] | None = (username, token) if username and token else None
    response = requests.get(
        f"https://{GHCR}/token",
        params={"scope": f"repository:{IMAGE_REPOSITORY}:pull"},
        auth=auth,
        timeout=REQUEST_TIMEOUT,
    )
    if response.status_code == 403:
        if auth is None:
            # Anonymous: GHCR answers 403 for a package that does not exist
            # yet (or a private one), so it cannot have this tag.
            return None
        raise RegistryAccessError(
            f"GHCR refused access to {IMAGE_REPOSITORY} for user {username}. "
            "Check that the package is linked to this repository and that the "
            "repository has Actions access in the package settings."
        )
    response.raise_for_status()
    return response.json()["token"]


def get_manifest_digest(
    tag: str, username: str | None = None, token: str | None = None
) -> str | None:
    """Return the digest of the image tag published on GHCR.

    :param tag: Image tag to look up.
    :param username: Optional GHCR username.
    :param token: Optional GHCR token, e.g. the GitHub Actions GITHUB_TOKEN.
    :return: The manifest digest, or None if the tag is not published.
    """
    bearer_token: str | None = _get_ghcr_pull_token(username, token)
    if bearer_token is None:
        return None

    response = requests.head(
        f"https://{GHCR}/v2/{IMAGE_REPOSITORY}/manifests/{tag}",
        headers={
            "Authorization": f"Bearer {bearer_token}",
            "Accept": ", ".join(MANIFEST_MEDIA_TYPES),
        },
        timeout=REQUEST_TIMEOUT,
    )
    if response.status_code == 404:
        return None
    response.raise_for_status()
    return response.headers["Docker-Content-Digest"]


def tag_exists(tag: str, username: str | None = None, token: str | None = None) -> bool:
    """Check whether the image tag is already published on GHCR.

    :param tag: Image tag to look for.
    :param username: Optional GHCR username.
    :param token: Optional GHCR token, e.g. the GitHub Actions GITHUB_TOKEN.
    :return:
    """
    return get_manifest_digest(tag, username, token) is not None
