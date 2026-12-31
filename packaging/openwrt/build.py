"""Build packages exclusively from binaries produced by the release matrix."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile

base=Path(__file__).parent
out=Path(os.environ.get('ADMIN_FEED','work/feed')).resolve()
bin_dir=Path(sys.argv[1]).resolve()
version=sys.argv[2].lstrip('v').replace('-admin.','-r')
if '-r' not in version:
    version+='-r1'
tools=Path('work/tools/staging_dir/host/bin').resolve()
apk=tools/'apk'
usign=tools/'usign'
keys=Path('work/signing').resolve()
keys.mkdir(mode=0o700,parents=True,exist_ok=True)
out.mkdir(parents=True,exist_ok=True)
for path in ('keys','deb','apk','ipk'):
    (out/path).mkdir(exist_ok=True)

def run(*cmd,**kw):
    sp.run(cmd,check=True,**kw)

def write(path,data,mode=0o644):
    path.parent.mkdir(exist_ok=True,parents=True)
    path.write_text(data)
    path.chmod(mode)

def copy(path,src,mode=0o644):
    path.parent.mkdir(exist_ok=True,parents=True)
    shutil.copyfile(src,path)
    path.chmod(mode)

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

pin='4ef2852cf0c7993d1c07e92ebfa46f5cdc2d9d748e49b7bf17e270a55a387a14'
reference=base/'frp-admin.pub'
private=Path(os.environ.get('OPENWRT_APK_KEY_FILE',keys/'apk.pem')).resolve()
def check_key(path,public):
    flags=['-pubin'] if public else ['-passin','pass:']
    if not path.is_file():
        sys.exit('Set OPENWRT_APK_KEY_FILE to the shared OpenWrt signing key')
    der=sp.check_output(['openssl','pkey',*flags,'-in',path,'-pubout','-outform','DER'],stdin=sp.DEVNULL)
    if hashlib.sha256(der).hexdigest()!=pin:
        sys.exit('Shared OpenWrt signing key mismatch')
check_key(reference,True)
check_key(private,False)
copy(out/'keys/frp-admin.pem',reference)
if (keys/'usign').exists():
    copy(out/'keys/usign.pub',keys/'usign.pub')
else:
    run(usign,'-G','-s',keys/'usign','-p',out/'keys/usign.pub','-c','frp-admin '+version)
    copy(keys/'usign.pub',out/'keys/usign.pub')
keyid=sp.check_output([usign,'-F','-p',out/'keys/usign.pub'],text=True).strip()
write(out/'keys/keyid',keyid+'\n')

def stage(root,role,target,deb):
    name=role+'-admin'
    write(root/('usr/share/frp-admin/'+role+'.version'),version+'\n')
    copy(root/'usr/bin'/name,bin_dir/(role+'_linux_'+target),0o755)
    copy(root/('usr/share/frp-admin/'+role+'.toml'),base/(role+'.toml'))
    def templ(path,src):
        write(root/path,(base/src).read_text().replace('@ROLE@',role),0o755)
    templ('usr/libexec/frp-admin/'+role+'-setup','setup')
    if deb:
        write(root/('lib/systemd/system/'+name+'.service'),f"""[Unit]
Description=frp-admin {role}
After=network-online.target
Wants=network-online.target
[Service]
UMask=0077
Environment=FRP_ADMIN_RESTART=1 FRP_ADMIN_STATUS=/run/{name}.json
ExecStartPre=/usr/libexec/frp-admin/{role}-setup
ExecStart=/usr/bin/{name} -c /etc/frp-admin/{role}.toml
Restart=on-failure
RestartSec=3
[Install]
WantedBy=multi-user.target
""")
        return
    templ('etc/init.d/'+name,'init')
    write(root/('etc/config/'+role+'_admin'),"config service 'main'\n\toption enabled '0'\n")
    write(root/('lib/upgrade/keep.d/'+name),'/etc/frp-admin/\n/etc/config/'+role+'_admin\n')
    write(root/('etc/uci-defaults/95-'+name),f"""#!/bin/sh
/usr/libexec/frp-admin/{role}-setup
""",0o755)

def luci(root):
    write(root/"usr/share/frp-admin/luci.version",version+"\n")
    res=root/'www/luci-static/resources/frp-admin'
    for asset in ('editor.js','editor.css','codemirror.LICENSE','diff.LICENSE'):
        copy(res/asset,Path('work/router-editor')/asset)
    copy(res/'app.css',base/'app.css')
    write(root/'www/luci-static/resources/view/frp-admin.js',(base/'ui.js').read_text().replace('@PACKAGE@',version))
    copy(root/'usr/libexec/rpcd/frp-admin',base/'rpc',0o755)
    write(root/'usr/share/luci/menu.d/luci-app-frp-admin.json',json.dumps({
      'admin/services/frp-admin':{'title':'FRP Admin','order':70,'action':{'type':'view','path':'frp-admin'},'depends':{'acl':['luci-app-frp-admin']}}
    }))
    write(root/'usr/share/rpcd/acl.d/luci-app-frp-admin.json',json.dumps({
      'luci-app-frp-admin':{'description':'Manage FRP client and server',
        'read':{'ubus':{'frp-admin':['status']}},
        'write':{'ubus':{'frp-admin':['read','write','service']}}}
    }))

def package(folder,kind,arch,role,target):
    folder.mkdir(parents=True,exist_ok=True)
    gui=role=='luci'
    name='luci-app-frp-admin' if gui else role+'-admin'
    depends='luci-base rpcd' if gui else ''
    desc='LuCI for FRP Admin' if gui else 'FRP Admin '+role
    post='''#!/bin/sh
[ -z "$IPKG_INSTROOT" ] || exit 0
'''
    if gui:
        post+='''rm -f /tmp/luci-indexcache*
/etc/init.d/rpcd restart >/dev/null 2>&1 || true
'''
    else:
        post+=f'/usr/libexec/frp-admin/{role}-setup || exit 1\n'
        if kind=='deb':
            post+='if [ -d /run/systemd/system ]; then systemctl daemon-reload; systemctl try-restart '+name+'; fi\n'
        else:
            post+=f'''if [ "$(uci -q get {role}_admin.main.enabled)" = 1 ]; then
 /etc/init.d/{name} enable
 /etc/init.d/{name} restart
fi
'''
    post+='exit 0\n'
    pre='#!/bin/sh\nexit 0\n'
    if not gui:
        if kind=='deb':
            pre=f'#!/bin/sh\nif [ -d /run/systemd/system ];then systemctl stop {name} || true;fi\nexit 0\n'
        else:
            pre=f'#!/bin/sh\n[ -n "$IPKG_INSTROOT" ] || /etc/init.d/{name} stop || true\nexit 0\n'
    with tempfile.TemporaryDirectory() as td:
        tmp=Path(td)
        root=tmp/'root'
        if gui: luci(root)
        else: stage(root,role,target,kind=='deb')
        write(tmp/'postinst',post,0o755)
        write(tmp/'prerm',pre,0o755)
        if kind=='apk':
            if not gui:
                conf='/etc/config/'+role+'_admin'
                write(root/('lib/apk/packages/'+name+'.conffiles'),conf+'\n')
                write(root/('lib/apk/packages/'+name+'.conffiles_static'),conf+' '+digest(root/conf[1:])+'\n')
            dest=folder/f'{name}-{version}.apk'
            args=[]
            for k,v in dict(name=name,version=version,description=desc,arch=arch,license='Apache-2.0',origin=name,maintainer='dixtdf',url='https://github.com/dixtdf/frp-admin',depends=depends).items():
                if v: args+=['--info',k+':'+v]
            for k,v in [('post-install','postinst'),('post-upgrade','postinst'),('pre-deinstall','prerm')]:
                args+=['--script',k+':'+str(tmp/v)]
            run('sudo','chown','-R','0:0',root)
            run('sudo',apk,'mkpkg',*args,'--files',root,'--sign',private,'--output',dest)
            run('sudo','chown','-R',f'{os.getuid()}:{os.getgid()}',root,dest)
            run(apk,'verify','--keys-dir',out/'keys',dest)
            return
        ver=version.replace('-r','-') if kind=='deb' else version
        control=f"""Package: {name}
Version: {ver}
Architecture: {arch}
Maintainer: dixtdf <dixtdf@users.noreply.github.com>
Section: net
Description: {desc}
"""
        if depends: control+='Depends: '+depends.replace(' ',', ')+'\n'
        dest=folder/f'{name}_{ver}_{arch}.{kind}'
        directory=root/'DEBIAN' if kind=='deb' else tmp/'control'
        write(directory/'control',control)
        copy(directory/'postinst',tmp/'postinst',0o755)
        copy(directory/'prerm',tmp/'prerm',0o755)
        if kind=='deb':
            run('dpkg-deb','--root-owner-group','-Zgzip','--build',root,dest)
            return
        if not gui: write(directory/'conffiles','/etc/config/'+role+'_admin\n')
        write(tmp/'debian-binary','2.0\n')
        for filename,src in [('control',directory),('data',root)]:
            run('tar','--owner=0','--group=0','--numeric-owner','-czf',tmp/(filename+'.tar.gz'),'-C',src,'.')
        run('tar','--owner=0','--group=0','--numeric-owner','-czf',dest,'-C',tmp,'./debian-binary','./control.tar.gz','./data.tar.gz')
        return control

arches={
 'amd64':'x86_64',
 'arm64':'aarch64_generic aarch64_cortex-a53 aarch64_cortex-a72 aarch64_cortex-a76 aarch64_armv8-a aarch64_cortex-a55',
 'arm_hf':'arm_cortex-a7_neon-vfpv4 arm_cortex-a7_vfpv4 arm_cortex-a9_vfpv3-d16 arm_cortex-a15_neon-vfpv4',
 'arm':'arm_cortex-a7 arm_cortex-a9 arm_arm1176jzf-s_vfp arm_arm926ej-s',
 'mipsle':'mipsel_24kc mipsel_74kc mipsel_mips32 mipsel_24kc_24kf',
 'mips':'mips_24kc mips_4kec mips_mips32',
 'mips64':'mips64_octeonplus mips64_mips64r2',
 'mips64le':'mips64el_mips64r2',
 'riscv64':'riscv64_generic riscv64_riscv64',
 '386':'i386_pentium4 i386_pentium-mmx',
 'loong64':'loongarch64_generic'
}
test=os.getenv('SMOKE')=='1'
for kind in ['apk','ipk']:
    common=out/kind/'common'
    header=package(common,kind,'noarch' if kind=='apk' else 'all','luci','')
    for target,names in arches.items():
        if test and target!='amd64':continue
        for arch in names.split():
            folder=out/kind/arch
            print('Building',kind,arch,flush=True)
            folder.mkdir(exist_ok=True)
            for gui in common.iterdir():copy(folder/gui.name,gui)
            headers={'luci':header}
            for role in ['frpc','frps']:
                headers[role]=package(folder,kind,arch,role,target)
            if kind=='apk':
                run(apk,'mkndx','--keys-dir',out/'keys','--sign',private,'--output','packages.adb',*[p.name for p in folder.glob('*.apk')],cwd=folder)
            else:
                index=''
                for file in sorted(folder.glob('*.ipk')):
                    index+=headers[file.name[:4]]+f'Filename: {file.name}\nSize: {file.stat().st_size}\nSHA256sum: {digest(file)}\n\n'
                write(folder/'Packages',index)
                run(usign,'-S','-m',folder/'Packages','-s',keys/'usign')
                run('gzip','-kf',folder/'Packages')
for target,arch in [('amd64','amd64'),('arm64','arm64'),('arm_hf','armhf'),('arm','armel'),('386','i386'),('riscv64','riscv64'),('mipsle','mipsel'),('mips64le','mips64el')]:
    if test and target!='amd64':continue
    for role in ['frpc','frps']:package(out/'deb','deb',arch,role,target)
write(out/'version',version+'\n')
