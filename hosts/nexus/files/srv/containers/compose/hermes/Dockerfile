# Purpose:
# Preserve the CLI tools required by the Nexus Hermes agent
# across container recreation.
#
# Input:
# Digest-pinned upstream Hermes OCI image. Override HERMES_BASE_IMAGE only
# when building a separately tagged upgrade candidate for compatibility checks.
# Set HERMES_COMPAT_VERSION=0.23.6 to apply the reviewed patches for that release.
#
# Output:
# Hermes image with GitHub CLI, rsync, fd and wget.
#
# This image does not contain runtime configuration,
# SSH keys, credentials, workspace data or Docker access.

ARG HERMES_BASE_IMAGE=nousresearch/hermes-agent:v0.21.6@sha256:55e192fba0cd4fde61142abbff5adeacff40efdb482ccd0ff877924bd274f909
FROM ${HERMES_BASE_IMAGE}

USER root

ARG HERMES_COMPAT_VERSION
RUN --mount=type=bind,target=/mnt/hermes-build,readonly \
    set -eu; \
    case "${HERMES_COMPAT_VERSION:-}" in \
      '') : ;; \
      0.23.6) \
        version=$(hermes --version); \
        if ! printf '%s\n' "$version" | sed -n '1p' | grep -Eq '^Hermes Agent v0\.23\.6([[:space:]]|$)'; then \
          echo 'Hermes compatibility patches require the v0.23.6 base image' >&2; exit 1; \
        fi; \
        cd /opt/hermes; \
        set -- /mnt/hermes-build/compat/quota-recovery.patch \
          /mnt/hermes-build/compat/analyst-restrictions.patch \
          /mnt/hermes-build/compat/qdrant-memory-lifecycle.patch; \
        git apply --check "$@"; \
        git apply "$@" ;; \
      1.0.0) \
        version=$(hermes --version); \
        if ! printf '%s\n' "$version" | sed -n '1p' | grep -Eq '^Hermes Agent v1\.0\.0([[:space:]]|$)'; then \
          echo 'Hermes v1.0.0 required for compatibility patch' >&2; exit 1; \
        fi; \
        cd /opt/hermes; \
        git apply -p2 --check /mnt/hermes-build/compat/v1.0.0-compat.patch; \
        git apply -p2 /mnt/hermes-build/compat/v1.0.0-compat.patch; \
        git apply --check /mnt/hermes-build/compat/photon-follow.patch; \
        git apply /mnt/hermes-build/compat/photon-follow.patch; \
        git apply --check /mnt/hermes-build/compat/photon-command-menu.patch; \
        git apply /mnt/hermes-build/compat/photon-command-menu.patch; \
        git apply --check /mnt/hermes-build/compat/photon-shortcut-tui.patch; \
        git apply /mnt/hermes-build/compat/photon-shortcut-tui.patch; \
        install -m 0644 /mnt/hermes-build/compat/photon_follow.py \
          /mnt/hermes-build/compat/photon_shortcut_status.py gateway/ ;; \
      *) echo 'Unsupported Hermes compatibility version' >&2; exit 1 ;; \
    esac

RUN set -eux; \
    apt-get update; \
    DEBIAN_FRONTEND=noninteractive apt-get install -y \
      --no-install-recommends \
      gh \
      rsync \
      fd-find \
      wget; \
    if ! command -v fd >/dev/null 2>&1; then \
      ln -s /usr/bin/fdfind /usr/local/bin/fd; \
    fi; \
    rm -rf /var/lib/apt/lists/*

RUN set -eux; \
    command -v gh; \
    command -v rsync; \
    command -v fd; \
    command -v wget
