. /run/lab/slib.sh
(python3 -I -c 'import sys;sys.path.insert(0,"/usr/lib/stumf-os")
from stumfos import osupdate
osupdate.build(why="lab cut",packages=True)' 2>&1 | tee -a $L) &
wait_for 'ls -d /run/stumf-os/top-*/stumfos/sys/* | sed s,.*/,, | sort -u | wc -l | grep -qx 3' 200; sleep 6; ls -d /run/stumf-os/top-*/stumfos/sys/* | tee -a $L; say "@@cut now"; sleep 60
