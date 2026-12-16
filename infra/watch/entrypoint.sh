#!/bin/sh
# First start: build a watch-only wallet from the fund's public UFVK and its birthday height.
# The wallet can see every donation and spend with memos; it holds no seed and cannot spend.
set -e
CONF=/etc/zecd/zecd.toml
MARK=/var/lib/zecd/.watch-initialized
SERVER="${ZECD_SERVER:-zecrocks}"
if [ ! -f "$MARK" ]; then
  UFVK="$(tr -d ' \r\n' < /fund/fund.ufvk.txt)"
  BDAY="$(tr -d ' \r\n' < /fund/fund.birthday.txt)"
  echo "creating watch-only wallet from the published UFVK, birthday $BDAY"
  zecd init --conf="$CONF" --server="$SERVER" --ufvk="$UFVK" --birthday="$BDAY"
  touch "$MARK"
fi
exec zecd run --conf="$CONF" --server="$SERVER"
