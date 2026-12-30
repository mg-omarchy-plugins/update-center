# Firmware that fwupd knows a newer version of. Only a notice: interrupting an
# install can break a machine, so that is left to Omarchy's own menu.
# With --json, fwupdmgr asks nothing and does not send reports of past installs.
ask() { fwupdmgr "$@" --json --no-authenticate --no-metadata-check --no-remote-check </dev/null 2>/dev/null; }

# 2 is fwupdmgr's way to say that its catalogue is recent.
refresh() {
  ask refresh >/dev/null
  (($? == 0 || $? == 2))
}

case $1 in
available)
  command -v fwupdmgr >/dev/null && command -v jq >/dev/null || exit 1
  # Without a device in the catalogue there is nothing to say. When that cannot
  # be told, list is left to say so.
  refresh && found=$(ask get-devices) || exit 0
  jq -e 'any(.Devices[]?; .Flags // [] | index("supported"))' <<<"$found" >/dev/null
  ;;
list)
  set -o pipefail
  refresh || exit 1
  # The newest release comes first.
  ask get-updates | jq -r '
    if .Devices then .Devices[] else error("no devices") end
    | select(.Releases[0]?)
    | [.Name // "", .Version // "", .Releases[0].Version // ""] | map(gsub("\\s+"; " ")) | @tsv'
  ;;
*) exit 1 ;;
esac
