# syntax=docker/dockerfile:1.7
# Worker image: Python + Terraform + PowerShell 7 (Pester, Maester).
# Every tool version is pinned here and upgraded deliberately (see docs/runbooks/upgrade-tools.md).
FROM python:3.12-slim-bookworm

ARG TARGETARCH=amd64
ARG TERRAFORM_VERSION=1.17.2
ARG PWSH_VERSION=7.7.0
ARG PESTER_VERSION=5.9.1
ARG MAESTER_VERSION=2.3.0
ARG GRAPH_AUTH_VERSION=2.41.2

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:/opt/microsoft/powershell:$PATH" \
    POWERSHELL_TELEMETRY_OPTOUT=1 \
    CHECKPOINT_DISABLE=1

# Runtime libraries PowerShell needs, plus tools to fetch and verify downloads.
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      ca-certificates curl unzip git \
      libicu72 libssl3 libgssapi-krb5-2 zlib1g libstdc++6 \
 && rm -rf /var/lib/apt/lists/*

# Terraform, verified against HashiCorp's published SHA256SUMS.
RUN set -eux; \
    cd /tmp; \
    base="https://releases.hashicorp.com/terraform/${TERRAFORM_VERSION}"; \
    zip="terraform_${TERRAFORM_VERSION}_linux_${TARGETARCH}.zip"; \
    curl -fsSLO "${base}/${zip}"; \
    curl -fsSLO "${base}/terraform_${TERRAFORM_VERSION}_SHA256SUMS"; \
    grep " ${zip}\$" "terraform_${TERRAFORM_VERSION}_SHA256SUMS" | sha256sum -c -; \
    unzip -o "${zip}" -d /usr/local/bin; \
    rm -f "${zip}" "terraform_${TERRAFORM_VERSION}_SHA256SUMS"; \
    terraform version

# PowerShell 7 from the official GitHub release tarball.
RUN set -eux; \
    case "${TARGETARCH}" in amd64) arch=x64 ;; arm64) arch=arm64 ;; *) exit 1 ;; esac; \
    mkdir -p /opt/microsoft/powershell; \
    curl -fsSL "https://github.com/PowerShell/PowerShell/releases/download/v${PWSH_VERSION}/powershell-${PWSH_VERSION}-linux-${arch}.tar.gz" \
      | tar -xz -C /opt/microsoft/powershell; \
    chmod +x /opt/microsoft/powershell/pwsh; \
    ln -s /opt/microsoft/powershell/pwsh /usr/local/bin/pwsh; \
    pwsh -NoLogo -NoProfile -Command '$PSVersionTable.PSVersion'

# PowerShell modules, each pinned exactly. Maester declares "any Pester" and a minimum
# Graph SDK version, so installing it pulls the newest of both. Install the pins, then
# remove any other versions dependency resolution added, and fail the build unless
# exactly one version of each module remains.
RUN pwsh -NoLogo -NoProfile -Command "\
      \$ErrorActionPreference = 'Stop'; \
      Set-PSRepository -Name PSGallery -InstallationPolicy Trusted; \
      \$pins = @{ 'Pester' = '${PESTER_VERSION}'; 'Microsoft.Graph.Authentication' = '${GRAPH_AUTH_VERSION}'; 'Maester' = '${MAESTER_VERSION}' }; \
      Install-Module -Name Pester -RequiredVersion \$pins['Pester'] -Scope AllUsers -Force -SkipPublisherCheck; \
      Install-Module -Name Microsoft.Graph.Authentication -RequiredVersion \$pins['Microsoft.Graph.Authentication'] -Scope AllUsers -Force; \
      Install-Module -Name Maester -RequiredVersion \$pins['Maester'] -Scope AllUsers -Force; \
      foreach (\$name in \$pins.Keys) { \
        Get-InstalledModule -Name \$name -AllVersions | \
          Where-Object { \$_.Version.ToString() -ne \$pins[\$name] } | \
          ForEach-Object { Uninstall-Module -Name \$name -RequiredVersion \$_.Version -Force } \
      }; \
      \$mods = Get-Module -ListAvailable -Name @(\$pins.Keys); \
      \$mods | Format-Table Name, Version; \
      foreach (\$name in \$pins.Keys) { \
        \$found = @(\$mods | Where-Object Name -eq \$name); \
        if (\$found.Count -ne 1 -or \$found[0].Version.ToString() -ne \$pins[\$name]) { throw ('module pin mismatch: ' + \$name) } \
      }"

COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project
COPY README.md ./
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev

RUN useradd --system --uid 10001 --create-home vendcraft
USER vendcraft

CMD ["vendcraft-worker"]
