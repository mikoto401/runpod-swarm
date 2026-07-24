#!/usr/bin/env bash
set -Eeuo pipefail

bash -n \
  scripts/entrypoint.sh \
  scripts/swarmctl \
  scripts/download-official-models \
  tests/check.sh
python3 -m py_compile scripts/civdl scripts/swarm-remote
python3 tests/test_civdl.py
python3 tests/test_swarm_remote.py
python3 tests/test_swarmctl.py

grep -q '^FROM runpod/comfyui:1\.4\.4-cuda12\.8$' Dockerfile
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
grep -q '"${PUBLIC_KEY:-}" "${SSH_PUBLIC_KEY:-}"' scripts/entrypoint.sh
grep -q -- '--exclude "$PRIVATE/output"' scripts/swarmctl
grep -q 'swarm-remote close prepare' README.md
grep -q 'exec ./src/bin/live_release/SwarmUI' scripts/swarmctl
grep -q 'ln -s "$PRIVATE/output" "$output_path"' scripts/swarmctl
grep -q '^  custom_nodes: ExtraNodes$' config/extra_model_paths.yaml
grep -q '^error_log /root/swarm-private/logs/proxy-error\.log warn;$' config/nginx.conf

if grep -Eq '>>"\$STATE/(comfy|swarm|proxy)(-error)?\.log' scripts/swarmctl \
  || grep -Eq '^error_log /workspace/state/' config/nginx.conf; then
  printf 'Service logs must not be written to unencrypted persistent state.\n' >&2
  exit 1
fi

printf 'Source checks passed.\n'
