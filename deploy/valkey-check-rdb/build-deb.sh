#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C TZ=UTC
umask 022

if (( $# != 3 )); then
    printf 'Usage: %s UPSTREAM_ARCHIVE UPSTREAM_SHA256 OUTPUT_DIRECTORY\n' "$0" >&2
    exit 64
fi

archive=$1
checksum=$2
output=$3
version=9.1.5
asset=valkey-$version-noble-x86_64
archive_digest=3e1f0940a4f57172a325f095813dadd26a090f0a03168d44764a600c75396f1b
binary_digest=11f76c2541c3a31c58babc062469da693e0dec7765c4138973bba3a71d469c44
package=homelab-valkey-rdb-checker
filename="$package"_${version}-1_amd64.deb

# shellcheck source=/dev/null
source /etc/os-release
[[ $ID == ubuntu && $VERSION_CODENAME == noble && $(dpkg --print-architecture) == amd64 ]] ||
    { printf 'Build on Ubuntu Noble amd64.\n' >&2; exit 64; }
[[ -d $output && $(<"$checksum") == "$archive_digest  $asset.tar.gz" &&
    $(sha256sum < "$archive") == "$archive_digest  -" ]] ||
    { printf 'The asset or upstream checksum does not match the pinned release.\n' >&2; exit 65; }

work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
root=$work/root
binary=$root/usr/bin/valkey-check-rdb
install -d -m 0755 "$root/DEBIAN" "$root/usr/bin" "$root/usr/share/doc/$package"
tar -xOzf "$archive" -- "$asset/bin/valkey-check-rdb" > "$binary"
[[ $(sha256sum < "$binary") == "$binary_digest  -" ]] || exit 65
chmod 0755 -- "$binary"
tar -xOzf "$archive" -- "$asset/share/LICENSE" > "$root/usr/share/doc/$package/copyright"
test -s "$root/usr/share/doc/$package/copyright"

# The glibc loader enumerates direct ELF dependencies without starting Valkey.
# Keep the Noble SONAME mapping explicit and reject unexpected dependencies.
LD_TRACE_LOADED_OBJECTS=1 LD_DEBUG=files /lib64/ld-linux-x86-64.so.2 "$binary" > "$work/elf" 2>&1
if grep -Fq 'not found' "$work/elf"; then exit 69; fi
sonames=$(awk -v target="$binary" '$4 == "needed" && $5 == "by" && $6 == target {
    sub(/^file=/, "", $2); print $2
}' "$work/elf" | sort -u)
[[ -n $sonames ]] || exit 69
dependencies=$(
    while IFS= read -r soname; do
        case $soname in
            libc.so.6|libm.so.6) printf '%s\n' 'libc6 (>= 2.39)' ;;
            libsystemd.so.0) printf '%s\n' libsystemd0 ;;
            libssl.so.3|libcrypto.so.3) printf '%s\n' libssl3t64 ;;
            *) printf 'Unexpected direct dependency %s\n' "$soname" >&2; exit 69 ;;
        esac
    done <<< "$sonames" | sort -u | paste -sd '|' -
)
dependencies=${dependencies//|/, }

cat > "$root/DEBIAN/control" <<EOF
Package: $package
Version: $version-1
Architecture: amd64
Maintainer: Homelab Owner
Section: utils
Priority: optional
Depends: $dependencies
Homepage: https://valkey.io/download/releases/v9-1-5/
Description: Valkey 9 RDB checker for Homelab backups
 Offline persistence validation using the upstream Noble amd64 release.
EOF

# Pin all member timestamps and compressor settings.
export SOURCE_DATE_EPOCH=1796774400
find "$root" -exec touch --date="@$SOURCE_DATE_EPOCH" {} +
dpkg-deb --root-owner-group --threads-max=1 --uniform-compression -Zxz -z6 \
    --build "$root" "$work/$filename" >/dev/null
if [[ -e $output/$filename ]]; then
    cmp -- "$work/$filename" "$output/$filename"
else
    install -m 0644 -- "$work/$filename" "$output/$filename"
fi
printf 'upstream_archive_sha256=%s\nchecker_sha256=%s\n' "$archive_digest" "$binary_digest"
sha256sum -- "$output/$filename"
