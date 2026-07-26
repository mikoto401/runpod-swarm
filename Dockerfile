# syntax=docker/dockerfile:1.7

FROM mcr.microsoft.com/dotnet/sdk:8.0.423-noble AS dotnet

FROM nvidia/cuda:12.8.1-devel-ubuntu24.04 AS llama-builder

ARG LLAMA_CPP_COMMIT=9e3b928fd
ARG LLAMA_CUDA_ARCHITECTURES=86;89

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        build-essential \
        ca-certificates \
        cmake \
        git \
        ninja-build \
    && rm -rf /var/lib/apt/lists/* \
    && git clone https://github.com/ggml-org/llama.cpp.git /src/llama.cpp \
    && git -C /src/llama.cpp checkout --detach "${LLAMA_CPP_COMMIT}" \
    && cmake -S /src/llama.cpp -B /src/llama.cpp/build -G Ninja \
        -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_CUDA_ARCHITECTURES="${LLAMA_CUDA_ARCHITECTURES}" \
        -DGGML_CUDA=ON \
        -DBUILD_SHARED_LIBS=OFF \
        -DLLAMA_CURL=OFF \
        -DLLAMA_BUILD_TESTS=OFF \
        -DLLAMA_BUILD_EXAMPLES=OFF \
        -DLLAMA_BUILD_TOOLS=ON \
        -DLLAMA_BUILD_SERVER=ON \
        -DLLAMA_BUILD_WEBUI=OFF \
        -DLLAMA_OPENSSL=OFF \
    && cmake --build /src/llama.cpp/build \
        --target llama-server llama-quantize \
    && mkdir -p /opt/llama-convert \
    && tar -C /src/llama.cpp \
        --exclude=.git \
        --exclude=build \
        -cf - . \
        | tar -C /opt/llama-convert -xf -

FROM runpod/comfyui:1.4.4-cuda12.8

ARG SWARMUI_COMMIT=3bf165ea69c873227963073dffdb36c095063dc3

ENV DOTNET_ROOT=/usr/share/dotnet \
    DOTNET_CLI_TELEMETRY_OPTOUT=1 \
    DOTNET_NOLOGO=1 \
    PATH="/usr/share/dotnet:${PATH}"

COPY --from=dotnet /usr/share/dotnet /usr/share/dotnet
COPY --from=llama-builder /src/llama.cpp/build/bin/llama-server /usr/local/bin/llama-server
COPY --from=llama-builder /src/llama.cpp/build/bin/llama-quantize /usr/local/bin/llama-quantize
COPY --from=llama-builder /opt/llama-convert /opt/llama.cpp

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
        'import torch; print(f"PyTorch {torch.__version__}, CUDA {torch.version.cuda}")' \
    && python3.12 -m venv --system-site-packages /opt/runpod-swarm/venv-llm-convert \
    && /opt/runpod-swarm/venv-llm-convert/bin/python -m ensurepip >/dev/null \
    && /opt/runpod-swarm/venv-llm-convert/bin/pip install --no-cache-dir \
        -r /opt/llama.cpp/requirements.txt \
    && /opt/runpod-swarm/venv-llm-convert/bin/pip install --no-cache-dir \
        --upgrade 'transformers>=5,<6' \
    && printf '%s\n' \
        '/usr/local/lib/python3.12/dist-packages/nvidia/cublas/lib' \
        '/usr/local/lib/python3.12/dist-packages/nvidia/nccl/lib' \
        > /etc/ld.so.conf.d/runpod-python-nvidia.conf \
    && ldconfig \
    && ldconfig -p | grep -q 'libcublas\.so\.12' \
    && ldconfig -p | grep -q 'libnccl\.so\.2'

COPY scripts/entrypoint.sh /usr/local/sbin/runpod-swarm-entrypoint
COPY scripts/swarmctl /usr/local/lib/runpod-swarm/swarmctl
COPY scripts/civdl /usr/local/bin/civdl
COPY scripts/swarm-remote /usr/local/bin/swarm-remote
COPY scripts/download-official-models /usr/local/bin/download-official-models
COPY scripts/install-llm-model /usr/local/bin/install-llm-model
COPY config/extra_model_paths.yaml /opt/runpod-swarm/extra_model_paths.yaml
COPY config/nginx.conf /opt/runpod-swarm/nginx.conf

RUN chmod 755 \
        /usr/local/sbin/runpod-swarm-entrypoint \
        /usr/local/lib/runpod-swarm/swarmctl \
        /usr/local/bin/civdl \
        /usr/local/bin/swarm-remote \
        /usr/local/bin/download-official-models \
        /usr/local/bin/install-llm-model \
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
    && test -x /usr/local/bin/llama-server \
    && test -x /usr/local/bin/llama-quantize \
    && test -f /opt/llama.cpp/convert_hf_to_gguf.py \
    && test -f /opt/comfyui-baked/main.py \
    && test -d /opt/swarmui/src/BuiltinExtensions/ComfyUIBackend/ExtraNodes \
    && mkdir -p /root/swarm-private/logs /run/runpod-swarm \
    && touch /run/runpod-swarm/htpasswd \
    && nginx -t -c /opt/runpod-swarm/nginx.conf \
    && rm -rf /root/swarm-private /run/runpod-swarm

EXPOSE 7801

ENTRYPOINT ["/usr/local/sbin/runpod-swarm-entrypoint"]
