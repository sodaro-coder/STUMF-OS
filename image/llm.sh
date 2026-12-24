#!/bin/bash
# Builds llama.cpp's server for processors without AVX (the Intel N5095 has SSE4.2 and nothing newer), from one pinned commit.
#     image/llm.sh OUT_DIR [vulkan]
# Fedora 44's own package (b6153, August 2025) is older than every model we test, so it can't open them; that's why it's built here.
# The plain one is built on Ubuntu 24.04: linked with Fedora 44's own static C library it used an AVX instruction before it had looked at
# the processor (2026-12-24, found by the test "It runs on a processor without AVX"), and would have died on the owner's PC.
# The result is one file that needs no library, so the same file runs on STUMF OS, on an older Fedora and on the test machine.
# "vulkan" builds the second file for the built-in graphics: a try, never the normal one, and it does need the system's libraries.
set -euo pipefail
out="${1:?where to put the result}"; kind="${2:-plain}"
commit=7b923e60af99239b876f33c192b736623ab573cf        # llama.cpp v1.2.0, 2026-12-16
name=llama-server; [ "$kind" = vulkan ] && name=llama-server-vulkan
if [ -x "$out/$name" ] && [ "$(cat "$out/$name.commit" 2>/dev/null)" = "$commit" ]; then echo "already built"; exit 0; fi
if ! command -v cmake >/dev/null && command -v dnf >/dev/null; then
  more="glibc-static libstdc++-static"; [ "$kind" = vulkan ] && more="vulkan-headers vulkan-loader-devel glslc spirv-headers-devel"
  # shellcheck disable=SC2086
  dnf -y -q install git-core cmake ninja-build gcc-c++ binutils findutils $more >/dev/null
elif ! command -v cmake >/dev/null; then
  apt-get update -qq; DEBIAN_FRONTEND=noninteractive apt-get install -y -qq git ca-certificates cmake ninja-build g++ binutils >/dev/null 2>&1
fi
src="$(mktemp -d)"; trap 'rm -rf "$src"' EXIT
git -C "$src" init -q && git -C "$src" fetch -q --depth 1 https://github.com/ggml-org/llama.cpp "$commit" && git -C "$src" checkout -q FETCH_HEAD
[ "$(git -C "$src" rev-parse HEAD)" = "$commit" ]
no=(); for x in NATIVE AVX AVX2 AVX_VNNI AVX512 BMI2 FMA F16C OPENMP LLAMAFILE; do no+=("-DGGML_$x=OFF"); done
extra=(-DGGML_STATIC=ON); [ "$kind" = vulkan ] && extra=(-DGGML_VULKAN=ON)
cmake -S "$src" -B "$src/b" -G Ninja -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF "${no[@]}" -DGGML_SSE42=ON "${extra[@]}" \
  -DLLAMA_BUILD_IS_DEV=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_APP=OFF -DLLAMA_BUILD_UI=OFF -DLLAMA_USE_PREBUILT_UI=OFF \
  -DLLAMA_OPENSSL=OFF -DCMAKE_C_FLAGS="-march=x86-64-v2 -mtune=tremont" -DCMAKE_CXX_FLAGS="-march=x86-64-v2 -mtune=tremont"
cmake --build "$src/b" --target llama-server
mkdir -p "$out"; install -m 0755 -s "$(find "$src/b/bin" -name llama-server -type f)" "$out/$name"
install -m 0644 "$src/LICENSE" "$out/LICENSE.llama.cpp"
echo "$commit" >"$out/$name.commit"
# our own code must not hold a single instruction of the newer kind; the C library picks its own by looking at the processor first
if [ "$kind" = plain ] && objdump -d --no-show-raw-insn "$(find "$src/b" -name 'ggml-cpu*.o' -o -name 'quants*.o' -o -name 'ops.cpp.o' | head -1)" | grep -qE '%[yz]mm'; then echo "built for a newer processor"; exit 1; fi
ls -l "$out"
