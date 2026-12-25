# Neovim plugins kept by lazy.nvim, and the tools kept by Mason.
data="${XDG_DATA_HOME:-$HOME/.local/share}/nvim"
here=$(dirname "${BASH_SOURCE[0]}")
case $1 in
available) command -v nvim >/dev/null && [[ -d $data/lazy/lazy.nvim ]] ;;
list)
  found=$(mktemp)
  trap 'rm -f "$found"' EXIT
  MG_UPDATE_OUTPUT="$found" nvim --headless -c "luafile $here/neovim.lua" -c "qa!" >/dev/null 2>&1 </dev/null || exit 1
  # The last line says that it got to the end.
  [[ $(tail -n 1 "$found") == done ]] || exit 1
  sed '$d' "$found"
  ;;
update) MG_UPDATE_INSTALL=1 nvim --headless -c "luafile $here/neovim.lua" -c "qa!" </dev/null ;;
esac
