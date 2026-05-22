# CTFd Multi-Instance Deploy

Deploy multiple isolated [CTFd](https://github.com/CTFd/CTFd) instances from a single repository using Docker Compose profiles.

Each instance gets its own PostgreSQL database on a shared Postgres server, plus its own upload directory and log directory. A shared Redis cache is used for sessions (with per-instance Redis DB isolation). An nginx reverse proxy configuration is generated so every instance is reachable under a subpath (`/<base>/<name>/`) unless `application_root` overrides it.

The default `config.yaml` runs three events on separate ports with short URL prefixes:

| Instance | Port | URL prefix | `application_root` in config |
|----------|------|------------|------------------------------|
| `osint_investigator` | 9100 | http://localhost:9100/osint/ | `osint` → `/osint` in Docker |
| `spring_camp` | 9101 | http://localhost:9101/spring/ | `spring` → `/spring` |
| `unamed` | 9102 | http://localhost:9102/unamed/ | `unamed` → `/unamed` |

Challenge packs: [osint_investigator_ctf_challenges](https://github.com/Manta-Epitech-Academy/osint_investigator_ctf_challenges), [spring_camp_ctf_challenges](https://github.com/Manta-Epitech-Academy/spring_camp_ctf_challenges).

You may write `application_root` as a short name (`osint`) or a path (`/osint`); the generator normalizes it for `APPLICATION_ROOT` and for `deploy_challenges.py` / `setup.py`.

## Quick Start

```bash
# 1. Clone this repo
git clone <repo-url> && cd multi-ctfd-deploy

# 2. Install Python dependencies (and ctfcli for challenge deploy)
pip install -r requirements.txt ctfcli

# 3. Edit config.yaml if needed (ports, CTF names; passwords are auto-generated)
$EDITOR config.yaml

# 4. Full setup: CTFd @ 3.8.5, generate compose, start containers, run setup wizard
./update.sh --setup

# 5. View admin passwords (written to secrets.yaml on first generate)
./generate_compose.py --show-secrets
```

Instances after setup:

| Instance | URL |
|----------|-----|
| `osint_investigator` | http://localhost:9100/osint/ |
| `spring_camp` | http://localhost:9101/spring/ |
| `unamed` | http://localhost:9102/unamed/ |

Log in with the admin passwords from `secrets.yaml` (created on first `./generate_compose.py`). Each instance also has a pre-generated **API token** (`PRESET_ADMIN_TOKEN`) printed during generation — use it for API access without logging into the web UI.

### Deploy challenges (OSINT + Spring Camp)

Challenge repos encrypt flags with GPG. Decrypt before deploy (passphrase from your team, not committed):

```bash
# OSINT Investigator (29 challenges)
git clone https://github.com/Manta-Epitech-Academy/osint_investigator_ctf_challenges.git /tmp/osint
export GPG_PASSPHRASE='<osint-passphrase>'
cd /tmp/osint && ./decrypt.sh
cd /path/to/multi-ctfd-deploy
python3 deploy_challenges.py /tmp/osint --no-clone --subdir challenges --instance osint_investigator

# Spring Camp (22 challenges)
git clone https://github.com/Manta-Epitech-Academy/spring_camp_ctf_challenges.git /tmp/spring
export GPG_PASSPHRASE='<spring-passphrase>'
cd /tmp/spring && ./decrypt.sh
python3 deploy_challenges.py /tmp/spring --no-clone --subdir challenges --instance spring_camp --force
```

Or clone directly from GitHub (decrypt inside the temp clone if the deploy script cloned a fresh copy):

```bash
python3 deploy_challenges.py \
  https://github.com/Manta-Epitech-Academy/osint_investigator_ctf_challenges.git \
  --subdir challenges --instance osint_investigator

python3 deploy_challenges.py \
  https://github.com/Manta-Epitech-Academy/spring_camp_ctf_challenges.git \
  --subdir challenges --instance spring_camp
```

Run `decrypt.sh` in the challenge repo **before** `deploy_challenges.py` when using `--no-clone`, or decrypt after clone in the repo path you pass to the script.

## Prerequisites

- **Docker** and **Docker Compose** (v2)
- **Python 3.10+** with `pip`
- **Git**
- **GPG** — to decrypt challenge flags in the Manta-Epitech-Academy repos above
- **ctfcli** — `pip install ctfcli` (or use a venv: `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt ctfcli`)

## Project Structure

```
.
├── config.yaml                    # Instances: osint_investigator, spring_camp
├── secrets.yaml.example           # Format of gitignored secrets.yaml
├── secrets_util.py                # Password generation and secrets.yaml I/O
├── ctfd-service.template.yaml     # Jinja2 template for each CTFd Docker service
├── Dockerfile.ctfd                # CTFd image + psycopg2 for PostgreSQL
├── nginx-ctfd.template.conf       # Jinja2 template for each nginx location block
├── generate_compose.py            # Reads config + templates, generates compose & nginx files
├── deploy_challenges.py           # Push ctfcli challenge.yml packs to instances
├── setup.py                       # Auto-configure CTFd instances (admin, name, mode, theme)
├── update.sh                      # Full update: pull CTFd, generate, start, (setup)
├── start.sh                       # Start instances
├── stop.sh                        # Stop instances
├── reset.sh                       # Stop + wipe instance data
├── requirements.txt               # Python dependencies (jinja2, pyyaml, requests)
├── CTFd/                          # CTFd git submodule (checked out by update.sh)
└── .data/                         # Runtime data (gitignored)
    ├── osint_investigator/        #   uploads/, logs/
    ├── spring_camp/
    ├── postgres/                  #   Shared PostgreSQL data
    └── redis/                     #   Shared Redis data
```

### Generated files (gitignored)

| File | Description |
|------|-------------|
| `docker-compose.yaml` | Compose file with all CTFd services, PostgreSQL, Redis, and optionally nginx |
| `secrets.yaml` | Postgres and admin passwords (created by `generate_compose.py`) |
| `nginx-ctfd.conf` | nginx location blocks — includable in a host nginx `server {}` |
| `nginx.conf` | Full nginx wrapper config (only when Docker nginx is enabled) |

## Configuration

All configuration lives in `config.yaml`:

```yaml
general:
  base: ctfd

ctfd:
  revision: 3.8.5

nginx:
  enabled: false
  port: 80

postgres:
  image: postgres:16-alpine
  user: ctfd
  # password: optional — random value written to secrets.yaml if omitted

instances:
  - name: osint_investigator
    port: 9100
    application_root: osint    # → APPLICATION_ROOT=/osint
    setup:
      admin:
        name: admin
        email: admin@osint.ctf
      ctf_name: OSINT Investigator CTF
      mode: users
      theme: core

  - name: spring_camp
    port: 9101
    application_root: spring
    setup:
      admin:
        name: admin
        email: admin@spring.ctf
      ctf_name: Spring Camp CTF
      mode: users
      theme: core
```

### Instances

Each instance entry requires:

| Field | Description |
|-------|-------------|
| `name` | Unique identifier. Becomes `ctfd-<name>`, Compose profile, `.data/<name>/`, and Postgres DB `ctfd_<name>`. |
| `port` | Host port mapped to CTFd's internal port 8000. |
| `application_root` | *(optional)* URL prefix: short name (`osint`) or path (`/osint`). Omit to use `/<base>/<name>/`. |
| `setup` | *(optional)* Per-instance admin account, CTF name, mode, theme. Omit to use the web setup wizard manually. |

The following are **auto-assigned** by the generator:

- **`redis_db`** — Instance index (0 for `osint_investigator`, 1 for `spring_camp`, …).
- **`APPLICATION_ROOT`** — `/<base>/<name>` unless `application_root` is set.
- **`PRESET_ADMIN_TOKEN`** — Random API token per instance in `docker-compose.yaml`.
- **`PRESET_ADMIN_NAME/EMAIL/PASSWORD`** — From `setup.admin.*` (password from `secrets.yaml` if omitted in config).

### Setup section

| Field | Description | Default |
|-------|-------------|---------|
| `setup.admin.name` | Admin username | `admin` |
| `setup.admin.email` | Admin email | `admin@ctf.local` |
| `setup.admin.password` | Admin password | Random in `secrets.yaml`; optional override in `config.yaml` |
| `setup.ctf_name` | Event name in CTFd | *(instance name)* |
| `setup.ctf_description` | Event description | `""` |
| `setup.mode` | `users` or `teams` | `users` |
| `setup.theme` | CTFd theme | `core` |

### Secrets (`secrets.yaml`)

Passwords are **not** stored in `config.yaml` by default. On `./generate_compose.py`:

1. Missing `postgres.password` and each `setup.admin.password` get a random value (`secrets.token_urlsafe`).
2. Values are written to **`secrets.yaml`** (gitignored) and injected into `docker-compose.yaml`.
3. Re-running the generator **reuses** existing secrets so Postgres and admin logins stay stable.

Optional override in `config.yaml` (saved to `secrets.yaml` on generate):

```yaml
postgres:
  password: my-postgres-secret
instances:
  - name: spring_camp
    setup:
      admin:
        password: my-admin-secret
```

Print credentials: `./generate_compose.py --show-secrets`.

### PRESET_ADMIN_TOKEN

```bash
curl -H "Authorization: Token ctfd_abc123..." \
     http://localhost:9100/osint/api/v1/users/me
```

Tokens are **regenerated** every time `generate_compose.py` runs. For a stable token, create one in the CTFd admin UI after setup.

### Changing the CTFd version

Edit `ctfd.revision` in `config.yaml` and re-run:

```bash
./update.sh
```

## Usage

### Scripts

#### `update.sh` — Full update cycle

```bash
./update.sh                  # pull CTFd → generate → start all
./update.sh --setup          # … + auto-configure instances via setup.py
./update.sh --setup --wait 120
./update.sh --no-start       # pull CTFd → generate only
```

#### `setup.py` — Auto-configure CTFd instances

```bash
python3 setup.py
python3 setup.py osint_investigator spring_camp
python3 setup.py --wait 120
```

#### `start.sh` / `stop.sh`

```bash
./start.sh                              # all profiles
./start.sh osint_investigator spring_camp
./stop.sh spring_camp
```

#### `reset.sh` — Stop and wipe data

```bash
./reset.sh                    # all instances + shared postgres/redis under .data/
./reset.sh osint_investigator # only .data/osint_investigator/
```

#### `deploy_challenges.py` — Deploy challenge packs

Maps each instance to its GitHub repo (see [Quick Start](#deploy-challenges-osint--spring-camp)):

```bash
# One instance
python3 deploy_challenges.py \
  https://github.com/Manta-Epitech-Academy/osint_investigator_ctf_challenges.git \
  --subdir challenges --instance osint_investigator

# Re-sync flags/files after decrypt
python3 deploy_challenges.py \
  https://github.com/Manta-Epitech-Academy/spring_camp_ctf_challenges.git \
  --subdir challenges --instance spring_camp --force

# Local clone (after ./decrypt.sh)
python3 deploy_challenges.py ../osint_investigator_ctf_challenges --no-clone \
  --subdir challenges --instance osint_investigator
```

The script:

1. Clones the repo (or uses a local path with `--no-clone`)
2. Finds all `challenge.yml` files under `--subdir` (default: repo root)
3. Installs via `ctf challenge install --ignore files`, then uploads `files:` to `/files/<slug>/<filename>`
4. Authenticates with `PRESET_ADMIN_TOKEN` from `docker-compose.yaml`

Use `/files/<slug>/<file>` in challenge markdown (e.g. `![noise.png](/files/qui_est_ce/image_noise_1.png)`).

**OSINT repo notes:** Some challenges are description-only until assets are added; see the [osint_investigator_ctf_challenges README](https://github.com/Manta-Epitech-Academy/osint_investigator_ctf_challenges). The Tutoriel challenge includes its flag in the public description by design.

**Spring Camp repo notes:** Large assets (`py2`, `lin`, `win`) may require git submodules or manual files; deploy logs missing files as warnings.

### Generator

```bash
python3 generate_compose.py
python3 generate_compose.py --check
python3 generate_compose.py --show-secrets
```

## Nginx Reverse Proxy

Each instance is served under its prefix, e.g. `http://localhost:9100/osint/`. Host nginx `location` blocks must match (regenerate `nginx-ctfd.conf` or write `location /osint/` yourself).

For subpath hosting (`/<base>/<name>/`), include the generated `nginx-ctfd.conf` in your host nginx:

```nginx
server {
    listen 80;
    include /path/to/nginx-ctfd.conf;
}
```

Or set `nginx.enabled: true` in `config.yaml` to add a Docker `nginx:alpine` service.

### Troubleshooting: flag submit 403

If `POST .../api/v1/challenges/attempt` returns **403** and the UI shows `Cannot read properties of undefined (reading 'status')`, the API body is usually `{ "message": "..." }` instead of `{ "data": { "status": "..." } }` — not a bad flag regex.

| Cause | What to do |
|-------|------------|
| Missing `CSRF-Token` | Log in as a player, hard-refresh `/challenges`, confirm the `attempt` request sends `CSRF-Token`. |
| Wrong URL prefix | Use `http://localhost:9100/osint/challenges`, not `/ctf/osint` unless that path is in `config.yaml` and compose. |
| `localhost` vs `127.0.0.1` | Use one host consistently; cookies are host-specific. |
| Embedded browser | Try Chrome/Firefox if Cursor’s browser drops cookies on API POSTs. |

**Smoke test:**

```bash
python3 verify_submit.py --base-url http://localhost:9100/osint
python3 verify_submit.py --base-url http://localhost:9101/spring
```

## Architecture

```
              ┌──────────────────────────────────────────────┐
              │  :9100/osint   osint_investigator            │
              │  :9101/spring  spring_camp                   │
              │  :9102/unamed  unamed                        │
              └───────────────┬──────────────┬─────────────┘
                              │              │
                 ┌────────────▼──┐    ┌──────▼─────────────┐
                 │ ctfd-osint_   │    │ ctfd-spring_camp   │
                 │ investigator  │    │                    │
                 │ DB ctfd_osint │    │ DB ctfd_spring_camp│
                 │ Redis /0      │    │ Redis /1           │
                 └───────┬───────┘    └───────┬────────────┘
                         │                    │
                         └─────────┬──────────┘
                                   │
              ┌────────────────────┼────────────────────┐
              │                    │                    │
       ┌──────▼──────┐      ┌──────▼──────┐     ┌───────▼────────┐
       │ PostgreSQL  │      │    Redis    │     │ .data/<name>/  │
       │  (shared)   │      │  (shared)   │     │ uploads, logs  │
       └─────────────┘      └─────────────┘     └────────────────┘
```

- **PostgreSQL** — One `postgres` service; databases `ctfd_osint_investigator`, `ctfd_spring_camp`, etc. Volume: `.data/postgres/`.
- **Redis** — Shared server; per-instance DB index `/0`, `/1`, …
- **Volumes** — Per-instance data under `.data/osint_investigator/`, `.data/spring_camp/`.

**Migrating from SQLite:** `./generate_compose.py`, `docker compose build`, then `./reset.sh` or export/import per instance. Old `.data/<name>/db/` is unused.

## Customizing Templates

### `ctfd-service.template.yaml`

Built with `Dockerfile.ctfd` (CTFd + `psycopg2-binary`). Main variables:

| Variable | Source |
|----------|--------|
| `{{ name }}` | e.g. `osint_investigator`, `spring_camp` |
| `{{ port }}` | `9100`, `9101`, … |
| `{{ application_root }}` | Normalized path, e.g. `/osint` |
| `{{ database_url }}` | `postgresql+psycopg2://…@postgres:5432/ctfd_<name>` |
| `{{ setup_token }}` | `PRESET_ADMIN_TOKEN` |

### `nginx-ctfd.template.conf`

Proxies to `localhost:<port>` (host nginx) or `ctfd-<name>:8000` (Docker nginx).
