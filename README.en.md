# Application Manager

[النسخة العربية](README.md)

A small program for Ubuntu: it lists the programs installed on the machine, split into **user-installed applications** and **system programs**, opens them, adds their icon to the desktop, and removes them completely, all without typing a single command.

The interface is Arabic, and the program asks for one clear confirmation before any removal, and never removes a package that is essential to the system.

**By Khaled Alsharqaawy** — the idea, the design, the code and the Arabic interface are all his work.

Version: **2.4.2**

---

## Installation (one command)

```sh
mkdir -p ~/khaled-apps && cd ~/khaled-apps && curl -sLO https://github.com/khaledalsharqaawy/khaled-apps/releases/latest/download/khaled-apps.zip && unzip -q -o khaled-apps.zip && bash khaled-apps/install.sh
```

Or if the zip is already in `~/Downloads`:

```sh
cd ~/Downloads && unzip -o khaled-apps.zip && bash khaled-apps/install.sh
```

The installer works inside your own account without `sudo`, and first checks that Python, the GTK3 interface and the package tools are present. After installation you find the program in the application menu as **Application Manager**, or run it from the terminal with `khaled-apps`.

To uninstall: `khaled-apps-uninstall` (it removes only the program itself and touches no other program on the machine).

---

## Requirements

| Requirement | Why |
|---|---|
| Ubuntu or Debian | The program works with `apt` and `dpkg` |
| Python 3.8 or newer | `python3` |
| GTK3 for Python | `python3-gi` and `gir1.2-gtk-3.0` |
| Package tools | `apt-mark` and `dpkg-query`, already present in any Ubuntu |
| `snap` and `flatpak` (optional) | If missing, only apt programs appear |
| `pkexec` (optional) | To confirm privileges at removal time |
| `gsettings` (optional) | For the global shortcut `Ctrl+Alt+A` |

The installer checks all of this first, and if something is missing it tells you the exact install command.

---

## Ubuntu version

The program is built and tested on **Ubuntu 26.04**.

The global shortcut `Ctrl+Alt+A` is registered when the GNOME session provides `gsettings`; if it is not available, the installer tells you to add it yourself from the GNOME settings.

---

## Sections

The program splits the list into two clear sections, with an "All programs" choice above them:

| Section | What is in it |
|---|---|
| **User-installed applications** | Programs that have a `.desktop` launcher file, meaning graphical programs you installed yourself |
| **System programs** | The rest of what can be removed: automatically pulled dependencies, terminal tools, and system components |
| **All programs** | Both sections together, each shown under its own heading |

The program reads from `dpkg` and `apt-mark` every time you open it, and there is a "Refresh list" button (F5). Any program you install appears in the user section by itself; and if you come back to the window after more than 45 seconds it re-reads the list on its own.

Search works **inside the current section only**, and the counter shows "X of Y".

---

## Using the interface

| Step | How |
|---|---|
| Start | From the application menu, or `khaled-apps` |
| Move between sections | **Up / Down arrow** while you are on the section selector; focus then moves into the section itself |
| Search | Type in the search box (or `Ctrl+F`); it searches inside the current section |
| Filter by type | From the drop-down: all / apt / snap / flatpak |
| Move between programs | **Up / Down arrow** inside the list |
| Jump to a section | `Ctrl+1` all, `Ctrl+2` user, `Ctrl+3` system |
| Program details | `Enter` or the **Details** button (or `Ctrl+I`) |
| Open a program | The **Open** button (or `Ctrl+O`) |
| Add a desktop icon | The **Add to desktop** button (or `Ctrl+D`) |
| Remove the desktop icon | The **Remove from desktop** button (or `Ctrl+Shift+D`) |
| Remove a program | The **Remove** button (or `Delete`) |
| Refresh the list | The **Refresh list** button (or `F5`) |
| Quick menu | Right-click the program, or `Shift+F10` |
| Clear the search / exit | `Esc` (once clears the search, once closes the program) |

**Tab order:** search box, then type, then sections, then the section's buttons (Open / Add to desktop / Remove), then the list.

Every item in the list has a clear description for the screen reader (name, type, version, size, section and description), every button is announced by its name, and every section's name is announced together with the number of programs in it.

---

## The "Open" button

It launches the program itself in two ways, in order:

1. `gio launch` on its `.desktop` file, the official way that does the same as clicking the icon.
2. If `gio` fails, it runs the `Exec` line inside the file directly.

If the program has no `.desktop` file (a library package or a terminal tool), the button is disabled with a readable reason, not an error message.

---

## The "Add to desktop" button

It does exactly what you would do by hand:

1. It copies the program's `.desktop` file to the Desktop folder (respecting the localised folder name if your system is in Arabic).
2. It runs `chmod +x` on it.
3. It runs `gio set metadata::trusted true`, the equivalent of **Allow Launching**; without it the icon appears but does not open.

Then it tells you in Arabic that the icon is now on the desktop.

- If a file with the same name is already on the desktop, it replaces it without asking, **but keeps a copy** of your old file (`.khaled-bak`), and gives your file back when you remove the icon.
- If the program has more than one `.desktop` file, it picks the one with `Type=Application` and an `Exec` line, preferring one that is not `NoDisplay=true`.
- If the machine does not allow registering "Allow launching" (for example `gio` is not working), the program says so plainly and tells you what to do: right-click, then Allow Launching.

**Remove from desktop** removes only the file the program added itself (recorded in `~/.local/share/khaled-apps/desktop-added.json`), not any other file on the desktop.

---

## How removal works (the most important part)

When you press **Remove** on a program, it does not remove it at once. It takes these steps:

1. **Checks the program is not protected** (see the block list below).
2. **Runs a full simulation**: `apt-get -s remove --purge <program>`. The simulation changes nothing; it says exactly what would happen.
3. **Shows you, in Arabic**: the program's name, type, version and size; **every package that would be removed with it**, not just the program; **the space that would be freed**; a warning if the operation would remove many dependency packages; an extra warning if the program is from **system programs**, because it is not one of yours; and a note about packages that would become no longer required (the program does not remove them).
4. **Asks for one explicit confirmation.** The cancel button is the default: pressing `Enter` by accident cancels the removal rather than performing it.
5. **Re-checks once more before executing.** If the list changed from what you agreed to, it cancels and tells you.
6. **Executes** with `pkexec` (your password is requested in the system window). If `pkexec` is unavailable, it opens a terminal and runs with `sudo`.

**The program's rule: any doubt means it refuses the removal.** If the simulation fails, or its output cannot be understood, or it shows any conflict, the program says "refused" and removes nothing.

---

## Protection: programs that will not be removed

The program refuses to remove any of these packages, and explains why:

- **Operating system**: `systemd`, `dbus`, `udev`, `sudo`, `pkexec`, `libc6`, `bash`, `coreutils`, `tar`, `grep`, `sed` and others.
- **Package management**: `apt`, `dpkg`, `gpgv`, `ca-certificates`, `openssl`.
- **Desktop**: `gnome-shell`, `gdm3`, `gnome-session`, `mutter`, `ubuntu-desktop`, `xdg-desktop-portal*`, `xwayland`.
- **Accessibility**: `orca`, `speech-dispatcher*`, `espeak*`.
- **Network**: `network-manager*`, `netplan.io`, `wpasupplicant`.
- **Sound**: `pipewire*`, `wireplumber`, `pulseaudio*`.
- **Python and the interface**: `python3`, `python3-gi`, `libgtk-3*`, `libglib2.0*`.
- **Boot**: `linux-image*`, `linux-modules*`, `grub*`, `shim*`, `initramfs-tools`.
- **Graphics**: `xorg`, `xserver-xorg*`, `xinit`, `x11-utils`, `xauth`.
- **Application stores**: `snapd`, `flatpak`.
- **Every package with `Priority: required` or `important`**, and every package with `Essential: yes`.
- **Every package in the distribution base** (the dependencies of `ubuntu-minimal` and `ubuntu-desktop`).

More important: the program checks **every package that would be removed**, not only the one you chose. If removing a simple program would drag `gnome-shell` or `xorg` with it, the program refuses the whole operation and tells you why.

Protected packages do not appear in the list at all: everything you see is removable.

---

## What appears in the list

- **apt**: the output of `apt-mark showmanual`, after excluding system packages (`required`/`important` priority, `Essential` packages and distribution base packages) and excluding `lib*`, `python3-*` and `fonts*` libraries pulled in automatically as dependencies.
- **snap**: the output of `snap list` (if snap is installed); all in the user section.
- **flatpak**: the output of `flatpak list --app` (if flatpak is installed); all in the user section.

For each program: name, version, size, type and description, **in Arabic when available, otherwise in English**. The Arabic description comes from the system translation (if your machine has apt's `Translation-ar`), otherwise from a built-in Arabic dictionary of the best-known programs, otherwise the original English description appears.

---

## Command line

```sh
khaled-apps list                 # every manually installed program
khaled-apps list --type snap     # one type only (apt / snap / flatpak)
khaled-apps list --search vlc    # search by name or description
khaled-apps list --json          # JSON output for scripts

khaled-apps info vlc             # program details

khaled-apps remove vlc           # shows the check, asks "yes", then executes
khaled-apps remove vlc --yes     # prior confirmation, no question

khaled-apps doctor               # checks the machine, the sources and the privileges
khaled-apps gui                  # opens the interface
```

`remove` prints, before anything runs: the program, every package that would be removed, the space, and the final command, then asks. If the package is protected it prints the reason and exits with code `2` without removing anything.

---

## Files

```
khaled-apps/
├── install.sh              one-command installer
├── README.md               Arabic documentation (the default)
├── README-AR.md            the same Arabic documentation
├── README.en.md            this file
├── bin/khaled-apps         launcher for running from the project folder
├── khaled-apps.desktop.in  desktop file template
├── khaled_apps/
│   ├── safety.py           block list, simulation parsing, removal decision
│   ├── data.py             reading programs from apt/snap/flatpak, and the sections
│   ├── desktop.py          .desktop files: open, add to desktop, remove
│   ├── arabic.py           Arabic description and size formatting
│   ├── exec_util.py        execution with pkexec or sudo in a terminal
│   ├── gui.py              GTK3 interface
│   └── cli.py              command line
└── tests/                  logic, interface, sections and desktop tests
```

Install location: `~/.local/share/khaled-apps/`, and the program itself at `~/.local/bin/khaled-apps`.

---

## If something goes wrong

- **"pkexec is not available"**: the program opens a terminal and runs `sudo` itself. If there is no terminal, it prints the command for you to type.
- **"Could not read the programs"**: run `khaled-apps doctor`; it tells you which source is not working.
- **A program is not in the list**: it is either not manually installed (it came in as a dependency), or it is one of the protected system packages. Check with `apt-mark showmanual | grep name`.
- **The icon appeared but does not open**: right-click it, then **Allow Launching** (or remove it from the program and add it again after making sure `gio` works).
- **The interface does not open**: make sure `python3-gi` and `gir1.2-gtk-3.0` are installed: `sudo apt install python3-gi gir1.2-gtk-3.0`.

---

## Keyboard navigation

The list has two levels: the **sections**, then the **programs inside a section**.

| Key | What it does |
|---|---|
| Down / Up arrow | Moves between sections, or between programs inside the open section |
| Enter on a section | Opens the section and moves focus to its first program |
| Right arrow on a section | Opens the section without moving to its first program |
| Left arrow or Esc | Closes the section and returns to the section level |
| Tab | From the section to the section's buttons, and from a program to its buttons |
| Shift+Tab | The same in reverse |
| Ctrl+C on a program | Copies its full removal command to the clipboard |
| Ctrl+Alt+A (from anywhere) | Opens Application Manager |

**Focus order:** the sections, then the program list of the current section, then the buttons in order: Open, Add to desktop, Remove, Copy removal command.

Every section announces its name and the number of programs in it to Orca. The last sub-section of system programs is "Uncategorised", and packages without a `.desktop` file are grouped under "System packages".

## The removal dialog

You press "Remove", and a question appears: "Remove the program X?" with two buttons: "Yes, remove" and "No, cancel". The default focus is on "No, cancel" and Esc means no. If essential packages or dependencies would be affected, "No" is the default and is mandatory. Then a simple message follows: "Removed" or "Not removed", with the reason.

Before any removal a simulation runs (`apt-get -s remove --purge`), and you see in Arabic the packages that would be removed and the space that would be freed, followed by one explicit confirmation.

## The global shortcut

`install.sh` adds the shortcut Ctrl+Alt+A named "Application Manager" without touching your other shortcuts. If the shortcut is already in use on your machine, the program **does not take it** and tells you, and suggests an alternative. And `khaled-apps-uninstall` restores your shortcut list exactly as it was.

You can manage it on its own:

    khaled-apps shortcut status
    khaled-apps shortcut install
    khaled-apps shortcut uninstall

---

## Version history

The Arabic documentation carries the full history of every version from 1.4.0 to 2.4.2. The most recent changes:

- **2.4.2**: sizes are deferred, so opening the list runs no `du` at all. A real size is measured when you open "Details" and cached in `~/.local/share/khaled-apps/sizes.json`; every size now reads as "850 KB", "123.4 MB" or "2 GB" instead of a byte count. A timing file records each startup stage and how many programs are still waiting for a size.
- **2.4.1**: an automatic startup timing file, and snap/flatpak versions read from their own metadata files.
- **2.4.0**: the list opens instantly. 102 external calls became 3-5, and the scan dropped from 0.79 s to 0.14 s on a machine with 50 programs.
- **2.3.0**: "Remove program" works for every program, and the program opens on the list.
- **2.2.1**: "Remove" is the only button that disables when removal is not allowed (an application that belongs to no package, or a protected package), with the reason in the tooltip. "Copy" keeps working as long as there is a command worth copying: for a packaged application the same full removal command, and for an unpackaged one a text with a clear note, the `.desktop` path, the command that launches it, and an `rm -f` command to remove the file itself. Ctrl+C on a program in the list copies the same text.
- **2.2.0**: two button rows, and size and version sources.
- **2.1.0** to **2.1.2**: navigation by letters, showing hidden items, a "what you installed" filter, and Enter opening the program.
- **2.0.0**: the basis became `.desktop` files.

---

## Uninstalling

```sh
khaled-apps-uninstall
```

It removes the program itself and restores your shortcut list; it touches no other program on the machine.

---

**Code by Khaled Alsharqaawy — all rights reserved to its author.**
