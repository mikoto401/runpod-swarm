#!/usr/bin/env bash
set -Eeuo pipefail

bash -n \
  scripts/entrypoint.sh \
  scripts/swarmctl \
  scripts/download-official-models \
  tests/check.sh
python3 -m py_compile scripts/civdl
python3 tests/test_civdl.py

grep -q '^FROM runpod/comfyui:1\.4\.4-cuda12\.8$' Dockerfile
grep -q '^COMFY_APP=/opt/comfyui-baked$' scripts/swarmctl
grep -q 'mountpoint -q /workspace' scripts/download-official-models
grep -q 'os.path.ismount("/workspace")' scripts/civdl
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
