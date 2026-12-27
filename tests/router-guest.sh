#!/bin/sh
exec >/dev/ttyS0 2>&1
set -ex
trap 'echo FRP_GUEST_FAIL' EXIT
ip addr
if [ -e /sys/class/net/br-lan ]; then net=br-lan;else net=eth0;fi
ip addr add 10.0.2.15/24 dev "$net" 2>/dev/null || true
if command -v opkg;then
 cp /keys/usign.pub "/etc/opkg/keys/$(cat /keys/keyid)"
 usign -V -p /keys/usign.pub -m /packages/Packages
 opkg install /packages/*.ipk
else
 cp /keys/frp-admin.pem /etc/apk/keys/
 apk --no-network add /packages/*.apk
fi
frpc-admin -v
frps-admin -v
ls /etc/frp-admin
/etc/init.d/rpcd restart
sleep 3
ubus call frp-admin status
trap - EXIT
echo FRP_GUEST_OK
