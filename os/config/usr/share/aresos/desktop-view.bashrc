# The AresOS desktop's message window (package 23). It is set up like the
# recovery terminal (aresos-terminal --recovery): the system PATH and never
# his own ~/.bashrc, so a broken file of his cannot hide what to do. Then it
# shows the supervisor's message and offers `retry`, and `restart` (package 25:
# save the home, close Minecraft and start it again).
. /usr/share/aresos/bashrc
if [ -n "${ARESOS_DESKTOP_VIEW:-}" ] && [ -r "$ARESOS_DESKTOP_VIEW" ]; then
    /usr/bin/cat -- "$ARESOS_DESKTOP_VIEW"
    printf '\n'
fi
unset ARESOS_DESKTOP_VIEW
retry() { /usr/libexec/aresos-desktop retry; }
restart() { /usr/libexec/aresos-desktop restart; }
if [ "${ARESOS_DESKTOP_HOME_RECOVERY:-}" = 1 ]; then
    retry() { /usr/libexec/aresos-desktop retry --home; }
    world() { /usr/libexec/aresos-desktop world "$@"; }
fi
unset ARESOS_DESKTOP_HOME_RECOVERY

# Foot sends HUP on a window close and otherwise forwards the shell's status.
# A deliberate close still succeeds after a command such as retry was refused.
trap 'exit 0' HUP EXIT
