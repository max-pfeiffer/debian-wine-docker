"""Publish CLI."""

import os
from collections.abc import Iterator
from pathlib import Path
from typing import cast

import click
from python_on_whales import DockerClient
from python_on_whales.exceptions import DockerException

from build.utils import (
    GHCR,
    get_containerfile,
    get_context,
    get_git_revision,
    get_image_reference,
    get_latest_wine_stable_version,
    get_manifest_digest,
    get_podman_client,
    tag_exists,
)

PLATFORM: str = "linux/amd64"
RATE_LIMIT_MARKER: str = "toomanyrequests"


def build_image(
    podman_client: DockerClient,
    context: Path,
    image_references: list[str],
    labels: dict[str, str],
) -> None:
    """Build the image with Podman, streaming the build log.

    :param podman_client: Python on Whales client configured for Podman.
    :param context: Build context directory.
    :param image_references: References to tag the image with.
    :param labels: Image labels to add.
    :return:
    :raises click.ClickException: If the build hit the Docker Hub rate limit.
    """
    rate_limited: bool = False
    try:
        # Podman has no --push flag on build, so build and push separately.
        # stream_logs=True keeps python_on_whales from inspecting buildx
        # builders, which Podman's buildx compatibility alias does not provide.
        # A persistent Podman host keeps its layer cache, so the cache is
        # disabled and the base image is pulled to always get the latest Wine.
        # python_on_whales has no overload for stream_logs=True.
        build_log_stream = cast(
            Iterator[str],
            podman_client.buildx.build(
                context_path=context,
                file=get_containerfile(),
                tags=image_references,
                labels=labels,
                platforms=[PLATFORM],
                pull=True,
                cache=False,
                stream_logs=True,
            ),
        )
        for log_line in build_log_stream:
            rate_limited = rate_limited or RATE_LIMIT_MARKER in log_line
            click.echo(log_line, nl=False)
    except DockerException as exception:
        if rate_limited or RATE_LIMIT_MARKER in str(exception):
            message = (
                "Pulling the base image hit the Docker Hub rate limit "
                f"({RATE_LIMIT_MARKER}). Retry later or switch the base image "
                "to a mirror such as public.ecr.aws/docker/library/debian."
            )
            if os.environ.get("GITHUB_ACTIONS") == "true":
                click.echo(f"::error title=Docker Hub rate limit::{message}")
            raise click.ClickException(message) from exception
        raise


def clean_up(
    podman_client: DockerClient,
    image_references: list[str],
    registry: str,
    logged_in: bool,
) -> None:
    """Remove built images and registry credentials from the Podman host.

    Failures are only reported, so they never hide a build or push error.

    :param podman_client: Python on Whales client configured for Podman.
    :param image_references: References of the built image.
    :param registry: Registry that was logged in to.
    :param logged_in: Whether a login happened and has to be undone.
    :return:
    """
    try:
        existing = [ref for ref in image_references if podman_client.image.exists(ref)]
        if existing:
            podman_client.image.remove(existing)
    except DockerException as exception:
        click.echo(f"Warning: could not remove built images: {exception}", err=True)

    if logged_in:
        try:
            podman_client.logout(registry)
        except DockerException as exception:
            click.echo(
                f"Warning: could not log out of {registry}: {exception}", err=True
            )


def write_github_output(name: str, value: str) -> None:
    """Write a step output when running in GitHub Actions.

    :param name: Output name.
    :param value: Output value.
    :return:
    """
    github_output: str | None = os.environ.get("GITHUB_OUTPUT")
    if github_output:
        with open(github_output, "a", encoding="utf-8") as output_file:
            output_file.write(f"{name}={value}\n")


@click.command()
@click.option(
    "--registry-username",
    envvar="REGISTRY_USERNAME",
    help="Registry username, e.g. the GitHub actor for GHCR",
)
@click.option(
    "--registry-token",
    envvar="REGISTRY_TOKEN",
    help="Registry token, e.g. GITHUB_TOKEN with packages:write for GHCR",
)
@click.option("--registry", envvar="REGISTRY", default=GHCR, help="Container registry")
@click.option(
    "--publish-manually",
    envvar="PUBLISH_MANUALLY",
    is_flag=True,
    help="Flag for building the container image manually, "
    "overrides the check for existing image tags",
)
def main(
    registry_username: str | None,
    registry_token: str | None,
    registry: str,
    publish_manually: bool,
) -> None:
    """Build image with Podman and publish it to GitHub Container Registry.

    Set ``PODMAN_CONNECTION`` to build on a remote Podman host.

    :param registry_username:
    :param registry_token:
    :param registry:
    :param publish_manually:
    :return:
    """
    context: Path = get_context()

    click.echo("Checking Wine version for release branch...")
    wine_version = get_latest_wine_stable_version()
    click.echo(f"Current Wine version: {wine_version}")

    is_ghcr: bool = registry == GHCR
    if publish_manually:
        click.echo("Publishing manually, skipping the check for existing tags...")
    elif not is_ghcr:
        # The tag check talks to the GHCR API and would send the registry
        # credentials there: never do that for another registry.
        click.echo(f"Tag check only supports {GHCR}, building for {registry}...")
    elif tag_exists(wine_version, registry_username, registry_token):
        click.echo(
            "Image for this Wine version already exists. "
            "Skipping container image build..."
        )
        return

    image_references: list[str] = [
        get_image_reference(registry, wine_version),
        get_image_reference(registry, "latest"),
    ]
    labels: dict[str, str] = {"org.opencontainers.image.version": wine_version}
    revision: str | None = get_git_revision()
    if revision:
        labels["org.opencontainers.image.revision"] = revision

    podman_client: DockerClient = get_podman_client()

    logged_in: bool = False
    if registry_username and registry_token:
        podman_client.login(
            server=registry,
            username=registry_username,
            password=registry_token,
        )
        logged_in = True
    else:
        click.echo("No registry credentials given, skipping login...")

    try:
        click.echo("Building Wine container image...")
        build_image(podman_client, context, image_references, labels)

        click.echo("Pushing Wine container image...")
        podman_client.push(image_references)
    finally:
        clean_up(podman_client, image_references, registry, logged_in)

    if is_ghcr:
        digest: str | None = get_manifest_digest(
            wine_version, registry_username, registry_token
        )
        click.echo(f"Published {image_references[0]}@{digest}")
        if digest:
            write_github_output("digest", digest)


if __name__ == "__main__":
    main()
