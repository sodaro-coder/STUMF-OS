. /run/lab/slib.sh
t "this is the old Fedora" '! grep -q stumfos= /proc/cmdline && [ -d /home/tester ]'
stumf_up && ok "STUMF's stand-in runs there" || bad "STUMF's stand-in runs there"
cp /run/lab/fullstumf.py /tmp/full.py; chmod 644 /tmp/full.py; as python3 /tmp/full.py /home/tester && ok "a full STUMF: every kind of key, memory, chats, contacts" || bad "a full STUMF"
mkdir -p /opt/stumf-voice; echo a voice >/opt/stumf-voice/voice.onnx; as ln -sf /opt/stumf-voice/voice.onnx /home/tester/.stumf/voice.onnx
prints >$S/prints.before; his >$S/his.before; cp /etc/shadow /root/shadow.before; wc -l $S/prints.before | tee -a "$L"
finish
