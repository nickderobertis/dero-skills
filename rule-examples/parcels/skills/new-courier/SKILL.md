---
name: new-courier
description: Use when the shop starts sending parcels with another courier.
compatibility: Needs bash, curl and the courier's postcode list.
---

# Add a courier

Every machine that packs parcels runs this at start-up, so a new courier's
postcodes are there before the first parcel of the day. Save it as
`~/bin/fetch-postcodes`:

```bash
#!/usr/bin/env bash
set -euo pipefail
courier="${1:?usage: fetch-postcodes COURIER}"
target="$HOME/.parcels/$courier.csv"
mkdir -p "$(dirname "$target")"
if ! curl -fsS "https://postcodes.example/$courier.csv" -o "$target.new"; then
  echo "kept yesterday's postcodes for $courier" >&2
  exit 0
fi
mv "$target.new" "$target"
```

## Check your finished change

Pack one parcel to a postcode the courier serves and one to a postcode it does not.
The first prints a label. The second is refused, and the refusal names the courier.
