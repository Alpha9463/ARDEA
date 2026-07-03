# OCI hosting — Always-Free Ampere A1 (ap-sydney-1)

Provisioning automation for the live demo host. Everything is parameterised —
no OCIDs or keys live in this directory; identity comes from your local
`~/.oci/config` and resources are found by display-name.

| Script | Does |
|---|---|
| `launch.sh` | Launch (or find) the `ardea-live` A1 instance. Retries the chronic **"Out of host capacity"** error with backoff (`MAX_TRIES=40`, `RETRY_SLEEP=180`, longer after a 429). Shape via `OCPUS`/`MEM_GB` env (default 2 OCPU / 12 GB — smaller shapes provision far more reliably than the 4/24 free ceiling). |
| `watch.sh` | Loop `launch.sh` unattended until capacity is found. |
| `cloud-init.yaml` | First-boot: Docker + compose, clone, bring the stack up. |
| `deploy.sh` | Push the current checkout to the instance and restart the stack. |
| `docker-compose.override.yml` | Host-specific overrides for the deployed stack. |

## Manual prerequisites (one-time)

1. **OCI CLI auth**: `oci setup config` (the scripts read the tenancy from
   `~/.oci/config`; resources live in the root compartment).
2. **SSH key** at `~/.ssh/ardea` / `~/.ssh/ardea.pub`.
3. **Network** (already built in ap-sydney-1): a VCN with subnet named
   `ardea-subnet`; security list must allow ingress `22`, `8000` (API) and
   `5173`/`80` (UI).
4. Ubuntu 22.04 aarch64 image is auto-selected for `VM.Standard.A1.Flex`.

## Demo-day plan B

A1 capacity in ap-sydney-1 is intermittent. If `watch.sh` hasn't landed an
instance before the session: run the stack locally (`make up`) and expose it
with a tunnel (`cloudflared tunnel --url http://localhost:5173`), or launch a
small paid x86 shape with the same cloud-init. The engine itself is
arm64-clean; images cross-build via the `workflow_dispatch` arm64 job in CI.
