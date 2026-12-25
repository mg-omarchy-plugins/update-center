# Omarchy themes installed from git.
source "$(dirname "${BASH_SOURCE[0]}")/git.bash"
checkouts() { git_checkouts "$HOME"/.config/omarchy/themes/*/; }
case $1 in
available) [[ -n $(checkouts) ]] ;;
list) checkouts | git_behind ;;
update)
  status=0
  while IFS= read -r folder; do
    echo "${folder##*/}"
    git -C "$folder" pull --ff-only || status=1
  done < <(checkouts)
  exit $status
  ;;
esac
