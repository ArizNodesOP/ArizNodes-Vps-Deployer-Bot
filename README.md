<div align="center">

# ArizNodes · Vps Deployer Bot

**Real Linux servers on demand, straight from Discord.**
Deploy LXC containers through LXD, manage them from chat or a web dashboard, and let an AI assistant help you run it all.

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![discord.py](https://img.shields.io/badge/discord.py-2.x-5865F2?logo=discord&logoColor=white)
![LXD](https://img.shields.io/badge/LXD-containers-E95420?logo=ubuntu&logoColor=white)
![Version](https://img.shields.io/badge/version-7.0.0-8b5cf6)
![Platform](https://img.shields.io/badge/host-Debian%20%7C%20Ubuntu-informational)

</div>

---

## Highlights

- **Real containers.** Every deploy creates an LXC container through LXD, then verifies it exists, is running, answers commands and has `sshd` listening. A server that isn't real fails loudly instead of reporting success.
- **Discord-first.** 470 commands, slash and prefix (`-`), buttons and dropdowns, embedded replies everywhere, and 139 animated emojis. Members can claim **no-prefix mode** (`-claim_noprefix`) and use every command without typing the prefix.
- **Website dashboard.** Dark, italic and bold, with live charts, a server drawer (power, access, console, snapshots, sharing, settings) and admin pages for nodes, users, premium, API keys, audit log, health and AI chat. Discord login.
- **AI assistant.** Powered by the DeepSeek API. It indexes the bot's own code and the installer at start-up, answers questions, explains errors and proposes safe fixes. Works in a limited local mode without a key.
- **Multiple nodes.** Node 1 … N with slot limits. Nodes live on this machine or on remote machines, and are created only from the host with the installer.
- **Access options.** SSH through a published port, Pinggy tunnels, an sshx browser terminal and an in-Discord console.
- **Premium and API.** Admins grant premium perks. Hashed API keys with scopes (`read`, `manage`, `deploy`) power a `/api/v1` REST API and let another ArizNodes bot link to yours.
- **One-file installer.** A single self-extracting `install.sh` sets up everything.

## Quick start

On a fresh **Debian or Ubuntu** VPS, run this one command (replace `YOUR-USER` and `YOUR-REPO`):

```bash
curl -fsSL https://raw.githubusercontent.com/ArizNodesOP/ArizNodes-Vps-Deployer-Bot/main/install.sh -o install.sh && sudo bash install.sh
```

The installer opens right in your terminal and walks you through everything. If you already have the file, just run `sudo bash install.sh`.

> `install.sh` is self-extracting, so it must be saved to a file first. Piping it straight into `bash` is not supported.

The installer will:

1. Install LXD, a storage pool and the `lxdbr0` bridge.
2. Build a Python virtual environment and install dependencies.
3. Ask for your Discord token (validated live), owner ID, OAuth2 client secret, DeepSeek key and optional Pinggy and Cloudflare tunnel tokens.
4. Write `.env`, create the `ariznodes` systemd services and repair container networking (Docker and ufw safe).
5. Start the bot, then **create, check and delete a real test container** to prove servers work.

Before you run it, open the [Discord Developer Portal](https://discord.com/developers/applications):

| Where | What to do |
| --- | --- |
| **Bot** | Copy the token. Turn on **Message Content Intent**, and **Server Members Intent** for welcome and invite features. |
| **OAuth2** | Copy the client secret. Add the redirect `https://YOUR-DOMAIN/callback` (or `http://localhost:8080/callback`). |

Unattended install:

```bash
DISCORD_TOKEN=... OWNER_IDS=... sudo -E bash install.sh --yes
```

## Installer modes

| Command | What it does |
| --- | --- |
| `sudo bash install.sh` | Guided install or upgrade |
| `--upgrade` | Replace the code, keep `.env` and data |
| `--setup` | Ask for token and keys again |
| `--create-node` | Add a node and its slots (local or remote) |
| `--worker` | Run on **another** machine to turn it into a node |
| `--nodes` / `--remove-node ID` | List nodes / remove an empty node |
| `--selftest` | Create, verify and delete a real test container |
| `--doctor` | Health check of the whole setup |
| `--fix-network` | Repair "containers have no internet" |
| `--uninstall` | Remove the services (your data is kept) |

After installing, the `ariznodes` command is available: `status | start | stop | restart | logs | follow | env | setup | doctor | selftest | nodes | create-node | netfix | backup | update-deps | uninstall`.

## Adding nodes

Nodes are never created from Discord.

```bash
# on the main host
sudo bash install.sh --create-node
```

To use a second machine, run `sudo bash install.sh --worker` on it first. It installs LXD, opens the listener on port 8443 and prints an address and a one-time trust token. Give both to `--create-node` on the main host and choose **Remote**. Open TCP 8443 to the main host if your provider has a firewall.

## Using the bot

Default prefix is `-` (set `PREFIX` in `.env`). `-help` lists every category, with **Admin** first.

```text
-deploy @user          Create a server for a member (admins)
-manage                Open the control panel for your servers
-aihelp                Turn on the AI assistant in this channel
-claim_noprefix        Use commands without the prefix
-nqn_setup             Install the animated emoji pack (admins)
-apikeycreate          Create an API key for /api/v1
-nodehelp              How to add nodes
```

Categories: Admin, AI Assistant, VPS, Nodes, Premium, API and linked bots, Tools, App installers, Utility, Fun, Server tools, Moderation, Emoji.

Only admins create and give out servers. Members manage the servers they were given, unless an admin enables self-service.

## AI assistant

`-aihelp` activates the assistant. It knows the bot's code, the installer and every command, and adapts to your permission level (owner, admin, premium, member). Errors are collected into a ring buffer, so you can ask it to diagnose them. Fixes come from an allow-list, and admins apply them with a button. Host commands (`-aihost`) need owner approval and pass through a denylist. Secrets are redacted before anything is indexed or sent.

Set `DEEPSEEK_API_KEY` to enable the full assistant. The default model is `deepseek-flash`, with a fallback to `deepseek-chat`.

## Website

Served by the bot itself on `127.0.0.1:8080`. Publish it with a Cloudflare Tunnel pointing at `http://localhost:8080`.

Security: OAuth2 with a state check, hashed session tokens in HttpOnly SameSite cookies, a CSRF header on every change, strict Content-Security-Policy, rate limits and server-side role checks on every call.

## Configuration

Settings live in `.env` (created by the installer; see `.env.example` for all options). Keep the file private.

| Variable | Purpose |
| --- | --- |
| `DISCORD_TOKEN`, `OWNER_IDS`, `PREFIX` | Bot login, owners, command prefix |
| `DISCORD_CLIENT_ID`, `DISCORD_CLIENT_SECRET`, `DASH_URL` | Website Discord login |
| `DEEPSEEK_API_KEY`, `DEEPSEEK_MODEL`, `AI_AUTOFIX` | AI assistant |
| `API_ENABLED` | Enable the `/api/v1` REST API |
| `PINGGY_TOKEN`, `PINGGY_SERVER` | Steadier SSH tunnels |
| `NODE_COUNT`, `NODE_SLOTS` | Starting nodes and slots per node |
| `MAX_VPS_PER_USER`, `MAX_RAM_GB`, `MAX_CPU`, `MAX_DISK_GB` | Per-server limits |
| `DEFAULT_DAYS`, `GRACE_DAYS`, `MAX_LIFETIME_DAYS` | Expiry and renewals |

## Project layout

```text
bot/        Discord bot (cogs/ holds the command categories)
web/        Website: api.py (logic), server.py (HTTP), v1.py (REST API), static/ (UI)
deploy/     Network repair script and the ariznodes CLI
installer/  Source and builder for the one-file install.sh
```

Build the installer from source with `python3 installer/build.py`. It writes `dist/install.sh`.

## Good to know

- Servers are **LXC containers** that share the host kernel. They are not full virtual machines.
- Free Pinggy links last about an hour. Use a Pinggy token or sshx for longer sessions.
- Discord allows only 50 animated emojis per server (more with boosts), so `-nqn_setup` spreads the pack across every server the bot is in.
- Keep the install folder under `/root`, `/home` or `/opt` so the LXD snap can write exports.
- Debian and Ubuntu (apt) only.

## Credits

Built by **ArizNodes**.
