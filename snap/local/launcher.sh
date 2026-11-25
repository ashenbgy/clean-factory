#!/bin/sh
# Starts Clean Factory with the Python, GTK 4 and libadwaita bundled in this (classic) snap.

# Drop GTK paths leaked by whatever launched us (e.g. the VS Code snap's terminal).
unset GTK_PATH GTK_EXE_PREFIX GIO_MODULE_DIR GTK_IM_MODULE_FILE GSETTINGS_SCHEMA_DIR LOCPATH \
      GDK_PIXBUF_MODULE_FILE GDK_PIXBUF_MODULEDIR PYTHONHOME

case "$SNAP_ARCH" in
  amd64) TRIPLET=x86_64-linux-gnu ;;
  arm64) TRIPLET=aarch64-linux-gnu ;;
  *)     TRIPLET="$SNAP_ARCH-linux-gnu" ;;
esac

export LD_LIBRARY_PATH="$SNAP/usr/lib/$TRIPLET:$SNAP/usr/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export GI_TYPELIB_PATH="$SNAP/usr/lib/$TRIPLET/girepository-1.0"
export PYTHONPATH="$SNAP/usr/lib/python3/dist-packages"
export XDG_DATA_DIRS="$SNAP/usr/share:${XDG_DATA_DIRS:-/usr/local/share:/usr/share}"
export CF_ENV_FIXED=1

# Snapcraft leaves out packages the core24 base already has (python3, glib, libffi). Bundled libraries
# find those through their rpath (/snap/core24/current/...); Python itself we take from the base too.
PYTHON="$SNAP/usr/bin/python3"
[ -x "$PYTHON" ] || PYTHON=/snap/core24/current/usr/bin/python3

exec "$PYTHON" "$SNAP/lib/clean-factory/app.py" "$@"
