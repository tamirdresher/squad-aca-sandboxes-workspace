# ACA Sandbox custom image notes

These notes are for a future gated real Copilot/Squad-in-sandbox proof. Authenticated prompt proof is currently fail-closed until fresh-sandbox delete-after-run lifecycle controls and egress allowlist enforcement/verification are implemented. Keep the proof private and do not place credentials, Azure resource IDs, `.env` values, or token-bearing command lines in the image, logs, screenshots, summaries, or snapshots.

## Approved baseline

B'Elanna approved a minimal pinned Python OCI image when predictable sandbox root filesystem behavior is required. The sample workload needs `/bin/sh`, `cat`, `python3`, and writable `/workspace` inside the sandbox. Azure SDK dependencies remain on the control-plane host, not inside the sandbox.

```Dockerfile
# syntax=docker/dockerfile:1.7

# Known-good intent:
# - Python 3.11 runtime inside the sandbox
# - Debian Bookworm userland
# - /bin/sh, cat/coreutils, and python3 available
#
# TODO: replace <TODO-verified-digest> with the verified digest from your registry/build pipeline.
# Do not ship a floating tag for the gated proof.
FROM python:3.11.13-slim-bookworm@sha256:<TODO-verified-digest>

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# The sample writes under /workspace/squad-part3-northwind.
RUN set -eux; \
    python3 --version; \
    mkdir -p /workspace; \
    chmod 0777 /workspace

WORKDIR /workspace

# Keep the root filesystem alive for exec-based sandbox workflows.
CMD ["sleep", "infinity"]
```

## Known vs TODO

Known:

- Base image family: `python`
- Python version target: `3.11.13`
- OS target: `slim-bookworm`
- Runtime tools needed in the sandbox: `/bin/sh`, `cat`, `python3`, writable `/workspace`
- No Azure CLI required inside the sandbox
- No `azure-containerapps-sandbox` Python package required inside the sandbox
- Control-plane host packages already used by this repo: `azure-containerapps-sandbox>=0.1.0b1`, `azure-identity>=1.16.0,<1.26.0`

TODO before live proof:

- Resolve `sha256:<TODO-verified-digest>` from the actual image digest used in the registry.
- Choose the ACR name, repository, and immutable tag.
- Register/import the OCI image as an ACA Sandbox disk image using the current preview-supported mechanism. Do not guess SDK or CLI command names.
- Replace `disk="ubuntu"` only with the verified sandbox disk image name or ID returned by that registration/import mechanism.

## Build/push pattern

Use an immutable tag plus digest verification:

```powershell
$acr = '<acr-name>.azurecr.io'
$image = "$acr/squad/aca-sandbox-python:3.11.13-bookworm-20260607"

docker build -t $image .
docker push $image
docker inspect --format='{{index .RepoDigests 0}}' $image
```

Then use the resulting digest-pinned reference when registering/importing the ACA Sandbox disk image.

## Caveats

- ACA Sandboxes are preview; Python SDK and CLI surfaces may change.
- Users need `Container Apps SandboxGroup Data Owner`.
- Disk images are scoped to the sandbox group.
- Private registry pull and managed identity image pull may require preview feature flags.
- Keep egress default-deny.
- Do not enable authenticated prompt proof until egress is default-deny with an explicit Copilot/GitHub allowlist that this sample can enforce and verify.
- Snapshot restore inherits resource tier, environment, entrypoint, and command from the snapshot.
- Current sample notes that snapshot restore rejects labels/env/volumes/ports/egress policy with `snapshot_id`; keep the preconfigured-egress acknowledgement gate.
