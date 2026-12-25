# Shared check for the prompt critic's glibc floor and system libraries.
# Sourced by linux/setup.sh and wsl/setup.sh; plain bash, ASCII only, no sudo.
# Callers provide optional emit helpers: critic_libs_note and critic_libs_ok
# (defaulting to stderr notes and silent ok).

check_critic_libs() {
    local note_fn="${1:-critic_libs_note}"
    local ok_fn="${2:-critic_libs_ok}"
    local glibc libraries critic_packages need pkg

    glibc=$(getconf GNU_LIBC_VERSION 2>/dev/null || true)
    glibc=${glibc#glibc }
    if [ -n "$glibc" ] && ! printf '%s\n' 2.38 "$glibc" | sort -V -C; then
        "$note_fn" "glibc $glibc is older than the 2.38 the prompt critic's llama.cpp build needs (Ubuntu 24.04 or newer), so the page will not offer the critic."
        return 0
    fi
    libraries=$("$(command -v ldconfig || echo /sbin/ldconfig)" -p 2>/dev/null || true)
    if [ -z "$libraries" ]; then
        "$note_fn" "Could not check the prompt critic's system libraries (glibc ${glibc:-unknown}): ldconfig -p was unavailable or returned no entries."
        return 0
    fi
    critic_packages=""
    for need in libgomp.so.1:libgomp1 libssl.so.3:libssl3 libcrypto.so.3:libssl3; do
        if ! grep -q "[[:space:]]${need%%:*} (.*x86-64" <<<"$libraries"; then
            pkg="${need#*:}"
            case " $critic_packages " in
                *" $pkg "*) ;;
                *) critic_packages="$critic_packages $pkg" ;;
            esac
        fi
    done
    if [ -n "$critic_packages" ]; then
        "$note_fn" "The prompt critic's llama.cpp needs$critic_packages, not installed here; 'sudo apt install$critic_packages' before its first use."
    else
        "$ok_fn" "The prompt critic's system libraries are here (glibc ${glibc:-unknown}, libgomp1, libssl3)."
    fi
}

critic_libs_note() { echo "note: $1" >&2; }
critic_libs_ok() { :; }
