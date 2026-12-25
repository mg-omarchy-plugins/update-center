# Packages built from the Arch User Repository.
case $1 in
available) command -v yay >/dev/null && omarchy-update-aur-pkgs --pending >/dev/null 2>&1 ;;
list)
  errors=$(mktemp)
  trap 'rm -f "$errors"' EXIT
  # yay ends with 1 both for no updates and for trouble, but only explains the second.
  found=$(yay -Qua --color never 2>"$errors") || { [[ ! -s $errors ]] || exit 1; }
  awk '$3 == "->" { print $1 "\t" $2 "\t" $4 }' <<<"$found"
  ;;
update) omarchy-update-aur-pkgs ;;
esac
