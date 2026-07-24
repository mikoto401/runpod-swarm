# RunPod Swarm image

Reusable SwarmUI front end on RunPod's official ComfyUI Pod image. The image
owns the applications and CUDA/Python environment. A RunPod network volume owns
the public models and encrypted Restic repository. Decrypted private data exists
only on the temporary Pod container disk while the vault is open.

## Image contents

- Base: `runpod/comfyui:1.4.4-cuda12.8`
- SwarmUI pinned to commit `3bf165ea69c873227963073dffdb36c095063dc3`
- .NET SDK/runtime 8.0.423
- Image-local ComfyUI and CUDA 12.8 Python environment
- SwarmUI core ComfyUI nodes and the official ComfyUI Manager
- Restic and the lifecycle/download commands
- An ephemeral Basic Auth proxy in front of SwarmUI

No models, API tokens, vault password, registry token, decrypted data, or vault
data are copied into the image.

## Next image

```text
ghcr.io/mikoto401/runpod-swarm:v1.0.8
```

This tag is created only after the source checks pass. The GHCR package is
public, so RunPod does not need registry credentials. Keep the RunPod template
itself private.

## Storage layout

```text
/workspace/                         # persistent RunPod network volume
  public/                           # intentionally unencrypted
    models/
      checkpoints/
      controlnet/
      diffusion_models/
      embeddings/
      text_encoders/
      upscale_models/
      vae/
    lora/
  vault/                            # encrypted Restic repository
  state/                            # non-secret lifecycle status and PID files

/root/swarm-private/                # temporary decrypted container storage
  models/
  lora/
  input/
  output/                           # temporary results; never backed up
  comfy-user/
  swarm-data/                       # SwarmUI settings and backend configuration
  logs/                             # private application logs
```

The image ignores the legacy `/workspace/runpod-slim/ComfyUI` directory. Do not
delete that legacy copy until the new image passes its first real generation.

## RunPod template

- Container image: `ghcr.io/mikoto401/runpod-swarm:v1.0.8`
- Container disk: 50 GB
- Persistent volume disk: 0 GB
- HTTP ports: `7801`
- TCP ports: `22`
- Do not expose `8188`, `7802`, or `8080`
- Leave the container start command empty

Attach the network volume when deploying the Pod. It must mount at `/workspace`.
The lifecycle and download commands verify that `/workspace` is a separate
mount, but Linux cannot prove from that check alone that it is the intended
RunPod network volume. Confirm the attached volume in the RunPod deployment UI.

RunPod account SSH keys are accepted through its injected `PUBLIC_KEY` value.
The image also accepts the per-Pod `SSH_PUBLIC_KEY` override. Only public keys
belong in these values; never add a private key to the template.

## First custom Pod

Initialize a new vault once. Skip this command when `/workspace/vault/config`
already exists.

```bash
vault-init
swarm-open
```

`swarm-open` prints a disposable username and password for the HTTPS proxy URL.
The plaintext UI password is shown once and is unrelated to the vault password.
SwarmUI itself binds only to `127.0.0.1:7802`; ComfyUI binds only to
`127.0.0.1:8188`.

On the one-time SwarmUI wizard, skip model downloads and backend installation.
After the wizard, add a **ComfyUI API By URL** backend with this address:

```text
http://127.0.0.1:8188
```

Use these SwarmUI path settings:

```text
ModelRoot:      /workspace/public;/root/swarm-private
SDModelFolder:  models/checkpoints;models/diffusion_models
SDLoraFolder:   lora
SDVAEFolder:    models/vae
SDClipFolder:   models/text_encoders
SDEmbeddingFolder: models/embeddings
SDControlNetsFolder: models/controlnet
OutputPath:     Output
```

Keep `OutputPath` at `Output`. The image replaces `/opt/swarmui/Output` with a
link to `/root/swarm-private/output`. Generated results remain on temporary Pod
disk until the local controller transfers and verifies them; `output/` is
excluded from every Restic snapshot. SwarmUI settings persist in the vault, so
the wizard and backend setup do not repeat on later Pods.

## Normal lifecycle

```bash
swarm-open
swarm-status
swarm-close
```

`swarm-close` is safe only when the output directory is already empty. When
outputs exist it stops the services and refuses to close. The normal remote
workflow uses `swarm-remote close prepare`, transfers and verifies every file on
the PC, then uses `swarm-remote close commit`. Do not terminate a Pod until the
result contains `safeToTerminate: true` or the legacy command prints:

```text
SAFE TO TERMINATE POD
```

`swarm-save` makes a best-effort snapshot while applications are running, but
always excludes `output/`. The first successful remote close of an older vault
creates a verified output-free snapshot, forgets the older restore points, and
prunes their historical output data. Run `swarm-prune` occasionally afterward
to apply the normal retention policy.

If the disposable UI password is lost while the vault remains open, run:

```bash
swarm-stop
swarm-start
```

## Downloads

Download and verify the initial public model set:

```bash
download-official-models
```

This installs Illustrious XL, Anima's diffusion model/text encoder/VAE, and the
SafeTensor `2x-AnimeSharpV4_Fast_RCAN_PU` upscaler. Every URL is pinned to a
specific source revision and every completed file must match its pinned
SHA-256 checksum before installation.

Download a Civitai resource after reviewing the model-version ID. Every scope
accepts only `.safetensors` files with successful Civitai pickle and virus scans:

```bash
civdl public-model MODEL_VERSION_ID
civdl public-diffusion-model MODEL_VERSION_ID
civdl public-lora MODEL_VERSION_ID
civdl private-model MODEL_VERSION_ID
civdl private-lora MODEL_VERSION_ID
civdl public-vae MODEL_VERSION_ID
civdl public-embedding MODEL_VERSION_ID
civdl public-controlnet MODEL_VERSION_ID
civdl public-upscaler MODEL_VERSION_ID
```

Replace `public-` with `private-` for encrypted storage. Private downloads
require an open vault. Interrupted downloads are resumable. Public assets do not
require a Civitai API key. Modelroom sends a saved key through SSH stdin when one
is available; restricted assets report that a key is required when none was
provided. The key is never stored on the Pod. After installing the verified
SafeTensor, `civdl` also creates a SwarmUI `.swarm.json` sidecar containing the
Civitai title, description, creator, trigger words, tags, date, and source URL,
and downloads one trusted preview image. Existing sidecars and previews are
preserved so user edits are never overwritten.

## Remote control

`swarm-remote` is the fixed JSON command surface intended for a local Express
controller over encrypted SSH. It supports status, four concurrent queued
Civitai downloads, cancellation, installed-asset inventory and targeted
removal, stack lifecycle, and two-phase verified output transfer. Secrets are
read from SSH stdin and job/transfer metadata stays on temporary container disk.

The exact Express route contract and transfer sequence are maintained in
Modelroom's authoritative `docs/modelroom-pod-integration.md`.

## Security boundary

The network-volume repository is encrypted while locked, and the vault password
is never stored in the image or volume. During `swarm-open`, the password and
decrypted files necessarily exist inside the Pod long enough to restore and use
them. This protects data at rest; it cannot protect an active Pod from a
malicious cloud host with access to container memory.
