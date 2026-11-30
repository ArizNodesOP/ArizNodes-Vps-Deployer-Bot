# ArizNodes Vps Deployer Bot — V7

Discord bot (Python 3.10+, discord.py 2.x) that deploys real Linux servers as **LXC containers** through LXD, with a website dashboard,
sshx browser terminals, Pinggy tunnels, 139 animated emojis, a DeepSeek AI assistant and 470 commands.

## One file, one command

`install.sh` is self-extracting: it contains the whole bot, website and tools.

```bash
sudo bash install.sh
```

It installs LXD, builds the venv, asks for your Discord token (checked live), owner ID, OAuth secret, DeepSeek key and optional Cloudflare/Pinggy tokens,
writes `.env`, creates the `ariznodes` systemd services, repairs container networking, starts the bot, then **creates and deletes a real test container** to prove servers are real.

Other modes: `--upgrade` `--setup` `--doctor` `--selftest` `--fix-network` `--nodes` `--create-node` `--worker` `--remove-node ID` `--uninstall`.
Non-interactive: `DISCORD_TOKEN=… OWNER_IDS=… sudo -E bash install.sh --yes`.

Discord Developer Portal: **Bot** → token, turn ON *Message Content Intent* (and *Server Members Intent* for welcome/invite features);
**OAuth2** → client secret and redirect `https://YOUR-DOMAIN/callback`.

## Nodes (only from the host)

Nodes are never created from Discord.
- `sudo bash install.sh --create-node` — add a node and its slots (a local slot group, or a remote machine).
- On another machine run `sudo bash install.sh --worker`; it prints an address and a one-time token, which you give to `--create-node` on the main host.

## Commands

Prefix `-` (set `PREFIX`). Every command also works **without** a prefix for people who ran `-claim_noprefix`.
`-help` lists categories (**Admin** first). Categories: Admin, AI Assistant, VPS, Nodes, Premium, API & Linked bots, Tools, App installers, Utility, Fun, Server tools, Moderation, Emoji.

- **AI assistant:** `-aihelp` turns it on in a channel. It knows the bot's code and install.sh (local index built at start), explains errors and proposes allow-listed fixes. Admin/owner buttons apply them. Owner-approved `-aihost` runs host commands behind a denylist. Without a key it answers from the local index.
- **Premium:** granted by admins (`-premiumgive @user days`): more snapshots, auto-renew, priority perks.
- **API keys:** `-apikeycreate` makes a hashed bearer key (scopes read/manage/deploy) for `/api/v1`, so another ArizNodes bot can link with `-linkbot`.

## Website

Dark italic/bold dashboard with logo, live charts, server drawer (power, access, console, snapshots, share, settings), admin pages for nodes, users, premium, API keys, audit, health and AI chat. Binds to `127.0.0.1:8080`; publish with a Cloudflare tunnel. Security: OAuth2 state, hashed sessions in HttpOnly SameSite cookies, CSRF header, strict CSP, rate limits, server-side role checks.

## Notes

- Discord allows only 50 animated emojis per server (more with boosts); `-nqn_setup` spreads the pack across every server the bot is in.
- Emoji generation needs Pillow (installed by the installer).
- Set `DEEPSEEK_API_KEY` (and optionally `DEEPSEEK_MODEL`, default `deepseek-flash`, falls back to `deepseek-chat`).
