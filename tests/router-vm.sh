#!/usr/bin/env bash
set -euo pipefail
v=$1
root=$PWD/work/root-$v
disk=$PWD/work/$v.img
mkdir -p "$root"
sudo tar xf work/openwrt-$v-*rootfs.tar.gz -C "$root"
ssh-keygen -q -N '' -t ed25519 -f work/key-$v
sudo mkdir -p "$root/etc/dropbear"
sudo install -m 600 "work/key-$v.pub" "$root/etc/dropbear/authorized_keys"
sudo tee "$root/etc/uci-defaults/99-test" >/dev/null <<'EOF'
uci set network.lan.ipaddr=10.0.2.15
uci set network.lan.netmask=255.255.255.0
uci set network.lan.gateway=10.0.2.2
uci commit network
EOF
truncate -s 384M "$disk"
sudo mkfs.ext4 -q -F -d "$root" "$disk"
qemu-system-x86_64 -m 512 -smp 2 -cpu max -nographic -no-reboot \
 -kernel work/openwrt-$v-*kernel.bin -append 'root=/dev/sda rootwait rw console=ttyS0' \
 -drive file="$disk",format=raw,if=ide \
 -nic user,model=e1000,restrict=on,hostfwd=tcp:127.0.0.1:2222-:22,hostfwd=tcp:127.0.0.1:8080-:80 \
 >work/serial-$v.log 2>&1 </dev/null &
pid=$!
trap 'kill "$pid" || true' EXIT
sshargs=(-p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=2 -o BatchMode=yes -i "work/key-$v" root@127.0.0.1)
guest(){ timeout 6 ssh "${sshargs[@]}" "$@"; }
for i in {1..19};do
 if guest "ubus call system board && ls /www && ls /usr/libexec/rpcd" 2>/dev/null;then break;fi
 sleep 2
done
guest 'if command -v opkg;then opkg list-installed;else apk list --installed;fi' |grep -E 'rpcd|luci|uhttpd|apk|opkg' || { tail -60 work/serial-$v.log;exit 1; }
