#!/bin/sh
# Builds the full version as a .deb (all features). Usage: ./build-deb.sh
set -e
cd "$(dirname "$0")"
VER=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' app.py)
ID=io.github.ashenbgy.CleanFactory
D=$(mktemp -d)/clean-factory_${VER}_all
trap 'rm -rf "$(dirname "$D")"' EXIT

install -Dm644 app.py engine.py si.py -t "$D/usr/lib/clean-factory"
install -Dm644 data/$ID.desktop -t "$D/usr/share/applications"
install -Dm644 data/$ID.metainfo.xml -t "$D/usr/share/metainfo"
install -Dm644 data/icons/hicolor/scalable/apps/$ID.svg -t "$D/usr/share/icons/hicolor/scalable/apps"
install -Dm644 LICENSE "$D/usr/share/doc/clean-factory/copyright"
mkdir -p -m755 "$D/usr/bin" "$D/DEBIAN"
printf '#!/bin/sh\nexec python3 /usr/lib/clean-factory/app.py "$@"\n' > "$D/usr/bin/clean-factory"
chmod 755 "$D/usr/bin/clean-factory"

cat > "$D/DEBIAN/control" <<CTRL
Package: clean-factory
Version: $VER
Architecture: all
Maintainer: ashenbgy
Section: utils
Priority: optional
Homepage: https://github.com/ashenbgy/clean-factory
Depends: python3 (>= 3.10), python3-gi, gir1.2-gtk-4.0 (>= 4.14), gir1.2-adw-1 (>= 1.5), libglib2.0-bin
Recommends: pkexec
Description: Free up disk space safely
 Finds caches, temp files, old project dependencies, Docker leftovers, large
 files, duplicates and old downloads. Labels each one Safe, Caution or Review,
 and removes nothing until you confirm.
CTRL

dpkg-deb --root-owner-group --build "$D" .
