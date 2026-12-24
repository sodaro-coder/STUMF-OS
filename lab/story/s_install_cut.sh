. /run/lab/slib.sh
I=$(INST); (python3 -I "$I" --image "$(IMG)" --user tester 2>&1 | tee -a $L) &
wait_for "grep -q '^2/5' $L" 400; sleep 3
say "@@cut now"; sleep 60
