# Sourced by docker-test/lint/shell. Tags the dev image with a hash of its
# inputs, so a changed requirements file or Dockerfile always triggers a rebuild.
cd "$(dirname "${BASH_SOURCE[0]}")/.."

DST_IMAGE_TAG=$(cat Dockerfile.dev docker-compose.yml requirements.txt requirements-dev.txt \
    <(echo "${HA_VERSION:-}${PYTHON_VERSION:-}") | shasum -a 256 | cut -c1-12)
export DST_IMAGE_TAG

# ponytail: old tags are not pruned (shared across worktrees); `docker image prune -a` cleans up.
if ! docker image inspect "dual-smart-thermostat-dev:$DST_IMAGE_TAG" >/dev/null 2>&1; then
    echo "Inputs changed (or first run): building dual-smart-thermostat-dev:$DST_IMAGE_TAG..."
    docker compose build dev
fi
