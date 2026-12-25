# Omarchy plugins installed from git.
source "$(dirname "${BASH_SOURCE[0]}")/git.bash"
checkouts() { git_checkouts "$HOME"/.config/omarchy/plugins/*/; }
case $1 in
available) [[ -n $(checkouts) ]] ;;
list) checkouts | git_behind ;;
update)
  status=0
  while IFS= read -r folder; do omarchy-plugin-update "${folder##*/}" --yes </dev/null || status=1; done < <(checkouts)
  exit $status
  ;;
esac
