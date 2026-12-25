# Languages and developer tools installed with mise.
cd "$HOME" || exit 1
case $1 in
available) command -v mise jq >/dev/null && [[ $(mise ls --installed --json 2>/dev/null) == *[a-z]* ]] ;;
list)
  # As Omarchy updates them, without waiting for a release to age.
  set -o pipefail
  MISE_MINIMUM_RELEASE_AGE=0 mise outdated --json 2>/dev/null |
    jq -r 'to_entries[] | [.key, (.value.current // ""), (.value.latest // "")] | @tsv'
  ;;
update) omarchy-update-mise ;;
esac
