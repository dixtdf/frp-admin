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
sudo cp -r work/feed/keys "$root/keys"
if [[ $v = 24* ]];then fmt=ipk;else fmt=apk;fi
sudo cp -r work/feed/$fmt/x86_64 "$root/packages"
sudo cp -r work/previous/$fmt/x86_64 "$root/previous"
sudo cp work/feed/version "$root/expected-version"
sudo cp packaging/openwrt/upgrade.sh "$root/upgrade.sh"
for feed in feed previous; do
 sudo tar cf "$root/$feed.tar" -C "work/$feed" keys version "$fmt/x86_64"
done
sudo cp tests/router-guest.sh "$root/etc/rc.local"
sudo chmod 755 "$root/etc/rc.local"
sudo mkdir -p "$root/etc/frp-admin"
sudo openssl req -x509 -nodes -newkey rsa:2048 -keyout "$root/etc/frp-admin/server.key" -out "$root/etc/frp-admin/ca.crt" -subj '/CN=localhost' -addext 'subjectAltName=IP:127.0.0.1' -days 2 2>/dev/null
truncate -s 384M "$disk"
sudo mkfs.ext4 -q -F -d "$root" "$disk"
qemu-system-x86_64 -m 512 -smp 2 -cpu max -nographic -no-reboot \
 -kernel work/openwrt-$v-*kernel.bin -append 'root=/dev/sda rootwait rw console=ttyS0' \
 -drive file="$disk",format=raw,if=ide \
 -nic user,model=virtio-net-pci,restrict=on,hostfwd=tcp:127.0.0.1:2222-:22,hostfwd=tcp:127.0.0.1:8080-:80 \
 >work/serial-$v.log 2>&1 </dev/null &
pid=$!
trap 'kill "$pid" || true' EXIT
sshargs=(-p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=2 -o BatchMode=yes -i "work/key-$v" root@127.0.0.1)
guest(){ timeout 180 ssh "${sshargs[@]}" "$@"; }
for i in {1..40};do
 if grep -q FRP_GUEST_FAIL work/serial-$v.log;then tail -60 work/serial-$v.log;exit 1;fi
 if grep -q FRP_GUEST_OK work/serial-$v.log && guest "ubus call system board && ls /www && ls /usr/libexec/rpcd" 2>/dev/null;then break;fi
 sleep 2
done
tail -32 work/serial-$v.log
grep -q FRP_GUEST_OK work/serial-$v.log
guest 'if command -v opkg;then opkg list-installed;else apk list --installed;fi' |grep -E 'rpcd|luci|uhttpd|apk|opkg' || { tail -60 work/serial-$v.log;exit 1; }
if ! python3 tests/router-browser.py "$v";then
 guest 'ubus call frp-admin status; logread | grep -E "frp|rpcd" | tail -20'
 exit 1
fi
guest 'wget -qO- http://127.0.0.1:18111/' |grep -i html
guest 'test -s /etc/frp-admin/device.key && /etc/init.d/frpc-admin restart && sleep 2 && ubus call frp-admin status'
guest 'set -e
sha256sum /etc/frp-admin/device.key /etc/frp-admin/frp[cs].toml >/tmp/expected
new=$(sha256sum /feed.tar | cut -d" " -f1)
old=$(sha256sum /previous.tar | cut -d" " -f1)
if sh /upgrade.sh frpc /feed.tar "$old" /previous.tar "$old";then exit 1;fi
test "$(cat /usr/share/frp-admin/frpc.version)" = 0.0.1-r1
sed "/^    .*verify -c/i\    [ \"\$rev\" != \"\$(cat /expected-version)\" ] || return 1" /upgrade.sh >/tmp/bad-upgrade.sh
rc=0
sh /tmp/bad-upgrade.sh frpc /feed.tar "$new" /previous.tar "$old" || rc=$?
test "$rc" = 2
test "$(cat /usr/share/frp-admin/frpc.version)" = 0.0.1-r1
sha256sum -c /tmp/expected
sh /upgrade.sh frpc /feed.tar "$new" /previous.tar "$old"
sh /upgrade.sh frps /feed.tar "$new" /previous.tar "$old"
for part in frpc frps luci; do
 test "$(cat /usr/share/frp-admin/$part.version)" = "$(cat /expected-version)"
 echo "Upgraded $part to $(cat /expected-version)"
done
sha256sum -c /tmp/expected
for role in frpc frps; do
 test "$(uci get ${role}_admin.main.enabled)" = 1
 /etc/init.d/$role-admin enabled
done'
python3 tests/router-browser.py "$v" "$(cat work/feed/version)"
