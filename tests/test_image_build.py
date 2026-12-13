"""Tests container image build."""

import requests
from build.publish import main
from build.utils import get_image_reference, get_latest_wine_stable_version
from click.testing import CliRunner, Result
from python_on_whales import DockerClient

from tests.constants import REGISTRY_TOKEN, REGISTRY_USERNAME


def test_image_build(
    registry: str,
    cli_runner: CliRunner,
    podman_client: DockerClient,
) -> None:
    """Test building the container image with Podman and pushing it.

    :param registry:
    :param cli_runner:
    :param podman_client:
    :return:
    """
    result: Result = cli_runner.invoke(
        main,
        env={
            "DOCKER_HUB_USERNAME": REGISTRY_USERNAME,
            "DOCKER_HUB_TOKEN": REGISTRY_TOKEN,
            "REGISTRY": registry,
            "PUBLISH_MANUALLY": "1",
        },
    )
    assert result.exit_code == 0, result.output

    response = requests.get(f"http://{registry}/v2/_catalog", timeout=10)

    assert response.status_code == 200
    assert response.json() == {"repositories": ["pfeiffermax/debian-wine"]}

    response = requests.get(
        f"http://{registry}/v2/pfeiffermax/debian-wine/tags/list", timeout=10
    )

    assert response.status_code == 200

    response_image_tags: list[str] = response.json()["tags"]

    wine_version: str = get_latest_wine_stable_version()

    assert wine_version in response_image_tags
    assert "latest" in response_image_tags

    # Built images are cleaned up from the Podman host after publishing
    for tag in (wine_version, "latest"):
        assert not podman_client.image.exists(get_image_reference(registry, tag))
