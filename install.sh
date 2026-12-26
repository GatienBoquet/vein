#!/bin/sh
# Installs Vein into ~/.local/bin, or into the folder in VEIN_BIN.
set -eu
base=https://github.com/GatienBoquet/vein/releases/latest/download
name=vein-linux-x86_64.tar.gz
bin=${VEIN_BIN:-$HOME/.local/bin}

say() { printf '%s\n' "$*"; }
stop() { say "vein: $*" >&2; exit 1; }

[ "$(uname -s)" = Linux ] || stop "only Linux is supported so far. On Windows, run this inside WSL2."
[ "$(uname -m)" = x86_64 ] || stop "only x86-64 is supported so far, and this is $(uname -m)."
for tool in curl tar sha256sum; do
  command -v "$tool" >/dev/null 2>&1 || stop "$tool is needed and was not found."
done

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
say "Downloading Vein..."
curl -fsSL "$base/$name" -o "$tmp/$name" || stop "the download failed."
curl -fsSL "$base/$name.sha256" -o "$tmp/$name.sha256" || stop "the checksum could not be downloaded."
(cd "$tmp" && sha256sum -c "$name.sha256" >/dev/null 2>&1) || stop "the download does not match its checksum. Nothing was installed."
tar -xzf "$tmp/$name" -C "$tmp"
"$tmp/vein/vein" --version >/dev/null 2>&1 || stop "it does not run here. It needs glibc 2.34 or newer (Ubuntu 22.04, Debian 12)."
mkdir -p "$bin"
# A new file and a rename, so that a Vein that is running is not disturbed.
cp "$tmp/vein/vein" "$bin/.vein.new"
chmod 755 "$bin/.vein.new"
mv "$bin/.vein.new" "$bin/vein"
say "Installed $("$bin/vein" --version) in $bin."
case ":$PATH:" in
  *":$bin:"*) ;;
  *) say "Add it to your PATH: export PATH=\"$bin:\$PATH\"" ;;
esac
say "With a ChatGPT plan: vein --login, then vein --chatgpt"
say "With an API key:     export OPENAI_API_KEY=..., then vein"
