#!/usr/bin/env bash
set -euo pipefail
mkdir -p work
fetch(){
 local v=$1 name=$2 sha=$3 file=work/$2
 if ! test -s "$file"; then
   for attempt in 1 2 3 4 5; do
     curl --http1.1 -fLsS --connect-timeout 15 --max-time 120 -C - "https://downloads.openwrt.org/releases/$v/targets/x86/64/$name" -o "$file" && break
     sleep "$attempt"
   done
 fi
 echo "$sha  $file"|sha256sum -c -
}
fetch 25.12.0 openwrt-imagebuilder-25.12.0-x86-64.Linux-x86_64.tar.zst 9e37b624ee695cd19606ae9f1f4a34bdf5146e352289babe815c32d896035104
mkdir -p work/tools
tar --zstd -xf work/openwrt-imagebuilder-25.12*.zst -C work/tools --strip-components=1
for v in 24.10.0 25.12.0; do
 if [[ $v = 24* ]];then
  kernel=2a0deaeab7dd3edf23c68597e1c79e0bd0f1ad92381cc90b3abd0187e96f28fe
  root=25c1e8682bd3c4950be6480d859257bb5c86d5be36589824d43141986fe64d93
 else
  kernel=3e3062c5497c5f81b394ae173e876166a09ccd8c401c26ba7331a71f2b3e15b3
  root=11c2f26b9d48c02cbdb3b63d499e1f6413ed62bcdbbea78937b12279b95acb1e
 fi
 fetch "$v" "openwrt-$v-x86-64-generic-kernel.bin" "$kernel"
 fetch "$v" "openwrt-$v-x86-64-rootfs.tar.gz" "$root"
done
find work/tools -name apk -o -name usign -o -name po2lmo
for f in work/*rootfs.tar.gz;do tar tf "$f"|grep -E 'luci.js|rpcd/(luci|ucode)|bin/(opkg|apk)$|uhttpd$';done
