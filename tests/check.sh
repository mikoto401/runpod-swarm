#!/usr/bin/env bash
set -Eeuo pipefail

bash -n \
  scripts/entrypoint.sh \
  scripts/swarmctl \
  scripts/download-official-models \
  tests/check.sh
python3 -m py_compile scripts/civdl scripts/swarm-remote scripts/install-llm-model
python3 tests/test_civdl.py
python3 tests/test_swarm_remote.py
python3 tests/test_swarmctl.py
python3 tests/test_install_llm_model.py

grep -q '^FROM runpod/comfyui:1\.4\.4-cuda12\.8$' Dockerfile
grep -q '^FROM nvidia/cuda:12\.8\.1-devel-ubuntu24\.04 AS llama-builder$' Dockerfile
grep -q '^ARG LLAMA_CPP_COMMIT=9e3b928fd$' Dockerfile
grep -q '^ARG LLAMA_CUDA_ARCHITECTURES=86;89$' Dockerfile
grep -q -- '-DGGML_CUDA=ON' Dockerfile
grep -q -- '-DLLAMA_OPENSSL=OFF' Dockerfile
grep -q '/opt/runpod-swarm/venv-llm-convert' Dockerfile
grep -q '/usr/local/lib/python3\.12/dist-packages/nvidia/cublas/lib' Dockerfile
grep -q '/usr/local/lib/python3\.12/dist-packages/nvidia/nccl/lib' Dockerfile
grep -q "ldconfig -p | grep -q 'libcublas\\\\.so\\\\.12'" Dockerfile
grep -q "ldconfig -p | grep -q 'libnccl\\\\.so\\\\.2'" Dockerfile
grep -q 'COMFY_APP="${COMFY_APP:-/opt/comfyui-baked}"' scripts/swarmctl
grep -q 'mountpoint -q /workspace' scripts/download-official-models
grep -q '\$BASE/text_encoders/qwen_3_600m\.safetensors' scripts/download-official-models
if grep -q '\$BASE/text_encoders/qwen_3_06b_base\.safetensors' scripts/download-official-models; then
  printf 'Anima text encoder must use the workflow filename qwen_3_600m.safetensors.\n' >&2
  exit 1
fi
grep -q '\$BASE/vae/QwenImage/qwen_image_vae\.safetensors' scripts/download-official-models
if grep -q '\$BASE/vae/qwen_image_vae\.safetensors' scripts/download-official-models; then
  printf 'Qwen Image VAE must use SwarmUI common-model path models/vae/QwenImage/.\n' >&2
  exit 1
fi
grep -q '1627e4c11f877b56e9cc7b21358dcb663376cde5' scripts/download-official-models
grep -q 'b641c9eb10b43f26538177aa8f0fef8b9fc2a153afd1431d0a062a84c49ce6d0' scripts/download-official-models
grep -q '\$BASE/upscale_models/2x-AnimeSharpV4_Fast_RCAN_PU\.safetensors' scripts/download-official-models
grep -q 'os.path.ismount("/workspace")' scripts/civdl
grep -q 'COPY scripts/swarm-remote /usr/local/bin/swarm-remote' Dockerfile
grep -q 'COPY scripts/install-llm-model /usr/local/bin/install-llm-model' Dockerfile
grep -q '"${PUBLIC_KEY:-}" "${SSH_PUBLIC_KEY:-}"' scripts/entrypoint.sh
grep -q -- '--exclude "$PRIVATE/output"' scripts/swarmctl
grep -q 'swarm-remote close prepare' README.md
grep -q 'swarm-remote llm start' README.md
grep -q 'exec ./src/bin/live_release/SwarmUI' scripts/swarmctl
grep -q '^    llm-start) start_llm ;;$' scripts/swarmctl
grep -q -- '--host 127.0.0.1' scripts/swarmctl
grep -q -- '--port 8080' scripts/swarmctl
grep -q '>>"\$PRIVATE/logs/llm\.log"' scripts/swarmctl
grep -q 'ln -s "$PRIVATE/output" "$output_path"' scripts/swarmctl
grep -q '76e6ccb37dc8cd448f7ecd0f1429d254b545cc41' scripts/install-llm-model
grep -q 'MINIMUM_FREE_BYTES = 65 \* 1024\*\*3' scripts/install-llm-model
grep -q 'RESUME_MINIMUM_FREE_BYTES = 12 \* 1024\*\*3' scripts/install-llm-model
grep -q '/root/runpod-swarm-build/llm' scripts/install-llm-model
grep -q '"public" / "models" / "llm"' scripts/install-llm-model
grep -q '"--mmproj"' scripts/install-llm-model
grep -q 'mountpoint' scripts/install-llm-model
grep -q '^  custom_nodes: ExtraNodes$' config/extra_model_paths.yaml
grep -q '^error_log /root/swarm-private/logs/proxy-error\.log warn;$' config/nginx.conf

if grep -Eq '>>"\$STATE/(comfy|swarm|proxy|llm)(-error)?\.log' scripts/swarmctl \
  || grep -Eq '^error_log /workspace/state/' config/nginx.conf; then
  printf 'Service logs must not be written to unencrypted persistent state.\n' >&2
  exit 1
fi

printf 'Source checks passed.\n'
