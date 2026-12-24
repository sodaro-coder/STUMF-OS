. /run/lab/slib.sh
I=$(INST); t "the installer says the PC fits" "python3 -I $I --look --user tester"
D=/home/tester/.stumf; cp -a $D/wholesale.json /root/w; echo '{"leads": [1' >$D/wholesale.json; mv $D/secret.key /root/k
python3 -I "$I" --image "$(IMG)" --user tester </dev/null >/run/bad 2>&1; tail -12 /run/bad | tee -a $L
t "a damaged file and a missing one stop it before anything is changed" 'grep -q "wholesale.json: its text is broken" /run/bad && grep -q "the file that unlocks them is missing" /run/bad && grep -q "^STOPPED" /run/bad && [ ! -e /boot/grub2/stumf-os.cfg ]'
cp -a /root/w $D/wholesale.json; mv /root/k $D/secret.key; c=$(python3 -c "import cryptography as c;print(c.__path__[0])"); mv $c /root/c      # a Fedora without the program that opens locked keys: the new system's own one does it
python3 -I "$I" --image "$(IMG)" --user tester </dev/null 2>&1 | tee /run/good | tee -a $L; [ "${PIPESTATUS[0]}" = 0 ] && ok "the installer finished" || bad "the installer finished"
prints >$S/prints.now; t "nothing of Fedora changed" "diff $S/prints.before $S/prints.now | head -5 | tee /dev/stderr | wc -l | grep -qx 0"
t "Fedora's own check likes the menu" 'grub2-script-check /boot/grub2/custom.cfg && grub2-script-check /boot/grub2/stumf-os.cfg'
t "a second run says it's there already or starts clean" "python3 -I $I --image $(IMG) --user nobody 2>&1 | grep -q STOPPED"
mv /root/c $c
t "it lists every key by name and no value" 'grep -q "Groq key" /run/good && grep -q "STUMF.s Gmail password" /run/good && grep -q "Memory: 420 entries" /run/good && ! grep -q "value-of" /run/good'
t "the record holds no value" '! grep -rq "value-of" /run/stumf-os-* 2>/dev/null'
df -h / | tee -a $L
finish
