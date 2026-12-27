#!/bin/sh
exec >/dev/ttyS0 2>&1
set -e
trap 'echo FRP_GUEST_FAIL' EXIT
ip addr
if [ -e /sys/class/net/br-lan ]; then net=br-lan;else net=eth0;fi
ip addr add 10.0.2.15/24 dev "$net" 2>/dev/null || true
if command -v opkg;then
 cp /keys/usign.pub "/etc/opkg/keys/$(cat /keys/keyid)"
 usign -V -p /keys/usign.pub -m /previous/Packages
 opkg install /previous/*.ipk
else
 cp /keys/frp-admin.pem /etc/apk/keys/
 apk --no-network add /previous/*.apk
fi
for part in frpc frps luci; do
 test "$(cat /usr/share/frp-admin/$part.version)" = 0.0.1-r1
done
# The stock image protects LuCI with the root account.  Set a disposable
# credential inside this isolated CI guest so the browser test exercises the
# plugin instead of stopping at the login form.
printf 'integration-only\nintegration-only\n' | passwd root
frpc-admin -v
frps-admin -v
ls /etc/frp-admin
/etc/init.d/rpcd restart
sleep 3
ubus call frp-admin status
trap - EXIT
echo FRP_GUEST_OK
