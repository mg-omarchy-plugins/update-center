# Programs installed with npm install --global, where that needs no password.
case $1 in
available)
  command -v npm jq >/dev/null || exit 1
  root=$(npm root --global 2>/dev/null) && [[ -d $root && -w $root ]] || exit 1
  [[ $(npm ls --global --depth=0 --json 2>/dev/null | jq '.dependencies // {} | del(.npm, .corepack) | length') -gt 0 ]]
  ;;
list)
  # npm ends with 1 when there are updates.
  found=$(npm outdated --global --json 2>/dev/null)
  jq -er 'if .error then error else to_entries[] | [.key, (.value.current // ""), .value.latest] | @tsv end' <<<"${found:-{}}" 2>/dev/null ||
    [[ $(jq 'has("error") | not' <<<"${found:-{}}" 2>/dev/null) == true ]]
  ;;
update)
  mapfile -t names < <(npm outdated --global --json 2>/dev/null | jq -r 'keys[] + "@latest"')
  ((${#names[@]} == 0)) || npm install --global "${names[@]}"
  ;;
esac
