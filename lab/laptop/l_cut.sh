# the power goes out while the system is being copied
. /run/lab/lib.sh
wait_for 'systemctl is-active greetd' 120
(printf '1\nAj\ngood word\nERASE\n' | stumf-os install-pc 2>&1 | tee -a $L) &
wait_for 'grep -q "3/5" /run/lab.log' 300 || { bad "it got to copying"; finish; exit; }
sleep 20; say "@@cut"; sleep 60
