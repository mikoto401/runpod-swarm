#!/usr/bin/env bash
set -Eeuo pipefail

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
    /workspace/vault

chmod 700 /root/.ssh /workspace/state /workspace/vault
ssh-keygen -A -q

if [[ -n "${PUBLIC_KEY:-}" ]]; then
    touch /root/.ssh/authorized_keys
    grep -qxF "$PUBLIC_KEY" /root/.ssh/authorized_keys 2>/dev/null \
        || printf '%s\n' "$PUBLIC_KEY" >> /root/.ssh/authorized_keys
    chmod 600 /root/.ssh/authorized_keys
fi

# Key-only SSH. RunPod's Web Terminal remains available even without PUBLIC_KEY.
sed -i \
    -e 's/^#\?PasswordAuthentication .*/PasswordAuthentication no/' \
    -e 's/^#\?PermitRootLogin .*/PermitRootLogin prohibit-password/' \
    /etc/ssh/sshd_config

/usr/sbin/sshd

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
