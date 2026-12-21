#!/usr/bin/env bash
# Use only in an isolated, unprivileged Linux amd64 build environment without networking.
# Run at repo root after replace_libs.py --cache .local has prepared the wheel copies.
set -euo pipefail
umask 077
project=$PWD
d=$(realpath -e "${1:?pass the disposable working directory}")
test "$(id -u)" != 0
test -d "$d/wheels"
mkdir "$d/deps" "$d/extra" "$d/alternates"
python3 -B -m research.w08.abi_inputs "$d"
cd "$d"

cd extra/openssl-OpenSSL_1_1_1w
sh ./config shared no-tests --prefix="$d/ssl" >"$d/ssl.log" 2>&1
make -j3 build_libs >>"$d/ssl.log" 2>&1
cd ..
mkdir vpx
cp -R libvpx-1.15.0 vpx/
cd libvpx-1.15.0
./configure --enable-shared --disable-static --disable-examples --disable-tools --disable-docs --disable-unit-tests --disable-vp9-encoder --disable-vp8-encoder --as=nasm >"$d/vpx.log" 2>&1
make -j3 >>"$d/vpx.log" 2>&1
cd ../libwebp-1.6.0
cmake -B out -DBUILD_SHARED_LIBS=ON -DWEBP_BUILD_ANIM_UTILS=OFF -DWEBP_BUILD_CWEBP=OFF -DWEBP_BUILD_DWEBP=OFF -DWEBP_BUILD_GIF2WEBP=OFF -DWEBP_BUILD_IMG2WEBP=OFF -DWEBP_BUILD_VWEBP=OFF -DWEBP_BUILD_WEBPINFO=OFF -DWEBP_BUILD_WEBPMUX=OFF -DWEBP_BUILD_EXTRAS=OFF -DWEBP_BUILD_LIBWEBPMUX=ON >"$d/webp.log" 2>&1
cmake --build out -j3 >>"$d/webp.log" 2>&1

cd "$d/extra/libavif-1.4.2"
cmake -B out -DAVIF_LIBYUV=OFF -DAVIF_CODEC_AOM=SYSTEM -DAVIF_LIBSHARPYUV=OFF -DAOM_INCLUDE_DIR="$d/deps/libaom-dev/usr/include" -DAOM_LIBRARY=/lib/x86_64-linux-gnu/libaom.so.3 >"$d/avif.log" 2>&1 || { tail -14 "$d/avif.log";exit 1; }
cmake --build out -j3 >>"$d/avif.log" 2>&1 || { tail -10 "$d/avif.log";exit 1; }

cd "$d/extra"
mkdir -p "$d/alternates/pillow.libs" "$d/alternates/opencv_python_headless.libs"
cp /lib/x86_64-linux-gnu/libharfbuzz.so.0 "$d/alternates/pillow.libs/libharfbuzz"
cmake -S brotli-1.2.0 -B brotli -DBUILD_SHARED_LIBS=ON -DBROTLI_DISABLE_TESTS=ON >"$d/brotli.log" 2>&1
cmake --build brotli -j3 --target brotlicommon >>"$d/brotli.log" 2>&1
cp brotli/libbrotlicommon.so "$d/alternates/pillow.libs/libbrotlicommon"

cd "$d/extra/vpx/libvpx-1.15.0"
./configure --enable-shared --disable-static --disable-examples --disable-tools --disable-docs --disable-unit-tests --as=nasm >"$d/vpx2.log" 2>&1
make -j3 >>"$d/vpx2.log" 2>&1
cp libvpx.so "$d/alternates/opencv_python_headless.libs/libvpx"
cd "$d/extra"
cmake -S libjpeg-turbo-3.2.0 -B jpeg -DENABLE_STATIC=OFF -DWITH_TURBOJPEG=OFF -DCMAKE_BUILD_TYPE=Release >"$d/jpeg.log" 2>&1
cmake --build jpeg --target jpeg -j2 >>"$d/jpeg.log" 2>&1
cp jpeg/libjpeg.so "$d/alternates/pillow.libs/libjpeg"
cd "$d/extra"
inc=$d/extra/freetype-VER-2-14-3/include
cmake -S harfbuzz-14.5.0 -B hb -DBUILD_SHARED_LIBS=ON -DHB_HAVE_FREETYPE=ON -DFREETYPE_LIBRARY_RELEASE=/lib/x86_64-linux-gnu/libfreetype.so.6 -DFREETYPE_INCLUDE_DIR_ft2build="$inc" -DFREETYPE_INCLUDE_DIR_freetype2="$inc" -DHB_BUILD_UTILS=OFF -DHB_BUILD_SUBSET=OFF -DCMAKE_CXX_FLAGS="-O0 -g0" >"$d/hb.log" 2>&1 || { tail -15 "$d/hb.log"; exit 1; }
cmake --build hb --target harfbuzz -j2 >>"$d/hb.log" 2>&1 || { tail -10 "$d/hb.log";exit 1; }
nm -D hb/libharfbuzz.so | grep hb_ft_font_get_ft_face >&2
cp hb/libharfbuzz.so "$d/alternates/pillow.libs/libharfbuzz-rebuilt"
cd "$project"
python3 -B research/w08/abi_trials.py "$d"
