#!/bin/bash
# STUMF OS: before the PC goes on from the startup files into the system, look whether that system can start at all (whole.sh).
check() { return 0; }
depends() { echo base; }
install() { inst_hook pre-pivot 99 "$moddir/whole.sh"; }
