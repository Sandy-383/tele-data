<img src="ams2tel/web/logo.svg" alt="" width="72">

# AMS2 Telemetry

Records your laps in **Automobilista 2** and compares them with your friends' laps: speed, time
gained or lost, throttle, brake, gear, steering and a track map, corner by corner. It also shows
race results, driver ratings and championships.

There are two programs, both for Windows:

| Program | Who runs it | What it does |
|---|---|---|
| `AMS2Telemetry.exe` | every driver, on the PC they play on | records laps and shows everything |
| `AMS2LapServer.exe` | one person per group, on a PC that stays on | stores everybody's laps and runs the group's website |

**Which parts of this guide do you need?**

| You want to | Follow |
|---|---|
| Look at your own laps only | [1. Get the programs](#1-get-the-programs) and [2. Telemetry setup](#2-telemetry-setup-every-driver) |
| Join a group that already has a server | the same two parts; the group's admin sends you an address and a key |
| Start a group for you and your friends | those two parts and [3. Server setup](#3-server-setup-one-person-per-group) |

This is an unofficial hobby project, not connected to the makers of the game.

## 1. Get the programs

**Download:** if the [Releases page](https://github.com/Sandy-383/tele-data/releases) lists the two
`.exe` files, download them there and go to part 2.

**Or build them yourself:**

1. Install [Python 3.12](https://www.python.org/downloads/) and tick **Add python.exe to PATH** in
   its installer.
2. On this GitHub page choose **Code > Download ZIP**, then unpack the ZIP.
3. Open the unpacked folder (the one containing `build.ps1`), right-click an empty area, choose
   **Open in Terminal** and run:

   ```powershell
   powershell -ExecutionPolicy Bypass -File build.ps1
   ```

After a minute or a few, both programs are in the new `dist` folder. They run on other Windows PCs
without Python, so only one person in a group has to build them.

The programs are not signed, so Windows may warn about an unknown publisher the first time:
**More info > Run anyway**.

## 2. Telemetry setup (every driver)

1. In the game, set **Options > System > Shared Memory** to **Project CARS 2**.
2. Open `AMS2Telemetry.exe` on the PC you play on.
3. Fill in **Settings**:
   - **Server address** and **Your driver key**: from your group's admin. Leave both empty to use the
     program on your own.
   - **Your name in the game**: leave it empty, it is found automatically.
4. Drive, and leave the program open. A lap is saved each time you cross the finish line, and is
   shared by itself if you entered a server.

**In multiplayer, every driver needs the program open on their own PC.** It records only its own
driver, so a friend without it does not appear in the race.

### What you can do with it

- **Races:** the first screen has a card for each race. Open one to see the results and everybody's lap
  times. Qualifying is in the same card as its race. The fastest lap is purple.
- **Telemetry:** click up to five lap times, from any drivers, to compare those laps.
- **Driver analytics:** a rating for each driver, their best laps, and the corners where one driver
  gains time on another. "How the rating works" on that page explains the points.
- **Championships:** anybody can start one, from the next race or from one already driven.
- **My picture:** the photo shown beside your name.

Championships and pictures need a server.

### Good to know

- Only whole laps are saved. Out-laps and laps cut short are not. Laps the game marks invalid are
  kept and labelled.
- Without internet, laps wait on your PC and upload later.
- Your own laps are also kept on your PC, in `%LOCALAPPDATA%\AMS2Telemetry\laps`.
- Corner numbers are worked out from the driven laps, because the game does not share them. On some
  tracks they can differ from the official numbers.

## 3. Server setup (one person per group)

The server stores everybody's laps on your own PC. A free Cloudflare Tunnel gives it an address on the
internet, so nothing has to be changed on your router.

**You need:**

- a Windows PC or laptop that stays on, with a few GB of free disk space (it accepts no new laps when less
  than 1 GB is left)
- a domain name of your own, such as `example.com`
- a free [Cloudflare](https://dash.cloudflare.com/sign-up) account

> **Only trying it out, or alone?** Do step 2 only, on the PC you play on, and enter
> `http://localhost:8788` as the server address in the telemetry program. Championships and pictures
> then work without a domain. Friends cannot connect to that address.

### Step 1. Prepare the PC

- In **Settings > System > Power**, set sleep to **Never** when plugged in. On a laptop, also set closing
  the lid to **Do nothing** (Control Panel > Power Options).
- Make a folder `C:\AMS2` and copy `AMS2LapServer.exe` and `setup_tunnel.ps1` into it. The second file
  is in this repository.

### Step 2. Start the lap server

1. Open `AMS2LapServer.exe`.
2. Type the drivers' names separated by commas, **yours first**. The first one is the admin.
3. It prints one key for each driver. Keep this window open: closing it stops the server.

A key works like a password. Send each driver only their own.

### Step 3. Put your domain on Cloudflare

Skip this if your domain is already in your Cloudflare account.

1. At [dash.cloudflare.com](https://dash.cloudflare.com) choose **Domains > Onboard a domain**, enter the
   domain and pick the Free plan.
2. **If the domain already has a website or email**, compare the DNS records Cloudflare found with those
   at your current provider and add any that are missing. Otherwise the website or email can stop working.
3. At the company where you bought the domain, replace the nameservers with the two that Cloudflare shows.
4. Wait until Cloudflare lists the domain as **Active**. This can take up to a day.

### Step 4. Connect the server to your domain

1. In the Cloudflare dashboard choose **Networking > Tunnels > Create a tunnel**. Name it `ams2` and
   choose Windows. **Copy the install command it shows, but do not run it.**
2. Open PowerShell **as administrator** and run:

   ```powershell
   powershell -ExecutionPolicy Bypass -File C:\AMS2\setup_tunnel.ps1
   ```

3. Paste the copied command when asked, and wait for **Connected**. That command contains a secret token,
   so do not share it.
4. Back in the dashboard, open the `ams2` tunnel, choose **Routes > Add route > Published application** and
   fill in:
   - **Subdomain:** `telemetry`, or any other name you do not use yet
   - **Domain:** yours
   - **Service URL:** `http://localhost:8788`

Your server address is now `https://telemetry.example.com`, with your own domain in it.

The script runs its own copy of Cloudflare's tunnel program, so another tunnel on the same PC (for Plex,
for example) keeps working.

### Step 5. Check it

Open the address on a phone that uses mobile data. A **Sign in** page means it works. If not, see
[Problems](#problems).

### Step 6. Invite your friends

Send each driver:

- `AMS2Telemetry.exe`
- the server address
- **their own** key
- a link to [2. Telemetry setup](#2-telemetry-setup-every-driver)

The address is also your group's website. Anybody with a key can sign in there, on a phone too, to see the
races. Recording laps needs the program.

### Step 7. Start by itself after a restart

- Press **Win+R**, type `shell:startup` and press Enter. Put a **shortcut** to `AMS2LapServer.exe` in that
  folder. It then starts when you sign in to Windows.
- The tunnel already starts by itself.
- Restart the PC once and repeat step 5.

## Looking after the server

Type these in the server window:

| Command | What it does |
|---|---|
| `keys` | shows every driver's key |
| `add NAME` | adds a driver and prints their key |
| `remove NAME` | stops that driver's key from working; their laps stay |
| `quit` | stops the server |

**Replace a leaked key:** `remove NAME`, then `add NAME`, and send the driver the new key. This does not
work for the admin's own key, because the admin cannot be removed.

**Back up:** copy the folder `C:\Users\<you>\AMS2LapServer` to another disk now and then. It holds all laps,
keys, championships and pictures. Keep it private, because of the keys.

**Update:** type `quit`, replace `AMS2LapServer.exe` and open it again. Everything stored is kept. Update the
server first, then send the drivers the new `AMS2Telemetry.exe`.

**Remove a race:** nobody can delete laps from the program or the website, not even the admin. It can only be
done on the server PC:

1. Make a backup, then type `quit` in the server window.
2. Open `C:\Users\<you>\AMS2LapServer\laps` and sort by name. Names start with the date and time the lap
   was finished: `20261229-220257-…` is 29 December 2026, 22:02:57. Each lap has two files.
3. Move all files of that race, and of its qualifying, to a folder outside `laps`. Move them back to restore
   the race.
4. Open `AMS2LapServer.exe` again.

**Remove the tunnel:** run the command from step 4 with `-Remove` at the end.

## Problems

| What you see | What to do |
|---|---|
| Waiting for Automobilista 2 | Start the game and set Shared Memory to **Project CARS 2**. |
| A friend is missing from a race | They need the telemetry program open on their own PC while driving. |
| Sharing is off | Enter the server address and your key in **Settings**. |
| Not synced: unknown driver key | Copy the key again without spaces, or ask the admin for a new one. |
| The server address must start with https:// | Use the full address, such as `https://telemetry.example.com`. |
| Error 502 | The lap server window is not open on the server PC. |
| Error 530 or 1033 | The server PC is off, has no internet, or its tunnel is not connected. |
| Blocked by Cloudflare's bot check (error 403) | In Cloudflare, add a **configuration rule** for your telemetry address that turns **Browser Integrity Check** off. If **Bot Fight Mode** is on, it can be the cause too; that setting applies to your whole domain. |
| Port 8788 is in use | The lap server is probably already running. |
| The server needs the newest AMS2LapServer.exe | The admin has to update the server program. |

## For developers

Recording and the server use only Python's standard library. The desktop window uses `pywebview`, and
`build.ps1` packs the programs with PyInstaller.

```powershell
python run.py                            # the telemetry program, in a browser
python lapserver.py                      # the lap server
python -m unittest discover -s tests     # tests; the ranking tests need Node.js
```

To try it without the game, run `python run.py --data demo` in one window and `python simulate.py` in
another. The laps are invented. Do not do this while the game is open.

| File | What is in it |
|---|---|
| `ams2tel/shared_memory.py`, `recorder.py` | reading the game and saving laps |
| `ams2tel/events.py` | grouping laps into races |
| `ams2tel/corners.py` | corner numbers; add a track to `OFFICIAL` to correct it |
| `ams2tel/web/` | the pages, used by both the program and the website |
| `ams2tel/web/ranking.js` | driver ratings and championship points |
| `lapserver.py`, `ams2tel/website.py` | the lap server and its website |

Never commit driver keys, tunnel tokens or lap data. The usual files are in `.gitignore`.

[`cloud/`](cloud/DEPLOY.md) is an alternative that stores laps on Cloudflare instead of your own PC. It has
no website, championships or pictures.

## Licence

[MIT](LICENSE): you may use, change and share this code, as long as you keep the licence text with it.
