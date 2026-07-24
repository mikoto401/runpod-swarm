#!/usr/bin/env bash
set -Eeuo pipefail

if ! command -v mountpoint >/dev/null || ! mountpoint -q /workspace; then
    printf 'WARNING: /workspace is not a separate mount. Attach the RunPod network volume before storing persistent data.\n'
fi

mkdir -p \
    /run/sshd \
    /root/.ssh \
    /workspace/public/models/checkpoints \
    /workspace/public/models/diffusion_models \
    /workspace/public/models/embeddings \
    /workspace/public/models/text_encoders \
    /workspace/public/models/controlnet \
    /workspace/public/models/upscale_models \
    /workspace/public/models/vae \
    /workspace/public/lora \
    /workspace/state \
    /workspace/vault \
    /run/runpod-swarm/remote/jobs \
    /run/runpod-swarm/remote/transfers

chmod 700 /root/.ssh /workspace/state /workspace/vault /run/runpod-swarm/remote
ssh-keygen -A -q

touch /root/.ssh/authorized_keys
for provided_keys in "${PUBLIC_KEY:-}" "${SSH_PUBLIC_KEY:-}"; do
    while IFS= read -r public_key; do
        [[ -n "$public_key" ]] || continue
        grep -qxF "$public_key" /root/.ssh/authorized_keys 2>/dev/null \
            || printf '%s\n' "$public_key" >> /root/.ssh/authorized_keys
    done <<<"$provided_keys"
done
chmod 600 /root/.ssh/authorized_keys

# Key-only SSH regardless of base-image config (command-line options override
# sshd_config and its includes). RunPod's Web Terminal remains available.
/usr/sbin/sshd \
    -o PasswordAuthentication=no \
    -o KbdInteractiveAuthentication=no \
    -o PermitRootLogin=prohibit-password

cat <<'EOF'
RunPod Swarm image ready.
ComfyUI and SwarmUI are intentionally stopped while the private vault is locked.
Run: swarm-open
EOF

terminate() {
    /usr/local/lib/runpod-swarm/swarmctl stop >/dev/null 2>&1 || true
    exit 0
}
trap terminate TERM INT

while :; do
    sleep 3600 &
    wait "$!"
done
