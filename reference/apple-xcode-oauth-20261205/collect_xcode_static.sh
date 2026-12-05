#!/bin/bash
# Read installed application/framework metadata and selected static strings only.
# No network requests, sign-in, Keychain access, packet capture or system changes.
set -eu
umask 077

if [ "$(uname -s)" != Darwin ]; then
  printf '%s\n' 'This collector requires macOS.' >&2
  exit 2
fi

app=${1:-}
if [ -z "$app" ]; then
  developer_path=$(/usr/bin/xcode-select -p 2>/dev/null || true)
  case "$developer_path" in
    *.app/Contents/Developer) app=${developer_path%/Contents/Developer} ;;
    *) app=/Applications/Xcode.app ;;
  esac
fi
if [ ! -d "$app/Contents" ]; then
  printf 'Xcode application not found: %s\n' "$app" >&2
  exit 2
fi

out=$(/usr/bin/mktemp -d "${TMPDIR:-/tmp}/xcode-chatgpt-static.XXXXXX")
errors="$out/collection-errors.txt"
manifest="$out/manifest.tsv"
printf 'index\tbytes\tbinary\n' > "$manifest"
{
  /usr/bin/sw_vers
  /usr/bin/uname -m
  printf '\nXcode bundle: %s\n' "$app"
  for field in CFBundleIdentifier CFBundleShortVersionString CFBundleVersion; do
    printf '%s: ' "$field"
    /usr/libexec/PlistBuddy -c "Print :$field" "$app/Contents/Info.plist" 2>/dev/null || true
  done
} > "$out/environment.txt"

count=0
total_bytes=0
collect_binary() {
  binary=$1
  [ -f "$binary" ] || return 0
  if /usr/bin/grep -Fqx -- "$binary" "$out/seen.txt" 2>/dev/null; then return 0; fi
  description=$(/usr/bin/file -b "$binary" 2>/dev/null || true)
  case "$description" in *Mach-O*) ;; *) return 0 ;; esac
  bytes=$(/usr/bin/stat -f '%z' "$binary" 2>/dev/null || printf 0)
  if [ "$bytes" -gt 157286400 ] || [ "$count" -ge 40 ] || [ "$((total_bytes + bytes))" -gt 536870912 ]; then
    printf 'Skipped due to collection bound: %s\n' "$binary" >> "$errors"
    return 0
  fi
  count=$((count + 1))
  total_bytes=$((total_bytes + bytes))
  printf '%s\n' "$binary" >> "$out/seen.txt"
  printf '%s\t%s\t%s\n' "$count" "$bytes" "$binary" >> "$manifest"
  /usr/bin/strings -a "$binary" 2>> "$errors" \
    | LC_ALL=C /usr/bin/grep -Ei 'https?://|wss?://|openai|chatgpt|apple\.v1|/sessions|/responses|response\.choices|compaction|encrypted_content|reasoning|configuration|base.?url|endpoint|client.?tools|server.?tools|xcode\.intelligence|Anvil' \
    | /usr/bin/head -n 1500 > "$out/strings-$count.txt" || true
  /usr/bin/otool -L "$binary" > "$out/dependencies-$count.txt" 2>> "$errors" || true
}

collect_bundle() {
  bundle=$1
  executable=''
  for plist in "$bundle/Resources/Info.plist" "$bundle/Contents/Info.plist" "$bundle/Info.plist"; do
    if [ -f "$plist" ]; then
      executable=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleExecutable' "$plist" 2>/dev/null || true)
      [ -z "$executable" ] || break
    fi
  done
  if [ -z "$executable" ]; then
    executable=${bundle##*/}
    executable=${executable%.framework}
  fi
  if [ -f "$bundle/$executable" ]; then
    collect_binary "$bundle/$executable"
  elif [ -f "$bundle/Contents/MacOS/$executable" ]; then
    collect_binary "$bundle/Contents/MacOS/$executable"
  else
    printf 'No standalone executable (possibly shared cache): %s\n' "$bundle" >> "$errors"
  fi
}

for name in Anvil GenerativePartnerServiceUI GenerativeModelsFoundation; do
  collect_bundle "/System/Library/PrivateFrameworks/$name.framework"
done
for base in "$app/Contents/SharedFrameworks" "$app/Contents/Frameworks" "$app/Contents/PlugIns" "$app/Contents/XPCServices"; do
  [ -d "$base" ] || continue
  while IFS= read -r -d '' bundle; do
    name=${bundle##*/}
    case "$name" in
      *Intelligence*|*ChatGPT*|*OpenAI*|*Assistant*|*Anvil*|*LanguageModel*) collect_bundle "$bundle" ;;
    esac
  done < <(/usr/bin/find "$base" -type d \( -name '*.framework' -o -name '*.ideplugin' -o -name '*.xpc' \) -prune -print0 2>> "$errors")
done

printf 'Collected %s binaries (%s bytes scanned).\nOutput: %s\n' "$count" "$total_bytes" "$out"
printf '%s\n' 'Static evidence only: this does not confirm which endpoint a live request uses.'
