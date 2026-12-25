# Flatpak apps and what they run on.
case $1 in
available) command -v flatpak >/dev/null && [[ -n $(flatpak list --columns=application 2>/dev/null) ]] ;;
list)
  set -o pipefail
  flatpak remote-ls --updates --columns=application,version 2>/dev/null | awk -F '\t' 'NF { print $1 "\t\t" $2 }'
  ;;
update) flatpak update --assumeyes ;;
esac
