# Logo: design

## Intent

Give Book Keeper its own logo, in the app and on the Unraid container, replacing the plain bookmark icon and Unraid's "?" placeholder.

**Non-goals:** a wordmark, new colours, restyling any screen beyond adding the logo to sign-in.

**Failure:** the logo is missing or cropped on a phone home screen or the Docker tab, or recreating the container loses data.

## Approaches

Logo, chosen from four: open book with ribbon, shelf with a leaning book, **barcode made of books (chosen)**, "BK" with a bookmark. Chosen for tying to scanning.

Unraid icon address: **served by the app itself (chosen)**, so it does not depend on a branch being merged. The alternative was a raw GitHub link, which changes or breaks as branches move.

## Design

- **Mark:** six white and amber (`#F5B46B`) book spines of varying width on a shelf line, on a `#1F6F54` rounded square.
- **Files in `app/static/`:** `icon.svg` replaced; new `icon-180.png`, `icon-192.png`, `icon-512.png`, rendered once from the SVG and committed. No build step, no dependency.
- **iPhone home screen:** `apple-touch-icon` link to `icon-180.png`, which is a full square with no transparent corners (iOS rounds it).
- **Manifest:** lists the SVG and the 192 and 512 PNGs.
- **Sign-in screen:** the logo at 64px beside the "Book Keeper" title.
- **Unraid:** the container is recreated from a new image with the label `net.unraid.docker.icon=http://192.168.2.248:8090/icon-512.png`. The same port, user, restart rule and `/mnt/user/appdata/bookkeeper` volume are used. The address is not committed to the repo.

**Check:** a test that every manifest and page icon is served with an image content type; a look at the tab, sign-in screen, phone home screen and Docker tab.

**Added after install:** the logo also sits in the header of every page (Library, Scan, Import, book, bookmark card screen), not on the printed card. Non-API responses are sent `Cache-Control: no-cache`, because a browser kept an old `app.js` after the upgrade.

**Note:** a home screen shortcut that already exists keeps the old icon until removed and added again.
