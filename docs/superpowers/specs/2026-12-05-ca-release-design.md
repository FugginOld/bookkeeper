# Release in Unraid Community Applications

## Intent

Let any Unraid user install Book Keeper from Community Applications and start
using it without a command line.

## Approaches

**First account**

- Console command only: no new code, but every new user has to find the console.
- First-run setup screen: **chosen.** Whoever reaches a brand-new install first
  can claim it, so the docs say to create your account before exposing it.
- Setup screen plus a one-time code from the container log: closes that window,
  but sends the user to the log. Not chosen.

**Image**

- GitHub Actions publishing to `ghcr.io/fugginold/bookkeeper`: **chosen**, the
  same route as Topographer.
- Docker Hub: another account and secret for the same result.

## Setup screen

- While there are no accounts, opening the app shows "Create your account":
  name, password, password again. Same rules as the command (name 1 to 64
  characters, password at least 8). Success signs you in.
- Once any account exists the screen is gone and the setup route refuses.
  Two people submitting at once produce one account.
- The setup route accepts only JSON requests, so another website cannot submit
  it through a visitor's browser.
- Further accounts and password resets stay on the console command.
- As today, the first account takes over a library that predates accounts. If
  there are no accounts but that library already has books (an old install, or a
  lost `users.db`), the web page refuses and says to use the console command.

## Image

- A workflow runs the tests, then builds an amd64 image.
- Push to `dev` publishes `:dev`, so it can be tried on Unraid before release.
  Push to `main` publishes `:latest`; a `v*` tag publishes that version.
- First release is `v1.0.0`.

## Template (`unraid-templates` repo, `templates/bookkeeper.xml`)

- Name `bookkeeper`, so `docker exec -it bookkeeper ...` works as written.
- Port 8090 on the host, 8080 in the container.
- `/mnt/user/appdata/bookkeeper` to `/data`. Unraid creates it owned by
  `99:100`, and `--user 99:100` runs the app as that user.
- Optional `OL_CONTACT`. No time zone setting: Unraid passes its own.
- Not privileged. Icon pinned to a commit. Support is the GitHub issues page.
- Overview says the first visitor creates the account, camera scanning needs
  HTTPS, and the app is not affiliated with or endorsed by Lime Technology or
  Unraid.
- Added to the templates README's contents list.

## Documentation

- MIT `LICENSE`, copyright FugginOld.
- README rewritten for a new user: install from Community Applications, first
  account, more accounts, reverse proxy and HTTPS, backup, updating, known
  limits, development.
- `docker-compose.yml` uses the published image and port 8090.
- Remove personal details (names, network addresses, local paths) from the
  design notes and plans. Earlier commits still contain them.

## Order of release

1. Build and test on `dev`; the `:dev` image is published.
2. Make the package public on GitHub.
3. On Unraid: install from the template with an empty data folder and create an
   account; then point the existing install at the image and check its library.
4. Merge `dev` to `main` in both repos, tag `v1.0.0`.
5. Submit at ca.unraid.net/submit (Validate, then Scan).

Nothing reaches `main` or is submitted without explicit approval.

## Non-goals

Other architectures, a support forum thread, fixing the known minor issues, and
managing accounts from the web page.

## Not yet checked

Whether another Community Applications entry already uses the name.
