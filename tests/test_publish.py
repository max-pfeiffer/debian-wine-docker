"""Tests for build/publish.py with the Podman client mocked out."""

from unittest.mock import MagicMock

import pytest
from build.publish import main
from click.testing import CliRunner
from python_on_whales.exceptions import DockerException

WINE_VERSION: str = "10.0.0"
REFERENCES: list[str] = [
    f"docker.io/pfeiffermax/debian-wine:{WINE_VERSION}",
    "docker.io/pfeiffermax/debian-wine:latest",
]


@pytest.fixture
def client(mocker) -> MagicMock:
    """Patch the Podman client and the Wine version lookup.

    :param mocker: pytest-mock fixture.
    :return: The mocked python-on-whales client.
    """
    mocker.patch(
        "build.publish.get_latest_wine_stable_version", return_value=WINE_VERSION
    )
    client = MagicMock()
    client.buildx.build.return_value = iter(["STEP 1/2\n", "STEP 2/2\n"])
    client.image.exists.return_value = True
    mocker.patch("build.publish.get_podman_client", return_value=client)
    return client


def test_skips_build_when_tag_exists(mocker, client, cli_runner: CliRunner) -> None:
    """Verify nothing is built when the image tag already exists.

    :param mocker: pytest-mock fixture.
    :param client: Mocked Podman client.
    :param cli_runner: Click CLI runner.
    :return:
    """
    mocker.patch("build.publish.tag_exists", return_value=True)

    result = cli_runner.invoke(main, env={"PUBLISH_MANUALLY": None})

    assert result.exit_code == 0, result.output
    client.login.assert_not_called()
    client.buildx.build.assert_not_called()


def test_logs_in_builds_pushes_and_cleans_up(client, cli_runner: CliRunner) -> None:
    """Verify the full publish flow with credentials.

    :param client: Mocked Podman client.
    :param cli_runner: Click CLI runner.
    :return:
    """
    result = cli_runner.invoke(
        main,
        ["--publish-manually"],
        env={"DOCKER_HUB_USERNAME": "user", "DOCKER_HUB_TOKEN": "token"},
    )

    assert result.exit_code == 0, result.output
    client.login.assert_called_once_with(
        server="docker.io", username="user", password="token"
    )
    build = client.buildx.build.call_args.kwargs
    assert build["tags"] == REFERENCES
    assert build["file"].name == "Containerfile"
    assert build["platforms"] == ["linux/amd64"]
    assert build["pull"] is True
    assert build["cache"] is False
    assert build["stream_logs"] is True
    assert "STEP 2/2" in result.output
    client.push.assert_called_once_with(REFERENCES)
    client.image.remove.assert_called_once_with(REFERENCES)


def test_skips_login_without_credentials(client, cli_runner: CliRunner) -> None:
    """Verify login is skipped when no credentials are given.

    :param client: Mocked Podman client.
    :param cli_runner: Click CLI runner.
    :return:
    """
    result = cli_runner.invoke(
        main,
        ["--publish-manually"],
        env={"DOCKER_HUB_USERNAME": None, "DOCKER_HUB_TOKEN": None},
    )

    assert result.exit_code == 0, result.output
    client.login.assert_not_called()


def test_cleans_up_when_build_fails(client, cli_runner: CliRunner) -> None:
    """Verify the command fails and nothing is pushed when the build fails.

    :param client: Mocked Podman client.
    :param cli_runner: Click CLI runner.
    :return:
    """

    def failing_build_log():
        yield "STEP 1/2\n"
        raise DockerException(["podman", "buildx", "build"], 1)

    client.buildx.build.return_value = failing_build_log()
    client.image.exists.return_value = False

    result = cli_runner.invoke(main, ["--publish-manually"])

    assert result.exit_code != 0
    client.push.assert_not_called()
    client.image.remove.assert_not_called()
