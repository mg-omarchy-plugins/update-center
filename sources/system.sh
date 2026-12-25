# Omarchy and every package from its repositories. The update is Omarchy's own,
# with its snapshot, migrations and checks. It does aur and mise as well.
case $1 in
available) command -v checkupdates omarchy-update >/dev/null ;;
list)
  # A database of its own, so that it never waits for another check.
  export CHECKUPDATES_DB="${XDG_RUNTIME_DIR:-/tmp}/mg-update-center/pacman"
  mkdir -p "$CHECKUPDATES_DB"
  status=0
  found=$(checkupdates --nocolor 2>/dev/null) || status=$?
  # 2 is checkupdates' way to say there are none.
  ((status == 0 || status == 2)) || exit 1
  awk 'NF == 4 { print $1 "\t" $2 "\t" $4 }' <<<"$found"
  ;;
update) omarchy-update -y ;;
esac
