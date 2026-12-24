set -e
gh release download try -p STUMF-OS.iso
sudo apt-get update -qq; sudo apt-get install -y -qq qemu-system-x86 ovmf >/dev/null 2>&1; sudo chmod 666 /dev/kvm
for m in 1536:1 2048:2; do python3 vm.py --stick STUMF-OS.iso --script t.sh --file lib.sh --out /tmp/$m --seconds 700 --mem ${m%:*} --cpus ${m#*:} >/dev/null 2>&1 & done; wait
for m in 1536:1 2048:2; do sed "s/^/=+= $m: /" /tmp/$m/test.log | grep -v '\[0' | tail -60; done
