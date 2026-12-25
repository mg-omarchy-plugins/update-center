# Python programs installed with uv tool install.
case $1 in
available) command -v uv >/dev/null && [[ $(uv tool list 2>/dev/null) == *" v"* ]] ;;
list)
  set -o pipefail
  # name v1.0 [latest: 2.0]
  folder=$(uv tool dir 2>/dev/null)
  uv tool list --outdated --color never 2>/dev/null |
    sed -nE 's/^([^ ]+) v([^ ]+) \[latest: ([^]]+)\].*/\1\t\2\t\3/p' |
    while IFS=$'\t' read -r name old new; do
      # One installed as name==1.0 stays there, whatever comes out.
      grep -qs "name = \"$name\".*specifier = \"==" "$folder/$name/uv-receipt.toml" ||
        printf '%s\t%s\t%s\n' "$name" "$old" "$new"
    done
  ;;
update) uv tool upgrade --all ;;
esac
