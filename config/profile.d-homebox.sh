# shellcheck shell=sh
# Shows the homebox dashboard when you sign in (SSH or Alt+F2). Turn off: touch ~/.hushdash
case $- in *i*) [ -f "$HOME/.hushdash" ] || /opt/stacks/homebox/scripts/dash.sh 2>/dev/null ;; esac
