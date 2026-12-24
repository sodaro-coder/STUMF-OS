. /run/lab/slib.sh
t "going back to the version before, by hand" 'stumf-os back'; s=$(stumf-os status --json | python3 -c 'import json,sys;print(next(x["version"] for x in json.load(sys.stdin)["systems"] if x["version"].endswith("sick")))'); t "one that failed can't be picked" "[ -n '$s' ] && ! stumf-os back '$s'"
mkdir -p /run/b; mount /dev/sda2 /run/b; t "the menu starts it next" "tr -d '#' </run/b/grub2/stumf-os.env | grep -q stumf_good=$(cat $S/version.old)"; umount /run/b
stumf-os bench | tee -a $L | tail -30; stumf-os security | tee -a $L | tail -40
finish
