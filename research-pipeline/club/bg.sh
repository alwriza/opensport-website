#!/bin/bash
# Run a command detached from the notebook cell (IPython refuses a trailing &):
#   bash bg.sh LOGFILE command args...
log=$1; shift
nohup "$@" > "$log" 2>&1 < /dev/null &
echo "started pid $! -> $log"
