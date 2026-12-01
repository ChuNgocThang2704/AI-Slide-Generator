# Current deployment (VM with HTTPS)

Host: `datn@72.155.73.119`; directory: `/opt/pslide`. Vercel serves the frontend (`pslide.vercel.app`, `lecgen.vercel.app`)
and forwards `/api` and `/outputs` to `https://72-155-73-119.sslip.io` (Caddy, certificate renewed by itself; `SITE_ADDRESS` in `.env`).

```sh
cd /opt/pslide
sudo docker compose -p pslide -f docker-compose.yml -f docker-compose.azure.yml -f docker-compose.vm.yml --parallel 1 up -d --build
sudo docker compose -p pslide -f docker-compose.yml -f docker-compose.azure.yml -f docker-compose.vm.yml restart api-gateway
```

A new database creates an admin with the default password: change it before starting Caddy.
The previous deployment is described below.

# Azure deployment

Host: `datn@20.196.66.24`; directory: `/opt/demodoan`.
Website: `http://20.196.66.24/` (Nginx serves the built frontend and proxies `/api/` to the gateway).

```sh
cd /opt/demodoan
sudo docker compose -f docker-compose.yml -f docker-compose.azure.yml up -d
sudo docker compose -f docker-compose.yml -f docker-compose.azure.yml ps
sudo docker compose -f docker-compose.yml -f docker-compose.azure.yml logs -f --tail 100 ai-service ai-worker document-service
```

Build frontend with `VITE_API_BASE_URL=/api` and `VITE_AI_IMAGES_SAME_ORIGIN=true` before uploading `front-end/dist`.
Nginx proxies `/outputs/images/` to the AI API so browser image URLs do not depend on internal Docker hostnames.
For backend updates, run Compose with `--parallel 1 up -d --build` on this 8 GB host.
The Azure override limits Java heap/container memory and binds database ports to loopback.
Docker is enabled on boot; containers use `restart: unless-stopped`.

This deployment initializes new databases; it does not migrate existing local data.
AI provider settings are loaded from `ai-service/app/.env`; model availability is independent of container health.
After changing that file, recreate both AI services with the Compose command above.
Port 80 is externally reachable. Port 5173 is also published by Docker but requires an Azure network rule if needed.

## Operations notes

- **Restart `api-gateway` after recreating a Java service** (`document-service`, `template-service`, ...). The gateway
  resolves a service name once and keeps the container address it got, so after the service is recreated with a new
  address every request to it fails with 500 (`Connection refused: document-service/172.18.x.x`) until the gateway
  is restarted: `docker compose ... restart api-gateway`.
- `ai-service` and `ai-worker` are **separate images**: rebuild both after changing `ai-service/`.
- nginx resolves `ai-service` / `api-gateway` through Docker's DNS (`resolver 127.0.0.11`), so recreating those
  containers no longer leaves nginx pointing at a stale address (which showed up as 502 on `/outputs/images/`).
- The host has a 2 GB swapfile (`/swapfile`, enabled in `/etc/fstab`).
