# Update center

[![Version](https://img.shields.io/github/v/release/mg-omarchy-plugins/update-center?label=version)](https://github.com/mg-omarchy-plugins/update-center/releases)

All of your updates in one place, for [Omarchy](https://omarchy.org). An icon in
the bar counts what is waiting. Its window lists it, installs it, shows how far
it is, and says when a restart is needed and why.

## What it updates

Only what is on your machine is shown.

| | |
|---|---|
| System | Omarchy and every package, with `omarchy update`: snapshot, migrations and all |
| AUR packages, developer tools (mise) | The same update does these too |
| Flatpak apps | |
| Omarchy plugins and themes | Those installed from git |
| Neovim | lazy.nvim's plugins and Mason's tools |
| npm and Python (uv) programs | Those installed globally |
| Firmware | Only a notice, see below |

Not container images, since projects may count on the ones they have.

### Firmware

Interrupting a firmware update can break a machine, so the update center says
that there is one and never installs it. Do that from the Omarchy menu, with
Update, Firmware.

This needs `fwupd` (`omarchy pkg add fwupd`), and shows only when its catalogue,
the [LVFS](https://fwupd.org), lists something in the machine. "No known updates"
is no promise: many makers publish firmware, the BIOS above all, only on their own
site. A check downloads the catalogue, at most once a day, and sends no reports.

## Install

```sh
omarchy plugin add https://github.com/mg-omarchy-plugins/update-center
omarchy plugin enable mg.update-center --section right
```

Omarchy's own update icon can go: remove `omarchy.system-update` from
`~/.config/omarchy/shell.json`.

## Use

Click a line to see what is in it, and **Update** on it for that one alone. In
the window, `c` checks, `u` updates everything and `l` opens the log.

It checks once after you log in, unless you turn that off, and when you ask. It
never installs or restarts by itself.

## Your password

Updating the system needs it. It is asked for once, by pinentry, the system's
password dialog, and goes straight to `sudo`. The plugin does not store it.

## Another source

Add `sources/<name>.sh`, which is run with one of:

- `available`: succeeds when this machine has it
- `list`: prints what can be updated, as name, old and new version with tabs between
- `update`: updates it, without asking anything (not for one in `NOTICE` in `updates.py`,
  which is only shown)

Then add the name to `ORDER` in `updates.py`, and `source.<name>` to
`i18n/en.json`.

## Files

`~/.config/omarchy/update-center.json` has the setting, and
`~/.local/state/mg-update-center` what is known and the last log.

## Tests

```sh
python3 tests/test_updates.py
```

## Versions

The [releases page](https://github.com/mg-omarchy-plugins/update-center/releases) says what changed in each version. The middle number goes up for new features, the last one for fixes. `omarchy plugin update mg.update-center` brings the newest.

## License

[MIT](LICENSE)
