#!/bin/sh
set -eu

# Run inside the network-disabled official 24.09.09-preloaddemo container.
origin=https://localhost:8443
entrypoint=/ofbiz/docker-entrypoint.sh
product_url="$origin/catalog/control/EditProduct?productId=GZ-1000"
umask 077
scratch=$(mktemp -d)
trap 'rm -f "$scratch/cookies" "$scratch/form" "$scratch/login" "$scratch/product"; rmdir "$scratch"' EXIT

form_status=$(curl --http1.1 -skS --max-time 15 -c "$scratch/cookies" -o "$scratch/form" -w '%{http_code}' "$product_url")
printf 'unauthenticated_catalog_http_status=%s\n' "$form_status"
test "$form_status" = 401
action=$(sed -n 's/.*<form[^>]*action="\([^"]*\/login[^"]*\)"[^>]*name="loginform".*/\1/p' "$scratch/form" | head -n 1 | sed 's/&amp;/\&/g')
case "$action" in
  /catalog/control/login*) login_url="$origin$action" ;;
  "$origin"/catalog/control/login*) login_url=$action ;;
  *) printf 'catalog_login_form_found=false\n'; exit 11 ;;
esac

demo_user=$(sed -n 's/^[[:space:]]*OFBIZ_ADMIN_USER=${OFBIZ_ADMIN_USER:-\([^}]*\)}.*/\1/p' "$entrypoint" | head -n 1)
demo_password=$(sed -n 's/^[[:space:]]*OFBIZ_ADMIN_PASSWORD=${OFBIZ_ADMIN_PASSWORD:-\([^}]*\)}.*/\1/p' "$entrypoint" | head -n 1)
if [ -z "$demo_user" ] || [ -z "$demo_password" ]; then
  printf 'bundled_demo_fixture_found=false\n'
  exit 12
fi
login_status=$(curl --http1.1 -skS --max-time 20 -b "$scratch/cookies" -c "$scratch/cookies" -o "$scratch/login" -w '%{http_code}' -e "$product_url" --data-urlencode "USERNAME=$demo_user" --data-urlencode "PASSWORD=$demo_password" --data-urlencode 'JavaScriptEnabled=N' "$login_url")
unset demo_user demo_password
printf 'catalog_login_http_status=%s\n' "$login_status"

product_status=$(curl --http1.1 -skS --max-time 15 -b "$scratch/cookies" -o "$scratch/product" -w '%{http_code}' "$product_url")
printf 'authenticated_catalog_http_status=%s\n' "$product_status"
test "$product_status" = 200
grep -q 'GZ-1000' "$scratch/product"
grep -q 'Tiny Gizmo' "$scratch/product"
printf 'authenticated_catalog_read=true\nproduct_id=GZ-1000\nproduct_name=Tiny Gizmo\n'
