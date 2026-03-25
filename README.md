# CTFd Multi-Instance Deploy

Deploy multiple isolated [CTFd](https://github.com/CTFd/CTFd) instances from a single repository using Docker Compose profiles.

Each instance gets its own SQLite database, upload directory, and log directory. A shared Redis cache is used for sessions (with per-instance database isolation). An nginx reverse proxy configuration is generated so every instance is reachable under a subpath (`/<base>/<name>/`).

## Quick Start

```bash
# 1. Clone this repo
git clone <repo-url> && cd ctf_deploy_2

# 2. Install Python dependencies
pip install -r requirements.txt

# 3. Run the full setup (clone CTFd, generate configs, start containers)
./update.sh
```

That's it. CTFd is now running at `http://localhost:9000/ctfd/default/` (default instance).

## Prerequisites

- **Docker** and **Docker Compose** (v2)
- **Python 3.10+** with `pip`
- **Git**

## Project Structure

```
.
├── config.yaml                    # Main configuration (instances, CTFd revision, nginx)
├── ctfd-service.template.yaml     # Jinja2 template for each CTFd Docker service
├── nginx-ctfd.template.conf       # Jinja2 template for each nginx location block
├── generate_compose.py            # Reads config + templates, generates compose & nginx files
├── update.sh                      # Full update: pull CTFd, generate, start
├── start.sh                       # Start instances
├── stop.sh                        # Stop instances
├── reset.sh                       # Stop + wipe instance data
├── requirements.txt               # Python dependencies (jinja2, pyyaml)
├── CTFd/                          # CTFd git submodule (checked out by update.sh)
└── .data/                         # Runtime data (gitignored)
    ├── default/                   #   Per-instance: db/, uploads/, logs/
    ├── spring/
    └── redis/                     #   Shared Redis data
```

### Generated files (gitignored)

| File | Description |
|---|---|
| `docker-compose.yaml` | Compose file with all CTFd services, Redis, and optionally nginx |
| `nginx-ctfd.conf` | nginx location blocks — includable in a host nginx `server {}` |
| `nginx.conf` | Full nginx wrapper config (only when Docker nginx is enabled) |

## Configuration

All configuration lives in `config.yaml`:

```yaml
general:
  base: ctfd             # URL prefix: instances are served at /<base>/<name>/

ctfd:
  revision: d6fc367      # Git ref (tag, branch, or commit hash) to check out

nginx:
  enabled: false         # Set true to add an nginx container to docker-compose
  port: 80               # Host port for the nginx container

instances:
  - name: default
    port: 9000
  - name: spring
    port: 9001
  # - name: summer
  #   port: 9002
```

### Instances

Each instance entry requires:

| Field | Description |
|---|---|
| `name` | Unique identifier. Becomes the Docker service name (`ctfd-<name>`), Compose profile, data directory, and URL path segment. |
| `port` | Host port mapped to CTFd's internal port 8000. |

The following are **auto-assigned** by the generator (no need to declare them):

- **`redis_db`** — Assigned by instance index (0, 1, 2, …) to isolate Redis data between instances.
- **`APPLICATION_ROOT`** — Set to `/<base>/<name>` for reverse proxy support.

### Changing the CTFd version

Edit `ctfd.revision` in `config.yaml` and re-run:

```bash
./update.sh
```

This fetches from the CTFd remote, checks out the new revision, regenerates configs, and restarts all containers.

## Usage

### Scripts

#### `update.sh` — Full update cycle

```bash
./update.sh              # pull CTFd → generate → start all
./update.sh --no-start   # pull CTFd → generate only
```

Reads `ctfd.revision` from `config.yaml`, ensures the CTFd submodule is at that revision, runs the generator, and starts all containers.

#### `start.sh` — Start instances

```bash
./start.sh               # start all instances
./start.sh default       # start only "default"
./start.sh spring fall   # start specific instances
```

#### `stop.sh` — Stop instances

```bash
./stop.sh                # stop all instances
./stop.sh spring         # stop only "spring"
```

#### `reset.sh` — Stop and wipe data

```bash
./reset.sh               # stop all + delete all .data/
./reset.sh spring        # stop + delete only .data/spring/
```

After a reset, the instance will show the CTFd setup wizard again.

### Generator

```bash
python3 generate_compose.py            # generate docker-compose.yaml + nginx-ctfd.conf
python3 generate_compose.py --check    # validate config without writing files
```

The `--check` flag validates the config and reports:
- Missing required fields
- Duplicate instance names
- Port conflicts between instances
- nginx port clashing with an instance port

## Nginx Reverse Proxy

Each CTFd instance is served under `/<base>/<name>/` (e.g. `/ctfd/default/`, `/ctfd/spring/`). The generator produces `nginx-ctfd.conf` with the appropriate `location` blocks.

### Option A: Host nginx (default)

When `nginx.enabled` is `false`, the generated location blocks proxy to `localhost:<port>`:

```nginx
# In your existing nginx server {} block:
server {
    listen 80;
    include /path/to/nginx-ctfd.conf;
}
```

### Option B: Docker nginx

Set `nginx.enabled: true` in `config.yaml` and regenerate. This adds an `nginx:alpine` service to `docker-compose.yaml` that automatically mounts the generated configs. The location blocks proxy via Docker's internal network (`http://ctfd-<name>:8000/...`).

## Architecture

```
                    ┌─────────────────────────────────┐
                    │           nginx                  │
                    │  /ctfd/default/ → ctfd-default   │
                    │  /ctfd/spring/  → ctfd-spring    │
                    └──────┬──────────────┬────────────┘
                           │              │
              ┌────────────▼──┐    ┌──────▼────────────┐
              │ ctfd-default  │    │   ctfd-spring      │
              │ port 9000     │    │   port 9001        │
              │ SQLite (own)  │    │   SQLite (own)     │
              │ Redis db 0    │    │   Redis db 1       │
              └───────┬───────┘    └───────┬────────────┘
                      │                    │
                      └────────┬───────────┘
                               │
                        ┌──────▼──────┐
                        │    Redis    │
                        │  (shared)   │
                        └─────────────┘
```

- **SQLite** — Each instance has its own database file at `.data/<name>/db/ctfd.db`. Not shared.
- **Redis** — Shared Redis server, but each instance uses a separate database number (`/0`, `/1`, …) for session and cache isolation.
- **Volumes** — All persistent data is under `.data/<name>/` in this repo directory. Not shared between instances.

## Customizing Templates

### `ctfd-service.template.yaml`

Jinja2 template for each CTFd Docker Compose service. Available variables:

| Variable | Source |
|---|---|
| `{{ name }}` | Instance name from `config.yaml` |
| `{{ port }}` | Instance port from `config.yaml` |
| `{{ base }}` | URL base from `general.base` |
| `{{ redis_db }}` | Auto-assigned index |
| `{{ nginx_docker }}` | `true` if Docker nginx is enabled |

### `nginx-ctfd.template.conf`

Jinja2 template for each nginx `location` block. Same variables as above. Uses `nginx_docker` to switch between `localhost:<port>` (host nginx) and `ctfd-<name>:8000` (Docker nginx) for `proxy_pass`.
