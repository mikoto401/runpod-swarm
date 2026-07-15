# RunPod Swarm image

Reusable SwarmUI front end on RunPod's official ComfyUI Pod image. The image
contains software only. Models and the encrypted Restic repository stay on the
RunPod network volume; decrypted private data exists only in the temporary Pod
container.

## Image contents

- Base: `runpod/comfyui:1.4.4-cuda13.0`
- SwarmUI pinned to commit `3bf165ea69c873227963073dffdb36c095063dc3`
- .NET SDK/runtime 8.0.423
- Restic and the lifecycle/download commands
- An ephemeral Basic Auth proxy in front of SwarmUI
- Official ComfyUI Manager only; the other nodes bundled by the base are removed

No models, API tokens, vault password, registry token, or vault data are copied
into the image.

## Publish to GHCR

Create a public GitHub repository named `runpod-swarm`, push this directory, and
push the tag `v1.0.0`. GitHub Actions publishes:

```text
ghcr.io/OWNER/runpod-swarm:v1.0.0
```

After the first build, set the GHCR package visibility to Public. Keep the
RunPod template itself private.

## RunPod template

- Container image: `ghcr.io/OWNER/runpod-swarm:v1.0.0`
- Container disk: 50 GB
- Persistent volume disk: 0 GB
- HTTP ports: `7801`
- TCP ports: `22`
- Do not expose `8188` or `8080`
- Leave the container start command empty

Attach the existing network volume when deploying the Pod. It mounts at
`/workspace`.

## First custom Pod

```bash
swarm-open
```

`swarm-open` prints a disposable username and password for the HTTPS URL. Only
the password hash exists in the container; the plaintext UI password is shown
once and is unrelated to the vault password. SwarmUI itself binds only to
localhost behind this proxy.

On the one-time SwarmUI wizard, skip model downloads and backend installation.
After the wizard, add a ComfyUI API-by-URL backend pointing to:

```text
http://127.0.0.1:8188
```

Set SwarmUI's model configuration to use the public and private model roots.
The SwarmUI data directory is inside the encrypted vault, so this setup persists
after `swarm-close` and does not repeat on future Pods.

## Normal lifecycle

```bash
swarm-open
swarm-status
swarm-save
swarm-close
```

Do not terminate a Pod until `swarm-close` prints `SAFE TO TERMINATE POD`.
