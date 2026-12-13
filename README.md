[![uv](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json)](https://github.com/astral-sh/uv)
[![ty](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ty/main/assets/badge/v0.json)](https://github.com/astral-sh/ty)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![codecov](https://codecov.io/gh/max-pfeiffer/debian-wine-docker/graph/badge.svg?token=cFP6WZqhOs)](https://codecov.io/gh/max-pfeiffer/debian-wine-docker)
[![Code Quality](https://github.com/max-pfeiffer/debian-wine-docker/actions/workflows/code-quality.yaml/badge.svg)](https://github.com/max-pfeiffer/debian-wine-docker/actions/workflows/code-quality.yaml)
[![Test Image Build](https://github.com/max-pfeiffer/debian-wine-docker/actions/workflows/test-image-build.yaml/badge.svg)](https://github.com/max-pfeiffer/debian-wine-docker/actions/workflows/test-image-build.yaml)
[![Publish Container Image](https://github.com/max-pfeiffer/debian-wine-docker/actions/workflows/publish.yaml/badge.svg)](https://github.com/max-pfeiffer/debian-wine-docker/actions/workflows/publish.yaml)
![Container Image Size (latest semver)](https://img.shields.io/docker/image-size/pfeiffermax/debian-wine?sort=semver)
![Docker Pulls](https://img.shields.io/docker/pulls/pfeiffermax/debian-wine)

# Debian Wine OCI Container Image
Slim Debian image with [Wine](https://www.winehq.org/) installed.

New versions of that image will be build when a [new stable version of Wine was released](https://gitlab.winehq.org/wine/wine/-/releases).
[Image tags](https://hub.docker.com/r/pfeiffermax/debian-wine/tags) correspond to Wine versions.

**Docker Hub:** https://hub.docker.com/r/pfeiffermax/debian-wine

**GitHub Repository:** https://github.com/max-pfeiffer/debian-wine-docker

## Development
The image is defined in [build/Containerfile](build/Containerfile) and built with [Podman](https://podman.io/).
Python dependencies are managed with [uv](https://github.com/astral-sh/uv).

```shell
uv sync
uv run pre-commit install
uv run ty check
uv run pytest
```

`tests/test_image_build.py` builds the full `linux/amd64` image and pushes it to a test registry
running on the Podman host (`registry:2` on port 5000). On a non-amd64 machine (e.g. Apple Silicon)
the test picks the first [Podman system connection](https://docs.podman.io/en/latest/markdown/podman-system-connection.1.html)
with an amd64 host, or the one named in `PODMAN_CONNECTION`:

```shell
PODMAN_CONNECTION=<amd64-connection> uv run pytest
```

Podman has to trust the test registry as insecure, on the Podman host (push) and, with a remote
connection, on your machine as well (login), e.g. in
`~/.config/containers/registries.conf.d/insecure-test-registry.conf`:

```toml
[[registry]]
location = "localhost:5000"  # or "<remote-host>:5000" for a remote connection
insecure = true
```

## Additional Information Sources
* [Wine HQ](https://www.winehq.org/)
