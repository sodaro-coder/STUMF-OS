set -e
gh release download try -p STUMF-OS.iso
sudo apt-get update -qq; sudo apt-get install -y -qq qemu-system-x86 ovmf ntfs-3g exfatprogs exfat-fuse >/dev/null 2>&1; sudo chmod 666 /dev/kvm; df -h . /mnt | sed 's/^/=+= /'
python3 - <<'P'
import zipfile,os
z=zipfile.ZipFile("STUMF.v2-MAIN-BRANCH.zip","w",zipfile.ZIP_DEFLATED); t="STUMF.v2-MAIN-BRANCH/"
for n in ("stumf.py","launcher.py"): z.writestr(t+n,"print('stand-in')\n")
for i in range(1300): z.writestr(t+f"d{i%40}/f{i}.bin",os.urandom(16000))
z.close()
P
go() { n=$1; shift; echo "=+= $n: made"; sudo env "$@" bash ventoy.sh STUMF-OS.iso $PWD/$n.img $PWD/STUMF.v2-MAIN-BRANCH.zip >/tmp/$n.make 2>&1 || { sed "s/^/=+= $n: /" /tmp/$n.make | tail -5; return; }; sudo chown $USER $n.img
 python3 vm.py --stick $n.img --script t.sh --file lib.sh --out /tmp/$n --seconds 200 >/dev/null 2>&1 || true; sudo rm -f $n.img; sed "s/^/=+= $n: /" /tmp/$n/test.log | grep -v '\[0' | tail -60; }
go plain A=1; go ntfs KIND=ntfs; go nolabel KIND=nolabel; go old VV=1.0.99
