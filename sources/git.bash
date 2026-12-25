# For what is a git checkout that follows its origin. Given folders, prints
# those that are behind. A link is someone's own work in progress, so it is left.
export GIT_TERMINAL_PROMPT=0 GIT_SSH_COMMAND="${GIT_SSH_COMMAND:-ssh -oBatchMode=yes}"

git_checkouts() {
  local folder
  for folder in "$@"; do
    folder=${folder%/}
    [[ -d $folder/.git && ! -L $folder ]] && printf '%s\n' "$folder"
  done
  return 0
}

git_behind() {
  local folder from to failed=0
  while IFS= read -r folder; do
    if ! timeout 60 git -C "$folder" fetch --quiet origin HEAD 2>/dev/null; then
      failed=1
      continue
    fi
    from=$(git -C "$folder" rev-parse HEAD) to=$(git -C "$folder" rev-parse FETCH_HEAD)
    [[ $from == "$to" ]] || git -C "$folder" merge-base --is-ancestor "$to" "$from" ||
      printf '%s\t%s\t%s\n' "${folder##*/}" "${from:0:7}" "${to:0:7}"
  done
  return $failed
}
