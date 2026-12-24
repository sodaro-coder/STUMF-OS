set -e; run=51583394359
gh run download $run -n iso -D /tmp/i
sudo apt-get update -qq; sudo apt-get install -y -qq qemu-system-x86 ovmf >/dev/null 2>&1; sudo chmod 666 /dev/kvm
python3 vm.py --stick /tmp/i/STUMF-OS.iso --script t.sh --file lib.sh --out /tmp/o --seconds 240 || true
sed 's/^/=+= /' /tmp/o/test.log | grep -v '\[0' | tail -80
