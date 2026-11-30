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
