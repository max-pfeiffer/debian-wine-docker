"""Tests for build/utils.py."""

import gzip
import io
import subprocess
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from build.utils import (
    RegistryAccessError,
    get_containerfile,
    get_context,
    get_git_revision,
    get_image_reference,
    get_latest_wine_stable_version,
    get_manifest_digest,
    tag_exists,
)


def _make_packages_gz(*packages: dict) -> bytes:
    """Build an in-memory gzip-compressed Debian Packages file.

    :param packages: Dicts mapping Debian control field names to values.
    :type packages: dict
    :returns: Gzip-compressed bytes of the resulting Packages index.
    :rtype: bytes
    """
    lines = []
    for pkg in packages:
        for key, value in pkg.items():
            lines.append(f"{key}: {value}")
        lines.append("")
    content = "\n".join(lines).encode()
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb") as f:
        f.write(content)
    return buf.getvalue()


def _mock_urlopen(mocker, packages_gz: bytes) -> None:
    """Patch urllib.request.urlopen to return *packages_gz* as the response body.

    :param mocker: pytest-mock fixture used to patch urlopen.
    :param packages_gz: Gzip-compressed Packages file bytes to serve as the response.
    :type packages_gz: bytes
    :returns: None
    :rtype: None
    """
    mock_resp = MagicMock()
    mock_resp.read.return_value = packages_gz
    mock_resp.__enter__ = MagicMock(return_value=mock_resp)
    mock_resp.__exit__ = MagicMock(return_value=False)
    mocker.patch("urllib.request.urlopen", return_value=mock_resp)


# --- get_context ---


def test_get_context_returns_path() -> None:
    """Verify that get_context returns a Path instance.

    :returns: None
    :rtype: None
    """
    assert isinstance(get_context(), Path)


def test_get_context_points_to_build_directory() -> None:
    """Verify that the path returned by get_context is named 'build'.

    :returns: None
    :rtype: None
    """
    assert get_context().name == "build"


def test_get_context_exists() -> None:
    """Verify that the path returned by get_context exists on disk.

    :returns: None
    :rtype: None
    """
    assert get_context().exists()


# --- get_image_reference ---


def test_get_image_reference_ghcr() -> None:
    """Verify get_image_reference builds the correct reference for GHCR.

    :returns: None
    :rtype: None
    """
    assert (
        get_image_reference("ghcr.io", "10.0.0")
        == "ghcr.io/max-pfeiffer/debian-wine:10.0.0"
    )


def test_get_image_reference_local_registry() -> None:
    """Verify get_image_reference builds the correct reference for a local registry.

    :returns: None
    :rtype: None
    """
    assert (
        get_image_reference("localhost:5000", "latest")
        == "localhost:5000/max-pfeiffer/debian-wine:latest"
    )


# --- get_latest_wine_stable_version ---


def test_get_latest_wine_stable_version_picks_highest(mocker) -> None:
    """Verify the highest version when multiple exist.

    :param mocker: pytest-mock fixture used to patch urlopen.
    :returns: None
    :rtype: None
    """
    packages_gz = _make_packages_gz(
        {
            "Package": "winehq-stable",
            "Version": "9.0.0.0~trixie-1",
            "Architecture": "amd64",
            "Filename": "pool/main/w/wine-installer/winehq-stable_9.0.0.0~"
            "trixie-1_amd64.deb",
        },
        {
            "Package": "winehq-stable",
            "Version": "10.0.0.0~trixie-1",
            "Architecture": "amd64",
            "Filename": "pool/main/w/wine-installer/winehq-stable_10.0.0.0~"
            "trixie-1_amd64.deb",
        },
    )
    _mock_urlopen(mocker, packages_gz)

    assert get_latest_wine_stable_version() == "10.0.0"


def test_get_latest_wine_stable_version_single_entry(mocker) -> None:
    """Verify get_latest_wine_stable_version works when only one package entry exists.

    :param mocker: pytest-mock fixture used to patch urlopen.
    :returns: None
    :rtype: None
    """
    packages_gz = _make_packages_gz(
        {
            "Package": "winehq-stable",
            "Version": "8.0.2.0~trixie-1",
            "Architecture": "amd64",
            "Filename": "pool/main/w/wine-installer/winehq-stable_8.0.2.0~"
            "trixie-1_amd64.deb",
        },
    )
    _mock_urlopen(mocker, packages_gz)

    assert get_latest_wine_stable_version() == "8.0.2"


def test_get_latest_wine_stable_version_ignores_non_amd64(mocker) -> None:
    """Verify get_latest_wine_stable_version ignores non-amd64 architecture entries.

    :param mocker: pytest-mock fixture used to patch urlopen.
    :returns: None
    :rtype: None
    """
    packages_gz = _make_packages_gz(
        {
            "Package": "winehq-stable",
            "Version": "10.0.0.0~trixie-1",
            "Architecture": "i386",
            "Filename": "pool/main/w/wine-installer/winehq-stable_10.0.0.0~"
            "trixie-1_i386.deb",
        },
        {
            "Package": "winehq-stable",
            "Version": "9.0.0.0~trixie-1",
            "Architecture": "amd64",
            "Filename": "pool/main/w/wine-installer/winehq-stable_9.0.0.0~"
            "trixie-1_amd64.deb",
        },
    )
    _mock_urlopen(mocker, packages_gz)

    assert get_latest_wine_stable_version() == "9.0.0"


def test_get_latest_wine_stable_version_ignores_other_packages(mocker) -> None:
    """Verify get_latest_wine_stable_version ignores packages other than winehq-stable.

    :param mocker: pytest-mock fixture used to patch urlopen.
    :returns: None
    :rtype: None
    """
    packages_gz = _make_packages_gz(
        {
            "Package": "wine-stable",
            "Version": "99.0.0.0~trixie-1",
            "Architecture": "amd64",
            "Filename": "pool/main/w/wine/wine-stable_99.0.0.0~trixie-1_amd64.deb",
        },
        {
            "Package": "winehq-stable",
            "Version": "9.0.0.0~trixie-1",
            "Architecture": "amd64",
            "Filename": "pool/main/w/wine-installer/winehq-stable_9.0.0.0~"
            "trixie-1_amd64.deb",
        },
    )
    _mock_urlopen(mocker, packages_gz)

    assert get_latest_wine_stable_version() == "9.0.0"


def test_get_latest_wine_stable_version_strips_epoch_suffix(mocker) -> None:
    """Verify get_latest_wine_stable_version strips the Debian epoch/trixie suffix.

    :param mocker: pytest-mock fixture used to patch urlopen.
    :returns: None
    :rtype: None
    """
    packages_gz = _make_packages_gz(
        {
            "Package": "winehq-stable",
            "Version": "9.0.0.0~trixie-1",
            "Architecture": "amd64",
            "Filename": "pool/main/w/wine-installer/winehq-stable_9.0.0.0~"
            "trixie-1_amd64.deb",
        },
    )
    _mock_urlopen(mocker, packages_gz)

    result = get_latest_wine_stable_version()
    assert "~" not in result


# --- tag_exists ---


def _mock_ghcr(mocker, token_status: int = 200, manifest_status: int = 200):
    """Patch requests.get (pull token) and requests.head (manifest) for GHCR.

    :param mocker: pytest-mock fixture.
    :param token_status: HTTP status of the token request.
    :param manifest_status: HTTP status of the manifest request.
    :returns: The mocked get and head functions.
    """
    token_response = MagicMock(status_code=token_status)
    token_response.json.return_value = {"token": "bearer-token"}
    manifest_response = MagicMock(status_code=manifest_status)
    manifest_response.headers = {"Docker-Content-Digest": "sha256:abc"}
    get = mocker.patch("requests.get", return_value=token_response)
    head = mocker.patch("requests.head", return_value=manifest_response)
    return get, head


def test_tag_exists_returns_true_when_manifest_found(mocker) -> None:
    """Verify tag_exists returns True when GHCR has a manifest for the tag.

    :param mocker: pytest-mock fixture.
    :returns: None
    :rtype: None
    """
    _, head = _mock_ghcr(mocker)

    assert tag_exists("9.0.0") is True
    assert head.call_args.args[0] == (
        "https://ghcr.io/v2/max-pfeiffer/debian-wine/manifests/9.0.0"
    )
    assert head.call_args.kwargs["headers"]["Authorization"] == "Bearer bearer-token"
    head.return_value.raise_for_status.assert_called_once()


def test_tag_exists_returns_false_when_manifest_missing(mocker) -> None:
    """Verify tag_exists returns False when GHCR has no manifest for the tag.

    :param mocker: pytest-mock fixture.
    :returns: None
    :rtype: None
    """
    _mock_ghcr(mocker, manifest_status=404)

    assert tag_exists("9.0.0") is False


def test_tag_exists_returns_false_when_package_missing(mocker) -> None:
    """Verify tag_exists returns False when GHCR refuses the token (no package yet).

    :param mocker: pytest-mock fixture.
    :returns: None
    :rtype: None
    """
    _, head = _mock_ghcr(mocker, token_status=403)

    assert tag_exists("9.0.0") is False
    head.assert_not_called()


def test_tag_exists_uses_credentials_for_token(mocker) -> None:
    """Verify credentials are used for the token request when given.

    :param mocker: pytest-mock fixture.
    :returns: None
    :rtype: None
    """
    get, _ = _mock_ghcr(mocker)

    tag_exists("9.0.0", "user", "token")

    assert get.call_args.args[0] == "https://ghcr.io/token"
    assert get.call_args.kwargs["auth"] == ("user", "token")
    assert get.call_args.kwargs["params"] == {
        "scope": "repository:max-pfeiffer/debian-wine:pull"
    }


def test_tag_exists_is_anonymous_without_credentials(mocker) -> None:
    """Verify the token request is anonymous without credentials.

    :param mocker: pytest-mock fixture.
    :returns: None
    :rtype: None
    """
    get, _ = _mock_ghcr(mocker)

    tag_exists("9.0.0")

    assert get.call_args.kwargs["auth"] is None


def test_tag_exists_raises_when_credentials_are_refused(mocker) -> None:
    """Verify a 403 with credentials is an error, not a missing package.

    :param mocker: pytest-mock fixture.
    :returns: None
    :rtype: None
    """
    _, head = _mock_ghcr(mocker, token_status=403)

    with pytest.raises(RegistryAccessError, match="Actions access"):
        tag_exists("9.0.0", "user", "token")
    head.assert_not_called()


def test_get_manifest_digest_returns_digest(mocker) -> None:
    """Verify get_manifest_digest returns the Docker-Content-Digest header.

    :param mocker: pytest-mock fixture.
    :returns: None
    :rtype: None
    """
    _mock_ghcr(mocker)

    assert get_manifest_digest("9.0.0") == "sha256:abc"


def test_get_manifest_digest_returns_none_when_missing(mocker) -> None:
    """Verify get_manifest_digest returns None for an unpublished tag.

    :param mocker: pytest-mock fixture.
    :returns: None
    :rtype: None
    """
    _mock_ghcr(mocker, manifest_status=404)

    assert get_manifest_digest("9.0.0") is None


# --- get_git_revision ---


def test_get_git_revision_prefers_github_sha(monkeypatch) -> None:
    """Verify GITHUB_SHA is used in GitHub Actions.

    :param monkeypatch: pytest monkeypatch fixture.
    :returns: None
    :rtype: None
    """
    monkeypatch.setenv("GITHUB_SHA", "abc123")

    assert get_git_revision() == "abc123"


def test_get_git_revision_falls_back_to_git(mocker, monkeypatch) -> None:
    """Verify the local git checkout is used outside GitHub Actions.

    :param mocker: pytest-mock fixture.
    :param monkeypatch: pytest monkeypatch fixture.
    :returns: None
    :rtype: None
    """
    monkeypatch.delenv("GITHUB_SHA", raising=False)
    run = mocker.patch(
        "build.utils.subprocess.run", return_value=MagicMock(stdout="def456\n")
    )

    assert get_git_revision() == "def456"
    assert run.call_args.args[0] == ["git", "rev-parse", "HEAD"]


def test_get_git_revision_returns_none_without_git(mocker, monkeypatch) -> None:
    """Verify None is returned when the revision cannot be determined.

    :param mocker: pytest-mock fixture.
    :param monkeypatch: pytest monkeypatch fixture.
    :returns: None
    :rtype: None
    """
    monkeypatch.delenv("GITHUB_SHA", raising=False)
    mocker.patch(
        "build.utils.subprocess.run",
        side_effect=subprocess.CalledProcessError(128, ["git"]),
    )

    assert get_git_revision() is None


def test_get_containerfile_exists() -> None:
    """Verify get_containerfile points to the Containerfile in the build context.

    :returns: None
    :rtype: None
    """
    containerfile = get_containerfile()
    assert containerfile.name == "Containerfile"
    assert containerfile.parent == get_context()
    assert containerfile.is_file()
