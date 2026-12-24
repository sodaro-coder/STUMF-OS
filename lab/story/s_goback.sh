. /run/lab/slib.sh
t "going back to the version before, by hand" 'stumf-os back'; t "one that failed can't be picked" '! stumf-os back $(ls -d /run/stumf-os/top/stumfos/sys/*sick 2>/dev/null | xargs -r basename) 2>/dev/null || true'
mkdir -p /run/b; mount /dev/sda2 /run/b; t "the menu starts it next" "tr -d '#' </run/b/grub2/stumf-os.env | grep -q stumf_good=$(cat $S/version.old)"; umount /run/b
stumf-os bench | tee -a $L | tail -30; stumf-os security | tee -a $L | tail -40
finish
