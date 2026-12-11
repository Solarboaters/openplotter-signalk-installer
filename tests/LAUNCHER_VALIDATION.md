# Launcher validation for PR #7

This adds tests to Mark Brannan's existing fix; it is not a competing implementation.
The tests import `signalkPostInstall` and call its real `main()`, then execute the
generated launcher with `/bin/sh` against a tiny executable fixture.

| Source | Result |
| --- | --- |
| Current master `defc8887c20a4f5b76c84f18dc0de5b74cb33882` | 3 pass, 4 fail |
| PR #7 `d0b1de8433e9467d20b177eb13b66cfc4138f382` | 7 pass |

The failing cases are: an existing configuration with no launcher; a prefix
change leaving the old server running; a removed old installation producing
`signalk-server: not found`; and the same removal with a configured data directory.
Fresh installations under both prefixes and updates without a prefix change are
passing controls. Existing settings, package and security configuration are
checked byte-for-byte after updates.

The removed `/usr/local` installation followed by an install under `/usr`
reproduces the error pattern reported in #10. That is a possible reproducing
scenario, **not confirmation of the cause on the reporter's machine**. The report
does not supply its npm prefix, previous configuration or installation history.

## Run

From this checkout, using an already available Python 3.12 container image:

```sh
docker run --rm --pull=never --network=none --read-only \
  --cap-drop=ALL --security-opt=no-new-privileges \
  --pids-limit=64 --memory=256m --cpus=1 \
  --user "$(id -u):$(id -g)" \
  --mount "type=bind,source=$PWD,target=/src,readonly" \
  --tmpfs /tmp:rw,exec,nosuid,nodev,size=32m --workdir=/src \
  --entrypoint=python3 python:3.12-slim-bookworm -I -B -c \
  'import sys,unittest; sys.path.insert(0,"/src"); suite=unittest.defaultTestLoader.discover("tests"); result=unittest.TextTestRunner(verbosity=2).run(suite); sys.exit(not result.wasSuccessful())'
```

Validated with image `sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64`.
To compare with master, keep the tests and replace only the production module:

```sh
git fetch https://github.com/openplotter/openplotter-signalk-installer.git master
git restore --source=defc8887c20a4f5b76c84f18dc0de5b74cb33882 -- openplotterSignalkInstaller/signalkPostInstall.py
```

Run the same test command, then restore the PR module with `git restore --source=HEAD -- openplotterSignalkInstaller/signalkPostInstall.py`.

## Limits

Python 3.12 on Debian bookworm, amd64. npm, apt, systemctl and ownership operations
are test doubles; system-file writes are redirected to a temporary directory.
The wrapper, argument forwarding, filesystem and shell execution are real, but
the executable fixture is not a Signal K server. No live service, Debian package
installation, GUI, Trixie or Raspberry Pi hardware was tested. This is focused
launcher regression evidence, not full platform validation.
