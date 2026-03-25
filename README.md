# CTFd Multi-Instance Deploy

Deploy multiple isolated [CTFd](https://github.com/CTFd/CTFd) instances from a single repository using Docker Compose profiles.

Each instance gets its own SQLite database, upload directory, and log directory. A shared Redis cache is used for sessions (with per-instance database isolation). An nginx reverse proxy configuration is generated so every instance is reachable under a subpath (`/<base>/<name>/`).

## Quick Start

```bash
# 1. Clone this repo
git clone <repo-url> && cd ctf_deploy_2

# 2. Install Python dependencies
pip install -r requirements.txt

# 3. Edit config.yaml — set admin credentials, instance names, ports, etc.
$EDITOR config.yaml

# 4. Run the full setup (clone CTFd, generate configs, start containers,
#    and auto-configure each instance)
./update.sh --setup
```

That's it. CTFd instances are now running and configured:

| Instance | URL |
|---|---|
| default | `http://localhost:9000/ctfd/default/` |
| spring | `http://localhost:9001/ctfd/spring/` |

Log in with the admin credentials from `config.yaml`. Each instance also has a
pre-generated **API token** (`PRESET_ADMIN_TOKEN`) printed during generation —
you can use it immediately for API access without logging into the web UI.

## Prerequisites

- **Docker** and **Docker Compose** (v2)
- **Python 3.10+** with `pip`
- **Git**

## Project Structure

```
.
├── config.yaml                    # Main configuration (instances, setup, CTFd revision, nginx)
├── ctfd-service.template.yaml     # Jinja2 template for each CTFd Docker service
├── nginx-ctfd.template.conf       # Jinja2 template for each nginx location block
├── generate_compose.py            # Reads config + templates, generates compose & nginx files
├── setup.py                       # Auto-configure CTFd instances (admin, name, mode, theme)
├── update.sh                      # Full update: pull CTFd, generate, start, (setup)
├── start.sh                       # Start instances
├── stop.sh                        # Stop instances
├── reset.sh                       # Stop + wipe instance data
├── requirements.txt               # Python dependencies (jinja2, pyyaml, requests)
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
    setup:                         # per-instance setup config
      admin:
        name: admin
        email: admin@ctf.local
        password: changeme123
      ctf_name: Default CTF
      ctf_description: Default CTFd instance
      mode: users
      theme: core-beta
  - name: spring
    port: 9001
    setup:
      admin:
        name: admin
        email: admin@spring.ctf
        password: springpass456
      ctf_name: Spring CTF
      ctf_description: Spring CTF event
      mode: users
      theme: core-beta
```

### Instances

Each instance entry requires:

| Field | Description |
|---|---|
| `name` | Unique identifier. Becomes the Docker service name (`ctfd-<name>`), Compose profile, data directory, and URL path segment. |
| `port` | Host port mapped to CTFd's internal port 8000. |
| `setup` | *(optional)* Per-instance setup config — admin account, CTF name, mode, theme. Omit to use the web setup wizard manually. |

The following are **auto-assigned** by the generator (no need to declare them):

- **`redis_db`** — Assigned by instance index (0, 1, 2, …) to isolate Redis data between instances.
- **`APPLICATION_ROOT`** — Set to `/<base>/<name>` for reverse proxy support.
- **`PRESET_ADMIN_TOKEN`** — A random API token generated per instance and injected into the CTFd container. After setup completes, this token can be used immediately for API access (`Authorization: Token <token>`).
- **`PRESET_ADMIN_NAME/EMAIL/PASSWORD`** — Injected from `setup.admin.*` so CTFd recognises the token holder as the admin.

### Setup section

Each instance can have its own `setup` block with admin credentials and CTF settings.
The setup is applied **once** per instance — if an instance has already been configured
(setup wizard completed), it is skipped.

| Field | Description | Default |
|---|---|---|
| `setup.admin.name` | Admin username | `admin` |
| `setup.admin.email` | Admin email | `admin@ctf.local` |
| `setup.admin.password` | Admin password | — *(required)* |
| `setup.ctf_name` | Event name displayed in CTFd | *(instance name)* |
| `setup.ctf_description` | Event description | `""` |
| `setup.mode` | CTFd mode: `users` or `teams` | `users` |
| `setup.theme` | CTFd theme name | `core-beta` |

### PRESET_ADMIN_TOKEN — Pre-generated API token

Each CTFd instance is started with a `PRESET_ADMIN_TOKEN` environment variable.
This is a CTFd feature that:

1. **Auto-creates the admin user** (from `PRESET_ADMIN_NAME/EMAIL/PASSWORD`) the
   first time the token is used for an API call.
2. **Provides immediate API access** — no need to log into the web UI to generate
   a token from Settings → Access Tokens.

The token is printed by `generate_compose.py` and by `setup.py` after each instance
is configured. Use it with `curl` or any HTTP client:

```bash
curl -H "Authorization: Token ctfd_abc123..." \
     http://localhost:9000/ctfd/default/api/v1/users/me
```

Tokens are **regenerated** every time `generate_compose.py` runs. If you need a
stable token, you can hard-code one in the `docker-compose.yaml` environment or
generate a permanent token from the CTFd web UI after setup.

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
./update.sh                  # pull CTFd → generate → start all
./update.sh --setup          # … + auto-configure instances via setup.py
./update.sh --setup --wait 120  # … with 120s readiness timeout per instance
./update.sh --no-start       # pull CTFd → generate only (don't start)
```

Reads `ctfd.revision` from `config.yaml`, ensures the CTFd submodule is at that revision, runs the generator, and starts all containers. With `--setup`, it also runs `setup.py` to automatically configure fresh instances.

#### `setup.py` — Auto-configure CTFd instances

```bash
python3 setup.py                  # setup all instances
python3 setup.py default spring   # setup specific instances only
python3 setup.py --wait 120       # wait up to 120s per instance
```

For each instance, the script:
1. Waits for the CTFd instance to be reachable
2. Checks if the setup wizard is still active (skips already-configured instances)
3. POSTs the admin credentials, CTF name, mode, and theme to the `/setup` endpoint
4. Prints the `PRESET_ADMIN_TOKEN` for API access

This is equivalent to filling in the CTFd setup form manually.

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

After a reset, the instance will show the CTFd setup wizard again (or be auto-configured on the next `setup.py` run).

#### `deploy_challenges.py` — Deploy challenges to instances

Requires `ctfcli` (installed automatically in `.venv/`):

```bash
# Install ctfcli in a venv (one-time)
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

# Deploy from a git repo to all instances
python3 deploy_challenges.py https://github.com/Manta-Epitech-Academy/spring_camp_ctf_challenges.git --subdir challenges

# Deploy to a specific instance only
python3 deploy_challenges.py ./my-challenges --instance default

# Re-sync existing challenges (overwrite)
python3 deploy_challenges.py https://... --subdir challenges --force

# Deploy from a local directory (no git clone)
python3 deploy_challenges.py ./local-challenges --no-clone
```

The script:
1. Clones the challenge repository (or reads a local directory)
2. Discovers all `challenge.yml` files (ctfcli-compatible format)
3. For each target instance, creates a temporary ctfcli project and installs challenges using `ctf challenge install`
4. Reads the `PRESET_ADMIN_TOKEN` from `docker-compose.yaml` for authentication
5. Skips already-existing challenges unless `--force` is passed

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
| `{{ setup_admin_name }}` | Admin name from `setup.admin.name` |
| `{{ setup_admin_email }}` | Admin email from `setup.admin.email` |
| `{{ setup_admin_password }}` | Admin password from `setup.admin.password` |
| `{{ setup_token }}` | Auto-generated `PRESET_ADMIN_TOKEN` |

### `nginx-ctfd.template.conf`

Jinja2 template for each nginx `location` block. Same variables as above. Uses `nginx_docker` to switch between `localhost:<port>` (host nginx) and `ctfd-<name>:8000` (Docker nginx) for `proxy_pass`.
