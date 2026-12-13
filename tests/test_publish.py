"""Tests for build/publish.py with the Podman client mocked out."""

from unittest.mock import MagicMock

import pytest
from build.publish import main
from click.testing import CliRunner
from python_on_whales.exceptions import DockerException

WINE_VERSION: str = "10.0.0"
REFERENCES: list[str] = [
    f"ghcr.io/max-pfeiffer/debian-wine:{WINE_VERSION}",
    "ghcr.io/max-pfeiffer/debian-wine:latest",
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
    mocker.patch("build.publish.get_git_revision", return_value="deadbeef")
    mocker.patch("build.publish.get_manifest_digest", return_value="sha256:abc")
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


def test_tag_check_uses_registry_credentials(
    mocker, client, cli_runner: CliRunner
) -> None:
    """Verify the GHCR tag check gets the registry credentials.

    :param mocker: pytest-mock fixture.
    :param client: Mocked Podman client.
    :param cli_runner: Click CLI runner.
    :return:
    """
    tag_exists = mocker.patch("build.publish.tag_exists", return_value=True)

    cli_runner.invoke(
        main,
        env={
            "PUBLISH_MANUALLY": None,
            "REGISTRY_USERNAME": "user",
            "REGISTRY_TOKEN": "token",
        },
    )

    tag_exists.assert_called_once_with(WINE_VERSION, "user", "token")


def test_logs_in_builds_pushes_and_cleans_up(client, cli_runner: CliRunner) -> None:
    """Verify the full publish flow with credentials.

    :param client: Mocked Podman client.
    :param cli_runner: Click CLI runner.
    :return:
    """
    result = cli_runner.invoke(
        main,
        ["--publish-manually"],
        env={"REGISTRY_USERNAME": "user", "REGISTRY_TOKEN": "token"},
    )

    assert result.exit_code == 0, result.output
    client.login.assert_called_once_with(
        server="ghcr.io", username="user", password="token"
    )
    build = client.buildx.build.call_args.kwargs
    assert build["tags"] == REFERENCES
    assert build["file"].name == "Containerfile"
    assert build["platforms"] == ["linux/amd64"]
    assert build["pull"] is True
    assert build["cache"] is False
    assert build["stream_logs"] is True
    assert build["labels"] == {
        "org.opencontainers.image.version": WINE_VERSION,
        "org.opencontainers.image.revision": "deadbeef",
    }
    assert "STEP 2/2" in result.output
    client.push.assert_called_once_with(REFERENCES)
    client.image.remove.assert_called_once_with(REFERENCES)
    client.logout.assert_called_once_with("ghcr.io")


def test_skips_login_without_credentials(client, cli_runner: CliRunner) -> None:
    """Verify login is skipped when no credentials are given.

    :param client: Mocked Podman client.
    :param cli_runner: Click CLI runner.
    :return:
    """
    result = cli_runner.invoke(
        main,
        ["--publish-manually"],
        env={"REGISTRY_USERNAME": None, "REGISTRY_TOKEN": None},
    )

    assert result.exit_code == 0, result.output
    client.login.assert_not_called()
    client.logout.assert_not_called()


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


def test_other_registry_skips_ghcr_tag_check(
    mocker, client, cli_runner: CliRunner
) -> None:
    """Verify credentials for another registry are never sent to GHCR.

    :param mocker: pytest-mock fixture.
    :param client: Mocked Podman client.
    :param cli_runner: Click CLI runner.
    :return:
    """
    tag_exists = mocker.patch("build.publish.tag_exists", return_value=True)
    get_manifest_digest = mocker.patch("build.publish.get_manifest_digest")

    result = cli_runner.invoke(
        main,
        env={
            "PUBLISH_MANUALLY": None,
            "REGISTRY": "quay.io",
            "REGISTRY_USERNAME": "user",
            "REGISTRY_TOKEN": "token",
        },
    )

    assert result.exit_code == 0, result.output
    tag_exists.assert_not_called()
    get_manifest_digest.assert_not_called()
    client.login.assert_called_once_with(
        server="quay.io", username="user", password="token"
    )
    client.buildx.build.assert_called_once()


def test_reports_docker_hub_rate_limit(
    monkeypatch, client, cli_runner: CliRunner
) -> None:
    """Verify a toomanyrequests build failure is reported clearly.

    :param monkeypatch: pytest monkeypatch fixture.
    :param client: Mocked Podman client.
    :param cli_runner: Click CLI runner.
    :return:
    """

    def rate_limited_build_log():
        yield "Error: initializing source docker.io/library/debian: "
        yield "toomanyrequests: You have reached your pull rate limit\n"
        raise DockerException(["podman", "buildx", "build"], 125)

    client.buildx.build.return_value = rate_limited_build_log()
    client.image.exists.return_value = False

    result = cli_runner.invoke(
        main, ["--publish-manually"], env={"GITHUB_ACTIONS": "true"}
    )

    assert result.exit_code == 1
    assert "Docker Hub rate limit" in result.output
    assert "::error title=Docker Hub rate limit::" in result.output
    client.push.assert_not_called()


def test_cleanup_failure_does_not_hide_build_error(
    client, cli_runner: CliRunner
) -> None:
    """Verify a failing cleanup only warns and keeps the original error.

    :param client: Mocked Podman client.
    :param cli_runner: Click CLI runner.
    :return:
    """
    build_error = DockerException(["podman", "buildx", "build"], 1)

    def failing_build_log():
        raise build_error
        yield ""

    client.buildx.build.return_value = failing_build_log()
    client.image.exists.side_effect = DockerException(["podman", "image"], 125)
    client.logout.side_effect = DockerException(["podman", "logout"], 125)

    result = cli_runner.invoke(
        main,
        ["--publish-manually"],
        env={"REGISTRY_USERNAME": "user", "REGISTRY_TOKEN": "token"},
    )

    assert result.exception is build_error
    assert "could not remove built images" in result.output
    assert "could not log out of ghcr.io" in result.output


def test_writes_digest_to_github_output(
    tmp_path, monkeypatch, client, cli_runner: CliRunner
) -> None:
    """Verify the published digest is exposed as a step output.

    :param tmp_path: pytest temporary directory.
    :param monkeypatch: pytest monkeypatch fixture.
    :param client: Mocked Podman client.
    :param cli_runner: Click CLI runner.
    :return:
    """
    github_output = tmp_path / "github_output"

    result = cli_runner.invoke(
        main, ["--publish-manually"], env={"GITHUB_OUTPUT": str(github_output)}
    )

    assert result.exit_code == 0, result.output
    assert github_output.read_text() == "digest=sha256:abc\n"
