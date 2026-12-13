"""Constants for tests."""

REGISTRY_USERNAME: str = "foo"
REGISTRY_TOKEN: str = "super-secret-token"
REGISTRY_CONTAINER_NAME: str = "debian-wine-test-registry"
REGISTRY_IMAGE: str = "docker.io/library/registry:2"
# Not 5000: other projects run their test registries on the same build host
REGISTRY_PORT: int = 5001
# Port the registry listens on inside its container
REGISTRY_CONTAINER_PORT: int = 5000
