#!/usr/bin/env bash
# ==============================================================================
#  ArizNodes Vps Deployer Bot V7 — ONE-FILE installer (self-extracting)
#  This single file contains the whole bot, the website and the AI assistant.
#
#    sudo bash install.sh                  guided install or upgrade
#    sudo bash install.sh --upgrade        replace the code, keep .env + data
#    sudo bash install.sh --setup          ask for token / keys again
#    sudo bash install.sh --create-node    add a node + slots (local, or a remote machine)
#    sudo bash install.sh --worker         run on ANOTHER machine to turn it into a node
#    sudo bash install.sh --nodes          list nodes   |   --remove-node ID
#    sudo bash install.sh --selftest       create, check and delete a REAL test container
#    sudo bash install.sh --doctor         health check of everything
#    sudo bash install.sh --fix-network    repair "containers have no internet"
#    sudo bash install.sh --uninstall      remove services (data kept)
#  Non-interactive: export DISCORD_TOKEN=… OWNER_IDS=… [DEEPSEEK_API_KEY=… DISCORD_CLIENT_SECRET=… CF_TUNNEL_TOKEN=… DASH_URL=…] and add --yes
#  One-liner from GitHub: curl -fsSL https://raw.githubusercontent.com/USER/REPO/main/install.sh -o install.sh && sudo bash install.sh
#  Install folder: ARIZ_DIR=/opt/ariznodes (default)
# ==============================================================================
set -uo pipefail

SELF="$(readlink -f "${BASH_SOURCE[0]:-}" 2>/dev/null || true)"
if [ -z "$SELF" ] || [ ! -f "$SELF" ]; then
  echo "This installer must be saved as a file first (it carries its own files inside). Run:"
  echo "  curl -fsSL <RAW_URL_OF_install.sh> -o install.sh && sudo bash install.sh"
  exit 1
fi
SELF_DIR="$(dirname "$SELF")"
if [ -f "$SELF_DIR/bot/main.py" ]; then DIR="$SELF_DIR"; else DIR="${ARIZ_DIR:-/opt/ariznodes}"; fi
LOG=/var/log/ariznodes-install.log
MODE=install; YES=0; ARG2=""
while [ $# -gt 0 ]; do case "$1" in
  --upgrade) MODE=upgrade;; --setup) MODE=setup;; --doctor) MODE=doctor;; --uninstall) MODE=uninstall;;
  --create-node) MODE=createnode;; --worker) MODE=worker;; --nodes) MODE=nodes;; --remove-node) MODE=rmnode; ARG2="${2:-}"; shift;;
  --selftest) MODE=selftest;; --fix-network) MODE=fixnet;; --yes|-y) YES=1;;
  -h|--help) sed -n 2,20p "$SELF"; exit 0;; esac; shift; done

if [ -t 1 ]; then B=$'\e[1m'; D=$'\e[2m'; R=$'\e[0m'; G=$'\e[38;5;84m'; Y=$'\e[38;5;221m'; RD=$'\e[38;5;203m'; V=$'\e[38;5;141m'; C=$'\e[38;5;87m'; else B=;D=;R=;G=;Y=;RD=;V=;C=; fi
say()  { printf '%s\n' "$*"; }
ok()   { printf '  %s✔%s %s\n' "$G" "$R" "$*"; }
warn() { printf '  %s▲%s %s\n' "$Y" "$R" "$*"; }
bad()  { printf '  %s✖%s %s\n' "$RD" "$R" "$*"; }
die()  { bad "$*"; exit 1; }
TTY=/dev/tty; [ -r "$TTY" ] || TTY=/dev/stdin
export PATH="$PATH:/snap/bin"

banner() {
  local cols=(99 105 111 117 123 87) i=0 line
  [ -t 1 ] && printf '\n'
  while IFS= read -r line; do
    if [ -t 1 ]; then printf '   \e[1;38;5;%sm%s\e[0m\n' "${cols[i % 6]}" "$line"; sleep 0.04; else printf '   %s\n' "$line"; fi; i=$((i+1))
  done <<'EOF'
╔═╗┬─┐┬┌─┐╔╗╔┌─┐┌┬┐┌─┐┌─┐
╠═╣├┬┘│┌─┘║║║│ │ ││├┤ └─┐
╩ ╩┴└─┴└─┘╝╚╝└─┘─┴┘└─┘└─┘  Vps Deployer Bot V7
EOF
  printf '%s%s   Real LXC servers • Discord + website • AI assistant • one file%s\n\n' "$R" "$D" "$R"
}

step() {   # step "label" cmd args…  — spinner, output to the log, tail shown on failure
  local label="$1"; shift
  local frames=(⠋ ⠙ ⠹ ⠸ ⠼ ⠴ ⠦ ⠧ ⠇ ⠏) i=0
  { echo; echo "### $label"; } >>"$LOG"
  "$@" >>"$LOG" 2>&1 &
  local pid=$!
  while kill -0 "$pid" 2>/dev/null; do
    [ -t 1 ] && printf '\r  %s%s%s %s' "$C" "${frames[i % 10]}" "$R" "$label"; i=$((i+1)); sleep 0.1
  done
  wait "$pid"; local rc=$?
  [ -t 1 ] && printf '\r\033[K'
  if [ $rc -eq 0 ]; then ok "$label"; else bad "$label (exit $rc)"; tail -n 12 "$LOG" | sed 's/^/      /'; say "      Full log: $LOG"; fi
  return $rc
}
bar() {  # bar done total label
  local d=$1 t=$2 w=28 f; f=$(( d * w / t ))
  printf '  %s[%s%s]%s %s/%s %s\n' "$V" "$(printf '█%.0s' $(seq 1 $f))" "$(printf '░%.0s' $(seq 1 $((w-f))))" "$R" "$d" "$t" "$3"
}
ask() {
  local q="$1" def="${2:-}" ans
  if [ "$YES" = 1 ]; then echo "$def"; return; fi
  if [ -n "$def" ]; then printf '  %s?%s %s %s[%s]%s: ' "$V" "$R" "$q" "$D" "$def" "$R" >&2; else printf '  %s?%s %s: ' "$V" "$R" "$q" >&2; fi
  IFS= read -r ans <"$TTY" || ans=""; echo "${ans:-$def}"
}
ask_secret() {
  local q="$1" ans
  if [ "$YES" = 1 ]; then echo ""; return; fi
  printf '  %s?%s %s %s(hidden, Enter to skip)%s: ' "$V" "$R" "$q" "$D" "$R" >&2
  IFS= read -r -s ans <"$TTY" || ans=""; echo >&2; echo "$ans"
}
yesno() { local a; a="$(ask "$1 (y/n)" "${2:-y}")"; [[ "$a" =~ ^[Yy] ]]; }
need_root() { [ "$(id -u)" -eq 0 ] || die "Run as root:  sudo bash install.sh"; }

setenv() {
  python3 - "$DIR/.env" "$1" "$2" <<'PY'
import sys, pathlib
p, k, v = pathlib.Path(sys.argv[1]), sys.argv[2], sys.argv[3]
lines = p.read_text().splitlines() if p.exists() else []
out, done = [], False
for ln in lines:
    if ln.split("=", 1)[0].strip() == k and not ln.lstrip().startswith("#"):
        out.append(f"{k}={v}"); done = True
    else:
        out.append(ln)
if not done: out.append(f"{k}={v}")
p.write_text("\n".join(out) + "\n")
PY
}
getenv_() {
  local v; v="$(grep -E "^$1=" "$DIR/.env" 2>/dev/null | head -n1 | cut -d= -f2- | sed 's/[[:space:]]\+#.*$//; s/[[:space:]]*$//')"
  echo "${v:-${2:-}}"
}
dbpath() { echo "${DB_PATH:-$(getenv_ DB_PATH "$DIR/data/ariznodes.db")}"; }

# python helper for the nodes table (stdlib sqlite3 only; creates the schema from the bot itself)
nodedb() {   # nodedb ACTION args…
  ( cd "$DIR" && python3 - "$(dbpath)" "$@" <<'PY'
import sqlite3, sys, os
db, act, *a = sys.argv[1:]
os.makedirs(os.path.dirname(db), exist_ok=True)
con = sqlite3.connect(db)
try:
    sys.path.insert(0, os.getcwd())
    from bot.db import SCHEMA
    con.executescript(SCHEMA)
except Exception:
    con.execute("CREATE TABLE IF NOT EXISTS nodes(id INTEGER PRIMARY KEY, name TEXT NOT NULL, remote TEXT NOT NULL DEFAULT '', public_host TEXT NOT NULL DEFAULT '', slots INTEGER NOT NULL DEFAULT 10, enabled INTEGER NOT NULL DEFAULT 1, location TEXT NOT NULL DEFAULT 'Local', note TEXT NOT NULL DEFAULT '')")
if act == "seed":
    count, slots = int(a[0]), int(a[1])
    if not con.execute("SELECT 1 FROM nodes LIMIT 1").fetchone():
        for i in range(1, count + 1):
            con.execute("INSERT INTO nodes(id,name,slots,location) VALUES(?,?,?,?)", (i, f"Node {i}", slots, "Local"))
        con.commit(); print(f"seeded {count}")
elif act == "next":
    print(con.execute("SELECT COALESCE(MAX(id),0)+1 FROM nodes").fetchone()[0])
elif act == "add":
    nid, name, slots, loc, remote, host = a
    con.execute("INSERT INTO nodes(id,name,remote,public_host,slots,enabled,location) VALUES(?,?,?,?,?,1,?)", (int(nid), name, remote, host, int(slots), loc))
    con.commit(); print("added")
elif act == "list":
    try:
        rows = con.execute("SELECT n.id,n.name,n.remote,n.public_host,n.slots,n.enabled,n.location,(SELECT COUNT(*) FROM vps v WHERE v.node_id=n.id) FROM nodes n ORDER BY n.id").fetchall()
    except Exception:
        rows = con.execute("SELECT id,name,remote,public_host,slots,enabled,location,0 FROM nodes ORDER BY id").fetchall()
    for r in rows: print("|".join(str(x) for x in r))
elif act == "remove":
    nid = int(a[0])
    try:
        used = con.execute("SELECT COUNT(*) FROM vps WHERE node_id=?", (nid,)).fetchone()[0]
    except Exception:
        used = 0
    if used: print(f"busy {used}"); sys.exit(3)
    r = con.execute("SELECT remote FROM nodes WHERE id=?", (nid,)).fetchone()
    if not r: print("missing"); sys.exit(4)
    con.execute("DELETE FROM nodes WHERE id=?", (nid,)); con.commit(); print("removed " + r[0])
PY
  )
}

# ------------------------------------------------------------------------------ shared building blocks
need_apt() { command -v apt-get >/dev/null || die "This installer supports Debian and Ubuntu (apt)."; }

install_lxd() {
  export DEBIAN_FRONTEND=noninteractive
  if ! command -v lxc >/dev/null; then
    command -v snap >/dev/null || step "Installing snapd" apt-get install -y snapd || die "snapd install failed"
    step "Starting snapd" bash -c 'systemctl enable --now snapd.socket snapd.service; sleep 3; snap wait system seed.loaded || true'
    step "Installing LXD (a few minutes)" bash -c 'snap install lxd || snap install lxd --channel=latest/stable' || die "LXD install failed. See $LOG"
  fi
  LXC="$(command -v lxc)"; ok "lxc: $LXC"
  local free; free="$(df -BG --output=avail / | tail -n1 | tr -dc 0-9)"
  if [ -z "$(lxc storage list --format csv 2>/dev/null)" ]; then
    local loop=$(( free > 60 ? free - 25 : 20 )); [ "$loop" -gt 400 ] && loop=400
    if grep -qw btrfs /proc/filesystems && [ "$YES" = 0 ]; then loop="$(ask "Disk space (GB) to reserve for VPS storage (btrfs enforces each VPS's disk size)" "$loop")"; fi
    if grep -qw btrfs /proc/filesystems || modprobe btrfs 2>/dev/null; then
      step "Initialising LXD (btrfs pool ${loop} GB)" lxd init --auto --storage-backend=btrfs --storage-create-loop="$loop" \
        || step "Initialising LXD (directory pool)" lxd init --auto || die "lxd init failed"
    else
      warn "btrfs unavailable: using a directory pool (disk size limits are not enforced)"
      step "Initialising LXD" lxd init --auto || die "lxd init failed"
    fi
  else ok "LXD already initialised"; fi
  lxc profile device show default 2>/dev/null | grep -q "^root:" || lxc profile device add default root disk path=/ pool="$(lxc storage list --format csv | head -n1 | cut -d, -f1)" >>"$LOG" 2>&1
  lxc profile device show default 2>/dev/null | grep -q "^eth0:" || lxc profile device add default eth0 nic network=lxdbr0 name=eth0 >>"$LOG" 2>&1
  ok "Default profile has disk + network"
}

write_netfix() {
cat >"$1" <<'NETFIX'
#!/usr/bin/env bash
# Repairs "containers have no internet" caused by Docker / ufw / firewalld on the host. Safe to run many times.
set +e
sysctl -w net.ipv4.ip_forward=1 >/dev/null 2>&1
mkdir -p /etc/sysctl.d && echo "net.ipv4.ip_forward=1" > /etc/sysctl.d/99-ariznodes.conf
for br in lxdbr0 lxcbr0; do
  ip link show "$br" >/dev/null 2>&1 || continue
  net="$(ip -4 -o addr show "$br" | awk '{print $4}' | head -n1)"
  iptables -C FORWARD -i "$br" -j ACCEPT 2>/dev/null || iptables -I FORWARD -i "$br" -j ACCEPT
  iptables -C FORWARD -o "$br" -m state --state RELATED,ESTABLISHED -j ACCEPT 2>/dev/null || iptables -I FORWARD -o "$br" -m state --state RELATED,ESTABLISHED -j ACCEPT
  iptables -C INPUT -i "$br" -j ACCEPT 2>/dev/null || iptables -I INPUT -i "$br" -j ACCEPT
  [ -n "$net" ] && { iptables -t nat -C POSTROUTING -s "$net" ! -o "$br" -j MASQUERADE 2>/dev/null || iptables -t nat -A POSTROUTING -s "$net" ! -o "$br" -j MASQUERADE; }
  iptables -L DOCKER-USER >/dev/null 2>&1 && { iptables -C DOCKER-USER -i "$br" -j ACCEPT 2>/dev/null || iptables -I DOCKER-USER -i "$br" -j ACCEPT; }
  command -v ufw >/dev/null && ufw status 2>/dev/null | grep -q "Status: active" && { ufw allow in on "$br" >/dev/null; ufw route allow in on "$br" >/dev/null; }
  command -v firewall-cmd >/dev/null && firewall-cmd --state >/dev/null 2>&1 && { firewall-cmd --zone=trusted --add-interface="$br" --permanent >/dev/null 2>&1; firewall-cmd --reload >/dev/null 2>&1; }
done
echo "network repair finished"
NETFIX
chmod +x "$1"
}

NETCHK="ping -c1 -W2 1.1.1.1 >/dev/null 2>&1 || (command -v bash >/dev/null 2>&1 && timeout 4 bash -c 'exec 3<>/dev/tcp/1.1.1.1/443' >/dev/null 2>&1) || wget -q -T4 -O /dev/null --spider http://1.1.1.1 >/dev/null 2>&1 || curl -fsS -m4 -o /dev/null http://1.1.1.1 >/dev/null 2>&1"
# A REAL container test: launch, wait for IP, run a command, check internet, delete.
selftest() {  # selftest [remote]
  local remote="${1:-}" n="az-selftest-$$" pre="" fail=0 ip="" i
  [ -n "$remote" ] && pre="$remote:"
  command -v lxc >/dev/null || { bad "lxc is not installed"; return 1; }
  say "  ${D}Creating a real test container (${pre}${n}) — the first image download can take a few minutes${R}"
  local img launched=0
  for img in images:alpine/edge images:debian/12 ubuntu:24.04 images:alpine/3.21; do
    if timeout 900 lxc launch "$img" "${pre}${n}" >>"$LOG" 2>&1; then launched=1; ok "Image used: $img"; break; fi
    warn "Image $img not available here, trying the next one"; lxc delete --force "${pre}${n}" >/dev/null 2>&1
  done
  if [ "$launched" = 0 ]; then
    bad "LXD could not create a container from any test image"; tail -n 6 "$LOG" | sed 's/^/      /'
    say "      Check the image servers:  lxc image list images: alpine | head   (needs internet + DNS on the host)"; return 1; fi
  local row; row="$(lxc list "${pre}" --format csv -c n,s 2>/dev/null | grep "^$n," | head -n1)"
  if [ -n "$row" ]; then ok "Container exists in LXD: $row"; else bad "launch said OK but LXD does not list the container"; fail=1; fi
  for i in $(seq 1 45); do ip="$(lxc list "${pre}" --format csv -c n,4 2>/dev/null | grep "^$n," | grep -oE '([0-9]{1,3}\.){3}[0-9]{1,3}' | head -n1)"; [ -n "$ip" ] && break; sleep 2; done
  [ -n "$ip" ] && ok "Got an IP address ($ip)" || { bad "No IP address (DHCP/bridge problem — run: sudo bash install.sh --fix-network)"; fail=1; }
  if lxc exec "${pre}${n}" -- sh -c 'echo az-ok' 2>/dev/null | grep -q az-ok; then ok "Commands run inside the container"; else bad "Cannot run commands inside the container"; fail=1; fi
  if lxc exec "${pre}${n}" -- sh -c "$NETCHK"; then ok "Container has internet"; else bad "Container has no internet (run: sudo bash install.sh --fix-network)"; fail=1; fi
  lxc delete --force "${pre}${n}" >>"$LOG" 2>&1 && ok "Test container deleted" || warn "Could not delete $n — remove it with: lxc delete -f $n"
  [ $fail = 0 ] && ok "${B}Containers are real and working.${R}" || warn "Containers are created but something above needs fixing."
  return $fail
}

# ------------------------------------------------------------------------------ small modes
do_uninstall() {
  need_root; banner
  yesno "Stop and remove the ArizNodes services? (data and VPS containers stay)" n || exit 0
  systemctl disable --now ariznodes ariznodes-netfix 2>/dev/null
  rm -f /etc/systemd/system/ariznodes.service /etc/systemd/system/ariznodes-netfix.service /usr/local/bin/ariznodes
  systemctl daemon-reload; ok "Services removed. Folder kept: $DIR"; exit 0
}
do_fixnet() { need_root; banner; [ -f "$DIR/netfix.sh" ] || write_netfix "$DIR/netfix.sh"; step "Repairing container networking" bash "$DIR/netfix.sh"; exit 0; }
do_selftest() { need_root; banner; : >>"$LOG"; selftest "${SELFTEST_REMOTE:-$ARG2}"; exit $?; }
do_nodes() {
  banner; [ -f "$(dbpath)" ] || die "No database yet. Install and start the bot first."
  printf '  %s%-4s %-14s %-12s %-18s %-9s %-8s%s\n' "$B" ID NAME SLOTS LOCATION REMOTE STATE "$R"
  nodedb list | while IFS='|' read -r id name remote host slots en loc used; do
    printf '  %-4s %-14s %-12s %-18s %-9s %-8s\n' "$id" "$name" "$used/$slots" "$loc" "${remote:-local}" "$([ "$en" = 1 ] && echo on || echo off)"
  done; exit 0
}
do_rmnode() {
  need_root; banner; [[ "$ARG2" =~ ^[0-9]+$ ]] || die "Usage: sudo bash install.sh --remove-node ID"
  yesno "Remove node $ARG2 from the bot? (its containers are not touched; it must hold no VPS)" n || exit 0
  out="$(nodedb remove "$ARG2")" || die "Not removed: $out"; ok "Node $ARG2 removed ($out)"
  r="${out#removed }"; [ -n "$r" ] && lxc remote remove "$r" >>"$LOG" 2>&1; exit 0
}

# ---- --create-node : only way to add nodes (Discord cannot create them)
do_createnode() {
  need_root; banner
  [ -f "$DIR/bot/main.py" ] || die "ArizNodes is not installed yet. Run:  sudo bash install.sh"
  command -v lxc >/dev/null || die "LXD is not installed. Run the installer first."
  local nid kind name slots loc remote="" host="" addr token
  nid="$(nodedb next)" || die "Could not read the node table"
  say "${B}Add a node${R}  ${D}(new node id: $nid)${R}"
  say "  1) ${B}Local${R}   — another group of slots on THIS machine"
  say "  2) ${B}Remote${R}  — a different machine (run  ${B}sudo bash install.sh --worker${R}  on it first)"
  kind="$(ask "Type" "${NODE_KIND:-1}")"
  name="$(ask "Node name" "${NODE_NAME:-Node $nid}")"
  slots="$(ask "VPS slots on this node" "${NODE_SLOTS:-10}")"; [[ "$slots" =~ ^[0-9]+$ ]] && [ "$slots" -ge 1 ] && [ "$slots" -le 1000 ] || die "Slots must be a number from 1 to 1000"
  loc="$(ask "Location label (shown to users)" "${NODE_LOCATION:-Local}")"
  if [ "$kind" = 2 ]; then
    addr="$(ask "Remote machine address (IP or hostname)" "${NODE_ADDR:-}")"; [ -n "$addr" ] || die "An address is required"
    [[ "$addr" =~ ^[A-Za-z0-9.:_-]+$ ]] || die "That address has odd characters"
    token="${NODE_TOKEN:-}"; [ -z "$token" ] && token="$(ask_secret "Trust token printed by --worker")"
    [ -n "$token" ] || die "A trust token is required"
    remote="az-node$nid"; host="${addr%%:*}"; host="$(ask "Public host shown for SSH/ports" "$host")"
    lxc remote remove "$remote" >/dev/null 2>&1
    case "$addr" in *:*) target="$addr";; *) target="$addr:8443";; esac
    step "Connecting to $target" lxc remote add "$remote" "$target" --token "$token" --accept-certificate || die "Could not connect. Check the address, port 8443 and the token (tokens are single-use)."
    step "Checking the remote LXD answers" lxc list "$remote:" --format csv || die "Remote LXD did not answer"
  fi
  nodedb add "$nid" "$name" "$slots" "$loc" "$remote" "$host" >/dev/null || die "Could not save the node"
  ok "Node ${B}$name${R} saved — $slots slots (${remote:-local})"
  if yesno "Create and delete a real test container on it now?" y; then selftest "$remote" || warn "Fix the problems above before deploying."; fi
  say; ok "Done. The bot reads nodes live — no restart needed. Check:  ${B}-nodes${R}  or the website → Nodes."; exit 0
}

# ---- --worker : turn THIS machine into a remote node
do_worker() {
  need_root; banner; need_apt; : >>"$LOG"
  say "${B}Worker mode${R} ${D}— this machine will host containers for your main ArizNodes bot.${R}"; say
  step "Updating package lists" apt-get update -y || warn "apt update failed; continuing"
  step "Installing tools" apt-get install -y curl ca-certificates iptables iproute2 jq || die "Could not install base packages"
  install_lxd
  lxc config set core.https_address "[::]:8443" >>"$LOG" 2>&1 && ok "LXD listens on port 8443" || die "Could not enable the LXD network listener"
  write_netfix /root/ariznodes-netfix.sh; step "Repairing container networking" bash /root/ariznodes-netfix.sh
  command -v ufw >/dev/null && ufw status 2>/dev/null | grep -q "Status: active" && { ufw allow 8443/tcp >/dev/null; ok "Opened 8443 in ufw"; }
  local ip tok; ip="$(curl -fs -m 8 https://api.ipify.org 2>/dev/null || hostname -I | awk '{print $1}')"
  lxc config trust remove ariznodes-main >/dev/null 2>&1
  tok="$(lxc config trust add --name ariznodes-main 2>>"$LOG" | tail -n1 | tr -d '[:space:]')"
  [ -n "$tok" ] || die "Could not create a trust token"
  say; printf '%s' "$G$B"; say "  ╭──────────────────────────────────────────────────────────╮"; say "  │                 This machine is ready ✔                  │"; say "  ╰──────────────────────────────────────────────────────────╯"; printf '%s' "$R"
  say "  On your ${B}main${R} bot machine run:   ${B}sudo bash install.sh --create-node${R}"
  say "    type: ${B}2${R} (remote)     address: ${B}$ip${R}"
  say "    token (single use):"; say "    ${Y}$tok${R}"; say
  say "  Open ${B}TCP 8443${R} to the main machine in your cloud firewall if there is one."; exit 0
}

do_doctor() {
  need_root; banner; local fail=0
  chk() { if eval "$2" >/dev/null 2>&1; then ok "$1"; else bad "$1 — $3"; fail=1; fi; }
  chk "Python 3.10+" "python3 -c 'import sys;sys.exit(sys.version_info<(3,10))'" "apt install python3"
  chk "Virtualenv + libraries" "$DIR/venv/bin/python -c 'import discord,aiohttp,psutil,PIL'" "run: ariznodes update-deps"
  chk "lxc command" "command -v lxc" "run: sudo bash install.sh"
  chk "LXD answers" "lxc list" "snap start lxd"
  chk "LXD storage pool" "[ -n \"\$(lxc storage list --format csv)\" ]" "lxd init --auto"
  chk "LXD network bridge" "ip link show lxdbr0" "lxd init --auto"
  chk "IPv4 forwarding" "[ \"\$(sysctl -n net.ipv4.ip_forward)\" = 1 ]" "sudo bash install.sh --fix-network"
  chk "ssh client (Pinggy)" "command -v ssh" "apt install openssh-client"
  chk ".env has a bot token" "[ -n \"\$(getenv_ DISCORD_TOKEN)\" ]" "run: ariznodes setup"
  chk "Service running" "systemctl is-active --quiet ariznodes" "run: ariznodes logs"
  chk "Website answers" "curl -fs http://127.0.0.1:$(getenv_ DASH_PORT 8080)/healthz" "run: ariznodes logs"
  [ -n "$(getenv_ DEEPSEEK_API_KEY)" ] && ok "AI assistant key present" || warn "No DeepSeek key: AI runs in local mode (add DEEPSEEK_API_KEY with: ariznodes env)"
  nodedb list 2>/dev/null | while IFS='|' read -r id name remote _; do
    [ -n "$remote" ] && { lxc list "$remote:" --format csv >/dev/null 2>&1 && ok "Node $id ($name) reachable" || bad "Node $id ($name) NOT reachable via remote $remote"; }
  done
  command -v cloudflared >/dev/null && chk "Cloudflare tunnel" "systemctl is-active --quiet cloudflared" "systemctl status cloudflared" || warn "cloudflared not installed (optional)"
  say; [ $fail = 0 ] && ok "Everything looks healthy. For a real container test run:  sudo bash install.sh --selftest" || warn "Fix the lines marked ✖ and run the doctor again."
  exit $fail
}

case "$MODE" in uninstall) do_uninstall;; doctor) do_doctor;; fixnet) do_fixnet;; selftest) do_selftest;; nodes) do_nodes;;
  rmnode) do_rmnode;; createnode) do_createnode;; worker) do_worker;; esac

# ------------------------------------------------------------------------------ full install / upgrade / setup
need_root; need_apt; mkdir -p "$(dirname "$LOG")"; : >"$LOG"; banner
if [ "$MODE" = install ] && [ ! -f "$DIR/bot/main.py" ] && [ "$YES" = 0 ]; then
  say "  ${B}Where should ArizNodes live?${R}"; DIR="$(ask "Install folder" "$DIR")"; fi
say "  ${B}Folder:${R} $DIR     ${B}Log:${R} $LOG"; say
TOTAL=8; n=0

n=$((n+1)); say "${B}${n}/${TOTAL}  Unpacking ArizNodes${R}"
if grep -q '^#__ARIZ_PAYLOAD__$' "$SELF"; then
  mkdir -p "$DIR"
  [ "$MODE" != setup ] && rm -rf "$DIR/bot" "$DIR/web" "$DIR/deploy"
  awk '/^#__ARIZ_PAYLOAD__$/{f=1;next} f' "$SELF" | base64 -d | tar xz -C "$DIR" || die "Could not unpack the bundled files (is the file complete? re-download it)"
  [ "$SELF" = "$DIR/install.sh" ] || sed '/^#__ARIZ_PAYLOAD__$/,$d' "$SELF" >"$DIR/install.sh"
  chmod +x "$DIR/install.sh"; ok "Bot, website, AI assistant and tools written to $DIR ($(find "$DIR/bot" "$DIR/web" -type f | wc -l) files)"
else
  [ -f "$DIR/bot/main.py" ] || die "This copy has no bundled files. Use the full install.sh you were given."
  ok "Using the existing files in $DIR (this is the installed helper copy)"
fi
[ -f "$DIR/bot/main.py" ] || die "Unpacking failed: bot/main.py missing"

n=$((n+1)); say; say "${B}${n}/${TOTAL}  Checking this machine${R}"
ARCH="$(dpkg --print-architecture 2>/dev/null || echo amd64)"; . /etc/os-release 2>/dev/null; ok "${PRETTY_NAME:-Linux} • $ARCH"
ok "Virtualization: $(systemd-detect-virt 2>/dev/null || echo unknown) (LXC needs no nested virtualization)"
MEM_MB="$(awk '/MemTotal/ {print int($2/1024)}' /proc/meminfo)"; FREE_GB="$(df -BG --output=avail "$DIR" | tail -n1 | tr -dc 0-9)"
ok "RAM ${MEM_MB} MB • free disk ${FREE_GB} GB"; [ "${FREE_GB:-0}" -lt 10 ] && warn "Less than 10 GB free: VPS images need space."
case "$DIR" in /root/*|/home/*|/opt/*|/srv/*|/var/*) ;; *) warn "Folder $DIR is outside /root, /home, /opt: the LXD snap may be unable to write exports there.";; esac

n=$((n+1)); say; say "${B}${n}/${TOTAL}  System packages${R}"
export DEBIAN_FRONTEND=noninteractive
step "Updating package lists" apt-get update -y || warn "apt update failed; trying to continue"
step "Installing Python, curl, ssh client, iptables, tools" apt-get install -y python3 python3-venv python3-pip curl ca-certificates openssh-client iptables iproute2 jq uidmap || die "Could not install base packages"

n=$((n+1)); say; say "${B}${n}/${TOTAL}  LXD (the container engine)${R}"
install_lxd

n=$((n+1)); say; say "${B}${n}/${TOTAL}  Python environment${R}"
step "Creating virtual environment" bash -c "python3 -m venv '$DIR/venv'" || die "venv failed (apt install python3-venv)"
step "Upgrading pip" "$DIR/venv/bin/pip" install --upgrade pip wheel || true
step "Installing discord.py, aiohttp, psutil, Pillow" "$DIR/venv/bin/pip" install -r "$DIR/requirements.txt" || die "pip install failed (no internet?)"
mkdir -p "$DIR/data" "$DIR/logs" "$DIR/backups"

n=$((n+1)); say; say "${B}${n}/${TOTAL}  Your settings${R}"
[ -f "$DIR/.env" ] || cp "$DIR/.env.example" "$DIR/.env"
chmod 600 "$DIR/.env"
ASK=1; [ "$MODE" = upgrade ] && [ -n "$(getenv_ DISCORD_TOKEN)" ] && ASK=0
[ "$MODE" = setup ] && ASK=1
setenv LXC_BIN "$LXC"
if [ "$ASK" = 1 ]; then
  say "  ${D}Create the bot at https://discord.com/developers/applications → Bot. Turn ON ${R}${B}Message Content Intent${R}${D} (and Server Members Intent).${R}"
  TOKEN="${DISCORD_TOKEN:-}"; tries=0
  while :; do
    [ -z "$TOKEN" ] && TOKEN="$(ask_secret "Discord bot token")"
    if [ -z "$TOKEN" ]; then warn "No token entered. Add it later with: ariznodes env"; break; fi
    RESP="$(curl -fs -m 15 -H "Authorization: Bot $TOKEN" https://discord.com/api/v10/users/@me 2>/dev/null || true)"
    NAME="$(printf '%s' "$RESP" | jq -r '.username // empty' 2>/dev/null)"
    if [ -n "$NAME" ]; then ok "Token accepted — bot is ${B}$NAME${R}"; setenv DISCORD_TOKEN "$TOKEN"; break; fi
    bad "Discord rejected that token."; TOKEN=""; tries=$((tries+1)); { [ "$YES" = 1 ] || [ $tries -ge 3 ]; } && { warn "Skipping. Add it later with: ariznodes env"; break; }
  done
  CID="$(curl -fs -m 15 -H "Authorization: Bot ${TOKEN:-x}" https://discord.com/api/v10/oauth2/applications/@me 2>/dev/null | jq -r '.id // empty' 2>/dev/null || true)"
  [ -n "$CID" ] && { setenv DISCORD_CLIENT_ID "$CID"; ok "OAuth client id detected: $CID"; }
  OWN="$(ask "Your Discord user ID (owner — right-click yourself → Copy User ID)" "${OWNER_IDS:-$(getenv_ OWNER_IDS)}")"
  [ -n "$OWN" ] && setenv OWNER_IDS "$OWN"
  PORT="$(ask "Website port" "${DASH_PORT:-$(getenv_ DASH_PORT 8080)}")"; PORT="${PORT:-8080}"; setenv DASH_PORT "$PORT"
  URL="$(ask "Public website address (https://panel.example.com, or keep localhost)" "${DASH_URL:-$(getenv_ DASH_URL "http://localhost:$PORT")}")"
  URL="$(printf '%s' "$URL" | grep -oE 'https?://[^][() ]+' | head -n1)"; URL="${URL:-http://localhost:$PORT}"; URL="${URL%/callback}"; URL="${URL%/}"
  setenv DASH_URL "$URL"
  say "  ${D}Website login: Developer Portal → OAuth2 → add redirect ${R}${B}${URL%/}/callback${R}${D} and copy the Client Secret.${R}"
  SECRET="${DISCORD_CLIENT_SECRET:-}"; [ -z "$SECRET" ] && SECRET="$(ask_secret "Discord OAuth2 Client Secret")"
  [ -n "$SECRET" ] && { setenv DISCORD_CLIENT_SECRET "$SECRET"; ok "Client secret saved"; } || warn "No client secret: Discord login on the website stays off until you add it"
  say "  ${D}AI assistant (optional): get a key at https://platform.deepseek.com — without it the assistant answers from the bot's own knowledge only.${R}"
  DSK="${DEEPSEEK_API_KEY:-}"; [ -z "$DSK" ] && DSK="$(ask_secret "DeepSeek API key")"
  [ -n "$DSK" ] && { setenv DEEPSEEK_API_KEY "$DSK"; ok "DeepSeek key saved — try  -aihelp  in Discord"; } || warn "No DeepSeek key: AI runs in local mode"
  PTOK="${PINGGY_TOKEN:-}"; [ -z "$PTOK" ] && yesno "Do you have a Pinggy token? (optional, steadier SSH tunnels)" n && PTOK="$(ask_secret "Pinggy token")"
  [ -n "$PTOK" ] && setenv PINGGY_TOKEN "$PTOK"
  NC="$(ask "How many nodes to start with (more later with --create-node)" "$(getenv_ NODE_COUNT 6)")"; setenv NODE_COUNT "${NC:-6}"
  NS="$(ask "VPS slots per node" "$(getenv_ NODE_SLOTS 10)")"; setenv NODE_SLOTS "${NS:-10}"
  PIP="$(curl -fs -m 8 https://api.ipify.org 2>/dev/null || true)"; [ -n "$PIP" ] && { ok "Public IP detected: $PIP"; [ -z "$(getenv_ PUBLIC_IP)" ] && setenv PUBLIC_IP "$PIP"; }
else ok "Keeping your existing .env"; fi
nodedb seed "$(getenv_ NODE_COUNT 6)" "$(getenv_ NODE_SLOTS 10)" >>"$LOG" 2>&1 && ok "Nodes ready ($(nodedb list | wc -l) in the database)"

n=$((n+1)); say; say "${B}${n}/${TOTAL}  Cloudflare tunnel (optional)${R}"
CFT="${CF_TUNNEL_TOKEN:-}"
if [ "$ASK" = 1 ] && [ -z "$CFT" ]; then
  say "  ${D}Zero Trust → Networks → Tunnels → Create → copy the token. Public hostname → Service: HTTP, URL: localhost:$(getenv_ DASH_PORT 8080)${R}"
  yesno "Set up a Cloudflare tunnel now?" n && CFT="$(ask_secret "Cloudflare tunnel token")"
fi
if [ -n "$CFT" ]; then
  if ! command -v cloudflared >/dev/null; then
    step "Downloading cloudflared" curl -fsSL -o /tmp/cloudflared.deb "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-${ARCH}.deb" || warn "Download failed"
    step "Installing cloudflared" dpkg -i /tmp/cloudflared.deb
  fi
  if command -v cloudflared >/dev/null; then
    cloudflared service uninstall >>"$LOG" 2>&1 || true
    step "Starting the tunnel service" cloudflared service install "$CFT" && ok "Tunnel running. Point its public hostname at http://localhost:$(getenv_ DASH_PORT 8080)"
  fi
else warn "Skipped. The website is reachable at http://localhost:$(getenv_ DASH_PORT 8080) on this machine."; fi

n=$((n+1)); say; say "${B}${n}/${TOTAL}  Services${R}"
write_netfix "$DIR/netfix.sh"
cat >/etc/systemd/system/ariznodes.service <<EOF
[Unit]
Description=ArizNodes Vps Deployer Bot
After=network-online.target snap.lxd.daemon.service ariznodes-netfix.service
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=$DIR
Environment=PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/snap/bin
Environment=PYTHONUNBUFFERED=1
ExecStart=$DIR/venv/bin/python -m bot.main
Restart=on-failure
RestartSec=5
RestartPreventExitStatus=2 3 4
StartLimitIntervalSec=0

[Install]
WantedBy=multi-user.target
EOF
cat >/etc/systemd/system/ariznodes-netfix.service <<EOF
[Unit]
Description=ArizNodes: keep container networking working next to Docker/ufw
After=network.target snap.lxd.daemon.service docker.service
[Service]
Type=oneshot
ExecStart=/bin/bash $DIR/netfix.sh
RemainAfterExit=yes
[Install]
WantedBy=multi-user.target
EOF
sed "s|__DIR__|$DIR|" "$DIR/deploy/ariznodes-cli" >/usr/local/bin/ariznodes; chmod +x /usr/local/bin/ariznodes
systemctl daemon-reload
step "Repairing container networking (Docker/ufw safe)" bash "$DIR/netfix.sh"
step "Enabling services" systemctl enable ariznodes ariznodes-netfix
PORTN="$(getenv_ DASH_PORT 8080)"
if [ -z "$(getenv_ DISCORD_TOKEN)" ]; then
  warn "Installed but not started: no token yet. Run  ariznodes env  then  ariznodes start"
else
  step "Starting the bot (the AI trains on its own code at start-up)" systemctl restart ariznodes
  up=0; for _ in $(seq 1 25); do systemctl is-active --quiet ariznodes || break; curl -fs "http://127.0.0.1:${PORTN:-8080}/healthz" >/dev/null 2>&1 && { up=1; break; }; sleep 1; done
  systemctl is-active --quiet ariznodes && ok "Bot service is running" || { bad "Bot stopped. Last log lines:"; journalctl -u ariznodes -n 15 --no-pager | sed 's/^/      /'; }
  [ $up = 1 ] && ok "Website is up on port ${PORTN:-8080}"
fi

n=$((n+1)); say; say "${B}${n}/${TOTAL}  Real-container test${R}"
if [ "$MODE" != upgrade ] && yesno "Create, check and delete a real test container now? (proves servers are real)" y; then selftest "" || true; else warn "Skipped. Run any time:  sudo bash install.sh --selftest"; fi

CID="$(getenv_ DISCORD_CLIENT_ID)"; URL="$(getenv_ DASH_URL)"
say; printf '%s' "$G$B"; say "  ╭──────────────────────────────────────────────────────────╮"; say "  │               ArizNodes V7 is installed ✔                │"; say "  ╰──────────────────────────────────────────────────────────╯"; printf '%s' "$R"
[ -n "$CID" ] && say "  ${B}Invite the bot:${R}  https://discord.com/oauth2/authorize?client_id=$CID&permissions=8&scope=bot%20applications.commands"
say "  ${B}Website:${R}        ${URL:-http://localhost:8080}   (local: http://localhost:${PORTN:-8080})"
say "  ${B}Next steps:${R}"
say "    1. In Discord run  ${B}-nqn_setup${R}  (animated emojis)  and  ${B}-aihelp${R}  (AI assistant)"
say "    2. Deploy your first server:  ${B}-deploy @user${R}   (admins only)"
say "    3. Add nodes:  ${B}sudo bash $DIR/install.sh --create-node${R}"
say "    4. Members can type  ${B}-claim_noprefix${R}  to use commands without the prefix"
say "  ${B}Control:${R}        ariznodes status | logs | restart | env | doctor | selftest | nodes | create-node"
say
exit 0

