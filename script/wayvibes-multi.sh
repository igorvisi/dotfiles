#!/bin/sh
# Keep WayVibes running for all available keyboards.
# Detects from /dev/input/by-id/*-event-kbd and /dev/input/by-path/*-event-kbd,
# plus *-event-mouse entries (some wireless combos like the Logitech K400 Plus
# are reported by the kernel as mouse interfaces even though they carry a
# keyboard), deduplicates by resolved event path and by device name, skips
# touchpads and mice, waits for each device, then launches one WayVibes per
# unique keyboard name (WayVibes selects by exact name). The device list is
# monitored so hot-plugging a keyboard restarts the managed instances.
#
# WayVibes aborts in pa_channel_map_init_extend (libpulse) when its pulse
# backend queries the default sink before one is enumerated: WirePlumber has
# not created the sink yet, the sink info stays zeroed, miniaudio reports
# success anyway, and channels == 0 fails the pa_channels_valid() assertion.
# "pactl info" succeeds as soon as the pulse socket exists, before any sink,
# so wait_audio is not enough: we must also wait for a sink with a usable
# channel count before launching any WayVibes instance.

SOUNDPACK="$HOME/.wayvibes/soundpacks/cherrymx-black-pbt"
# Pinned build: commit ff2042eef16c94bda6b14d6f87dc9287ab75bcf3 (r104.ff2042e).
# Do not replace with the AUR /usr/bin/wayvibes; this binary is intentionally frozen.
WAYVIBES_BIN="$HOME/.local/bin/wayvibes-pinned"
AUDIO_TIMEOUT=50
DEVICE_TIMEOUT=30
DEVICE_POLL_INTERVAL=1
LOCKFILE="/tmp/wayvibes-multi.lock"
wayvibes_pids=""

[ -x "$WAYVIBES_BIN" ] || {
    echo "wayvibes-multi: $WAYVIBES_BIN is missing or not executable" >&2
    exit 1
}

# Single-instance guard: niri's spawn-sh-at-startup orphans the previous
# manager to systemd --user on niri restart, so two managers can run
# concurrently and each launch a wayvibes for the same keyboard -> double
# discordant sound.
# Migration: old managers (pre-lock) have no flock; the new one must kill
# them before taking the lock. After migration, flock alone is enough.
# Only kill older PIDs (_pid < $$) so two newly started managers do not kill
# each other (race both-die).
# pgrep -f also matches shells or editors that merely mention the path:
# verify that argv[1] really is this script before killing.
_self=$(readlink -f "$0" 2>/dev/null)
for _pid in $(pgrep -f "wayvibes-multi\.sh" 2>/dev/null); do
    [ "$_pid" != "$$" ] || continue
    [ "$_pid" -lt "$$" ] 2>/dev/null || continue
    _arg=$(tr '\0' '\n' <"/proc/$_pid/cmdline" 2>/dev/null | sed -n '2p')
    [ -n "$_arg" ] || continue
    [ "$(readlink -f "$_arg" 2>/dev/null)" = "$_self" ] || continue
    kill "$_pid" 2>/dev/null || true
done
sleep 0.5

exec 9>"$LOCKFILE"
# L'ancien manager tué met un peu de temps à libérer le flock (trap stop_wayvibes).
# On retry 10x 0.5s pour éviter le race both-die où deux nouveaux s'entretuent
# et aucun ne récupère le verrou.
_flock_tries=0
while ! flock -n 9 2>/dev/null; do
    _flock_tries=$((_flock_tries + 1))
    if [ "$_flock_tries" -ge 10 ]; then
        echo "wayvibes-multi: another instance holds $LOCKFILE, exiting" >&2
        exit 0
    fi
    sleep 0.5
done

# On détient le verrou: purger les wayvibes orphelins laissés par l'ancien manager
pkill -x wayvibes 2>/dev/null || true
pkill -x wayvibes-pinned 2>/dev/null || true

wait_audio() {
    attempts=0
    until pactl info >/dev/null 2>&1; do
        attempts=$((attempts + 1))
        [ "$attempts" -ge "$AUDIO_TIMEOUT" ] && return 1
        sleep 0.1
    done
}

wait_sink() {
    attempts=0
    while ! pactl get-sink-volume '@DEFAULT_SINK@' >/dev/null 2>&1 \
        || ! pactl list sinks 2>/dev/null | grep -q 'Sample Specification:.* [1-9][0-9]*ch '; do
        attempts=$((attempts + 1))
        [ "$attempts" -ge "$AUDIO_TIMEOUT" ] && return 1
        sleep 0.2
    done
}

wait_device() {
    attempts=0
    while [ ! -e "$1" ]; do
        attempts=$((attempts + 1))
        [ "$attempts" -ge "$DEVICE_TIMEOUT" ] && return 1
        sleep 1
    done
}

device_name() {
    real=$(readlink -f "$1")
    namefile="/sys/class/input/$(basename "$real")/device/name"
    [ -f "$namefile" ] && cat "$namefile"
}

is_keyboard() {
    case "$1" in
        *[Tt]ouchpad*|*[Ss]tylus*|[Ee]LAN*|[Ss]ynaptics*|[Ww]acom*|\
        *[Mm]ouse*|*[Cc]onsumer*|*[Ss]ystem*|*[Cc]ontrol*|*[Hh]otkey*|\
        *[Vv]irtual*|*[Pp]ower*|*[Bb]utton*|*[Ss]witch*|*[Ll]id*) return 1 ;;
        *) return 0 ;;
    esac
}

keyboard_devices() {
    seen_names=""
    for kbd in /dev/input/by-id/*-event-kbd /dev/input/by-id/*-event-mouse \
        /dev/input/by-path/*-event-kbd /dev/input/by-path/*-event-mouse; do
        [ -e "$kbd" ] || continue
        real=$(readlink -f "$kbd")
        name=$(device_name "$kbd")
        [ -n "$name" ] && is_keyboard "$name" || continue
        # WayVibes selects by exact name (first match), so a second device
        # sharing the same name can only duplicate the first one's sound.
        case " $seen_names " in *" $name "*) continue ;; esac
        seen_names="$seen_names $name"
        printf '%s\n' "$real"
    done | sort -u
}

stop_wayvibes() {
    for pid in $wayvibes_pids; do
        kill "$pid" 2>/dev/null || true
    done
    for pid in $wayvibes_pids; do
        wait "$pid" 2>/dev/null || true
    done
    wayvibes_pids=""
}

wayvibes_running() {
    [ -n "$wayvibes_pids" ] || return 1
    for pid in $wayvibes_pids; do
        kill -0 "$pid" 2>/dev/null || return 1
    done
}

start_wayvibes() {
    seen=""
    seen_names=""

    for kbd in /dev/input/by-id/*-event-kbd /dev/input/by-id/*-event-mouse \
        /dev/input/by-path/*-event-kbd /dev/input/by-path/*-event-mouse; do
        [ -e "$kbd" ] || continue

        real=$(readlink -f "$kbd")
        case " $seen " in *" $real "*) continue ;; esac
        seen="$seen $real"

        name=$(device_name "$kbd")
        [ -n "$name" ] && is_keyboard "$name" || continue

        # One instance per unique name: --device-name cannot distinguish two
        # devices that expose the same name (e.g. two "Logitech USB Receiver").
        case " $seen_names " in *" $name "*) continue ;; esac
        seen_names="$seen_names $name"

        wait_device "$kbd" || continue
        "$WAYVIBES_BIN" --device-name "$name" "$SOUNDPACK" -v 0.5 &
        wayvibes_pids="$wayvibes_pids $!"
    done
}

wait_audio || exit 1
wait_sink || exit 1

trap 'stop_wayvibes; exit 0' HUP INT TERM EXIT

active_devices=""
while :; do
    current_devices=$(keyboard_devices)
    if [ "$current_devices" != "$active_devices" ] || ! wayvibes_running; then
        # Let all interfaces of a newly added device settle before rescanning.
        sleep "$DEVICE_POLL_INTERVAL"
        current_devices=$(keyboard_devices)
        stop_wayvibes
        start_wayvibes
        active_devices=$current_devices
    fi
    sleep "$DEVICE_POLL_INTERVAL"
done
