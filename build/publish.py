"""Publish CLI."""

from collections.abc import Iterator
from pathlib import Path
from typing import cast

import click
from python_on_whales import DockerClient

from build.utils import (
    get_containerfile,
    get_context,
    get_image_reference,
    get_latest_wine_stable_version,
    get_podman_client,
    tag_exists,
)

PLATFORM: str = "linux/amd64"


@click.command()
@click.option(
    "--docker-hub-username",
    envvar="DOCKER_HUB_USERNAME",
    help="Docker Hub username",
)
@click.option(
    "--docker-hub-token",
    envvar="DOCKER_HUB_TOKEN",
    help="Docker Hub token",
)
@click.option(
    "--registry", envvar="REGISTRY", default="docker.io", help="Container registry"
)
@click.option(
    "--publish-manually",
    envvar="PUBLISH_MANUALLY",
    is_flag=True,
    help="Flag for building the container image manually, "
    "overrides the check for existing image tags",
)
def main(
    docker_hub_username: str | None,
    docker_hub_token: str | None,
    registry: str,
    publish_manually: bool,
) -> None:
    """Build image with Podman and publish it to Docker Hub.

    Set ``PODMAN_CONNECTION`` to build on a remote Podman host.

    :param docker_hub_username:
    :param docker_hub_token:
    :param registry:
    :param publish_manually:
    :return:
    """
    context: Path = get_context()

    click.echo("Checking Wine version for release branch...")
    wine_version = get_latest_wine_stable_version()
    click.echo(f"Current Wine version: {wine_version}")

    if not publish_manually and tag_exists(wine_version):
        click.echo(
            "Image for this Wine version already exists. "
            "Skipping container image build..."
        )
        return

    image_references: list[str] = [
        get_image_reference(registry, wine_version),
        get_image_reference(registry, "latest"),
    ]
    podman_client: DockerClient = get_podman_client()

    if docker_hub_username and docker_hub_token:
        podman_client.login(
            server=registry,
            username=docker_hub_username,
            password=docker_hub_token,
        )
    else:
        click.echo("No registry credentials given, skipping login...")

    click.echo("Building Wine container image...")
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
                platforms=[PLATFORM],
                pull=True,
                cache=False,
                stream_logs=True,
            ),
        )
        for log_line in build_log_stream:
            click.echo(log_line, nl=False)

        click.echo("Pushing Wine container image...")
        podman_client.push(image_references)
    finally:
        existing = [ref for ref in image_references if podman_client.image.exists(ref)]
        if existing:
            podman_client.image.remove(existing)


if __name__ == "__main__":
    main()
