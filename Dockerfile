# syntax=docker/dockerfile:1.7

FROM mcr.microsoft.com/dotnet/sdk:8.0.423-noble AS dotnet

FROM runpod/comfyui:1.4.4-cuda12.8

ARG SWARMUI_COMMIT=3bf165ea69c873227963073dffdb36c095063dc3

ENV DOTNET_ROOT=/usr/share/dotnet \
    DOTNET_CLI_TELEMETRY_OPTOUT=1 \
    DOTNET_NOLOGO=1 \
    PATH="/usr/share/dotnet:${PATH}"

COPY --from=dotnet /usr/share/dotnet /usr/share/dotnet

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        lsof \
        nginx-light \
        restic \
    && rm -rf /var/lib/apt/lists/* \
    && git clone https://github.com/mcmonkeyprojects/SwarmUI.git /opt/swarmui \
    && git -C /opt/swarmui checkout --detach "${SWARMUI_COMMIT}" \
    && cd /opt/swarmui \
    && ./launch-linux.sh --help >/dev/null \
    && rm -rf /opt/swarmui/.git /opt/swarmui/dlbackend \
    && find /opt/comfyui-baked/custom_nodes -mindepth 1 -maxdepth 1 -type d \
        ! -name 'ComfyUI-Manager' -exec rm -rf -- {} + \
    && python3.12 -m venv --system-site-packages /opt/runpod-swarm/venv-cu128 \
    && /opt/runpod-swarm/venv-cu128/bin/python -m ensurepip >/dev/null \
    && /opt/runpod-swarm/venv-cu128/bin/python -c \
        'import torch; print(f"PyTorch {torch.__version__}, CUDA {torch.version.cuda}")'

COPY scripts/entrypoint.sh /usr/local/sbin/runpod-swarm-entrypoint
COPY scripts/swarmctl /usr/local/lib/runpod-swarm/swarmctl
COPY scripts/civdl /usr/local/bin/civdl
COPY scripts/swarm-remote /usr/local/bin/swarm-remote
COPY scripts/download-official-models /usr/local/bin/download-official-models
COPY config/extra_model_paths.yaml /opt/runpod-swarm/extra_model_paths.yaml
COPY config/nginx.conf /opt/runpod-swarm/nginx.conf

RUN chmod 755 \
        /usr/local/sbin/runpod-swarm-entrypoint \
        /usr/local/lib/runpod-swarm/swarmctl \
        /usr/local/bin/civdl \
        /usr/local/bin/swarm-remote \
        /usr/local/bin/download-official-models \
    && for pair in \
        'swarm-open:open' \
        'swarm-save:save' \
        'swarm-close:close' \
        'swarm-status:status' \
        'swarm-start:start' \
        'swarm-stop:stop' \
        'swarm-prune:prune' \
        'vault-init:vault-init'; do \
        name="${pair%%:*}"; command="${pair#*:}"; \
        printf '#!/usr/bin/env bash\nexec /usr/local/lib/runpod-swarm/swarmctl %s "$@"\n' "$command" \
            > "/usr/local/bin/$name"; \
        chmod 755 "/usr/local/bin/$name"; \
    done \
    && test -x /opt/swarmui/src/bin/live_release/SwarmUI \
    && test -f /opt/comfyui-baked/main.py \
    && test -d /opt/swarmui/src/BuiltinExtensions/ComfyUIBackend/ExtraNodes \
    && mkdir -p /root/swarm-private/logs /run/runpod-swarm \
    && touch /run/runpod-swarm/htpasswd \
    && nginx -t -c /opt/runpod-swarm/nginx.conf \
    && rm -rf /root/swarm-private /run/runpod-swarm

EXPOSE 7801

ENTRYPOINT ["/usr/local/sbin/runpod-swarm-entrypoint"]
