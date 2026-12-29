#!/bin/sh
# Use on the OpenWrt host with two pre-downloaded archives. Supply the two
# digests from GitHub release metadata obtained over an authenticated channel.
set -eu
umask 077
die() { echo "$*" >&2; exit 1; }
[ "$#" = 5 ] || die "usage: upgrade.sh frpc|frps NEW.tar SHA256 PREVIOUS.tar SHA256"
case "$1" in frpc|frps) role=$1;; *) die "unknown role";; esac
. /etc/openwrt_release
arch=$DISTRIB_ARCH
case "$arch" in ''|*[!A-Za-z0-9_-]*) die "invalid architecture";; esac
if command -v opkg >/dev/null; then fmt=ipk; else fmt=apk; fi
base=/usr/share/frp-admin
cfg=/etc/frp-admin/$role.toml
state=/var/run/$role-admin.json
test -s "$base/$role.version" && test -s "$cfg" || die "no installed service"
[ ! -e "$cfg.pending" ] && [ ! -e "$cfg.admin-pending" ] || die "trial in progress"
work=$(mktemp -d /tmp/frp-upgrade.XXXXXX)
trap 'rm -rf "$work"' EXIT
prepare() {
    dest=$work/$1
    [ "${#3}" = 64 ] && [ "$(sha256sum "$2" | cut -d' ' -f1)" = "$3" ] || die "archive digest mismatch"
    mkdir "$dest"
    tar -xf "$2" -C "$dest" keys version "$fmt/$arch" || die "invalid archive"
    dir=$dest/$fmt/$arch
    test -s "$dest/version" || die "missing revision"
    if [ "$fmt" = ipk ]; then
        usign -V -p "$dest/keys/usign.pub" -m "$dir/Packages" || die "invalid feed signature"
        for pkg in "$dir"/*.ipk; do
            expected=$(awk -v file="$(basename "$pkg")" '$1=="Filename:" {take=$2==file} take && $1=="SHA256sum:" {print $2}' "$dir/Packages")
            [ "$(sha256sum "$pkg" | cut -d' ' -f1)" = "$expected" ] || die "invalid package digest"
        done
    else
        apk --no-network --keys-dir "$dest/keys" verify "$dir"/*.apk || die "invalid package signature"
    fi
}
prepare next "$2" "$3"
prepare old "$4" "$5"
old=$(cat "$work/old/version")
[ "$old" = "$(cat "$base/$role.version")" ] || die "recovery archive must match the installed version"
gui=no
if [ -s "$base/luci.version" ]; then
    case "$(cat "$base/luci.version")" in
      "$old") gui=yes;;
      "$(cat "$work/next/version")") ;;
      *) die "LuCI requires a matching recovery archive";;
    esac
fi
running=$(uci -q get "${role}_admin.main.enabled" || echo 0)
registered=$(jsonfilter -i "$state" -e '@.registered' 2>/dev/null || true)
cp -p "$cfg" "$work/config"
cp -p "/etc/config/${role}_admin" "$work/uci"
install_set() {
    dir=$work/$1/$fmt/$arch
    rev=$(cat "$work/$1/version")
    keys=$work/$1/keys
    set -- "$dir"/"$role"-admin*."$fmt"
    if [ "$gui" = yes ]; then set -- "$@" "$dir"/luci-app-frp-admin*."$fmt"; fi
    if [ "$fmt" = ipk ]; then
        opkg --force-downgrade install "$@" || return 1
    else
        apk --no-network --keys-dir "$keys" add "$@" || return 1
        # A local apk filename pins world to its digest. Resolve the names
        # against the verified index to allow future native upgrades.
        set -- "$role-admin"
        if [ "$gui" = yes ]; then set -- "$@" luci-app-frp-admin; fi
        apk --no-network --keys-dir "$keys" --repository "$dir/packages.adb" add "$@" || return 1
    fi
    [ "$(cat "$base/$role.version")" = "$rev" ] || return 1
    if [ "$gui" = yes ]; then [ "$(cat "$base/luci.version")" = "$rev" ] || return 1; fi
    "$role-admin" verify -c "$cfg" >/dev/null 2>&1 || return 1
    [ "$running" = 1 ] || return 0
    # postinst may already have launched a registered client. Do not
    # interrupt a file transaction with a second unconditional restart.
    if ! pidof "$role-admin" >/dev/null || [ "$(readlink "/proc/$(pidof "$role-admin" | cut -d' ' -f1)/exe")" != "/usr/bin/$role-admin" ]; then
        /etc/init.d/"$role-admin" restart || return 1
    fi
    for i in $(seq 1 40); do
        if [ "$(jsonfilter -i "$state" -e '@.online' 2>/dev/null)" = true ];then
            if [ "$registered" != true ] || [ "$(jsonfilter -i "$state" -e '@.registered')" = true ];then return 0;fi
        fi
        sleep 1
    done
    return 1
}
if install_set next;then echo "Verified $role $rev"; exit 0;fi
echo "Update failed, restoring $old" >&2
/etc/init.d/"$role-admin" stop || true
cp -p "$work/config" "$cfg"
cp -p "$work/uci" "/etc/config/${role}_admin"
install_set old || die "manual recovery required"
echo "Restored $role $old" >&2
exit 2
