# Rotation Tracker

A small Windows and Mac app for following long guild boss rotations turn by turn. Load a rotation, see exactly what each character does this turn, then press **Next turn**.

## Download

Get it from the [latest release](https://github.com/Xion0014/RotationTracker/releases/latest). No install or Python needed.

### Windows

1. Download **`RotationTracker-windows.zip`**.
2. Right-click it → **Extract All…**, and put the **RotationTracker** folder somewhere you'll keep it (for example Documents).
3. Run **RotationTracker.exe** inside the folder. Right-click it → **Pin to taskbar** (or **Show more options → Pin to Start**) to open it quickly next time.

Keep the files in the folder together: the app needs them. Updates replace the folder's contents for you.

Already using the older single-file `RotationTracker.exe`? The app offers to move you to the folder version the next time it checks for updates. Antivirus programs flag the folder version far less often. (The single-file exe is still published for existing installs.)

### Mac

1. Download **`RotationTracker-mac.zip`** and open it to unzip (Safari usually does this for you).
2. Drag **RotationTracker.app** into your **Applications** folder.
3. The first time, macOS blocks it because it isn't from the App Store or a registered developer. Open it once to see the warning, then go to **System Settings → Privacy & Security**, scroll down, and click **Open Anyway** next to RotationTracker.

After that it opens normally. Works on both Apple-chip and Intel Macs. Keep it in Applications so it can update itself.

### If Windows Security flags it

Some antivirus programs, including Windows Security, sometimes flag small apps that aren't code-signed as **Trojan:Win32/Wacatac.B!ml** or similar. The `!ml` means it's a machine-learning guess, not a match with real malware. Rotation Tracker is open source and every exe on the Releases page is built by GitHub straight from the code in this repo (see the **Actions** tab).

- To check your copy, compare its SHA-256 with the one shown next to the file on the Releases page (PowerShell: `Get-FileHash RotationTracker-windows.zip`).
- If it matches, you can allow it in **Windows Security → Virus & threat protection → Protection history**: open the Rotation Tracker item and choose **Allow on device**.
- Reporting the false alarm to Microsoft at https://www.microsoft.com/en-us/wdsi/filesubmission (choose *Incorrectly detected as malware*) clears it for everyone, usually within a few days.

Signed releases (through SignPath Foundation) are on the way; see the [code signing policy](CODE_SIGNING_POLICY.md).

## Updates

The app checks for a new version each time it starts. When one is out, it asks whether to update; say yes and it downloads the new version, replaces itself and restarts. You can also check any time with the **Updates** button.

If you say no, it won't ask again about that version, but the **Updates** button will still offer it.

### Publishing a new version (for maintainers)

1. Make your changes to `rotation_tracker.py`.
2. Raise `APP_VERSION` near the top of the file (for example `"1.0.0"` → `"1.1.0"`).
3. Commit and push to `main`. The commit message becomes the release notes users see.

GitHub Actions then builds the Windows exe and the Mac app. The release is published as soon as the Windows build is ready, and the Mac version is attached when its build finishes (GitHub's Mac machines are sometimes busy, so that can take a while) (it takes a few minutes; watch the **Actions** tab). Pushes that don't change `APP_VERSION` don't create a release.

Pushing to a branch named `build-something` builds and tests both versions without publishing a release; the Mac test commits a screenshot and results to that branch.

## Building it yourself

Only needed if you want to build locally instead of using the releases.

**Mac:** install Python 3 from [python.org](https://www.python.org/downloads/), then run `bash build_mac.sh` in this folder. The app appears in `dist/`.

**Windows:**

1. Install Python 3 from [python.org](https://www.python.org/downloads/).
   During setup, tick **"Add python.exe to PATH"**.
2. Download this repo (green **Code** button → **Download ZIP**, then unzip it), or clone it.
3. Double-click **`build_exe.bat`**.
4. After a minute or two, **`RotationTracker.exe`** appears in the same folder.

The exe runs on its own, so you can move it anywhere or share it. Python is only needed for building.

> Prefer not to build? Run it directly with `python rotation_tracker.py`.

## Using it

The app has five tabs: **Tracker**, **Paste**, **Saved**, **Tools** and **Settings**.

### Tracker

- **Open…** (`Ctrl+O`, or `⌘O` on Mac) loads a `.json` or `.txt` rotation. You can also drag a rotation file onto the exe.
- **Next turn**: `Space`, `Enter`, `→` or `D`. **Previous turn**: `←` or `A`.
- The dropdown jumps to any turn; **Restart** goes back to the first.
- **Team** (or `T`): every unit's awareness, weapon, cards and notes, plus Wonder's personas and skills.
- **Info**: rotation details, notes and adjustments. It opens automatically when you load a new rotation.
- **Updates** checks for a newer version. To stop the automatic check at startup, untick **Check for updates when the app starts** in **Settings**.
- **On top** keeps the window above the game. **A− / A+** change the text size.
- If you close the app mid-fight, it reopens on the same turn.

### Paste

Paste a rotation straight from chat, in any of the formats below. As you type, the app shows what it found (for example *"22 turns found · 5 team members"*), or what's missing.

- **Load into tracker** opens it right away, without saving.
- **Save…** (`Ctrl+S` / `⌘S`) asks for a **Name**, the **Boss** and the guild boss **Type** (MLD, DOD, NOD or SOS), and adds it to **Saved**. Each rotation is saved as its own file, so you can keep as many as you like. If the box holds a rotation you've already saved, you can **update** it or **save it as a new rotation**.
- **Paste from clipboard** replaces the box with what you copied. Whatever's in the box is kept when you close the app.

### Saved

Your saved rotations, newest first, with the type, boss and number of turns. The boss and type are written at the top of each rotation's file (`Boss: …` and `Type: …`), so they come along when you share it.

- **Open in tracker** (or double-click) opens one on the turn you left it.
- **Edit text** puts it in the Paste tab; **Save…** there updates it.
- **Details…** changes its name, boss or type. **Delete** and **Export…** (save a copy to share).
- **Save current rotation** adds whatever is open in the tracker, such as a file you opened.
- **Show folder** opens the folder they're kept in. Each one is a normal `.txt` or `.json` file, so you can also share or back them up from there:
  - Windows: `%APPDATA%\RotationTracker\Saved rotations`
  - Mac: `~/Library/Application Support/RotationTracker/Saved rotations`

### Tools

LufelNet's **Defense Calculator** and **Critical Calculator**, and Koduck's **Rotation Maker**, without opening a web browser. Pick one at the top of the tab.

- **Windows:** the tool loads inside the Tools tab (it uses Microsoft Edge WebView2, which comes with Windows 10 and 11).
- **Pop out** (Windows) moves the tool into its own window, so you can keep a calculator open next to the game while you flip turns on the Tracker tab. You can pop out several tools at once. **Bring back**, or closing that window, puts it back in the tab. Popping out reloads the page, so enter your numbers after popping out.
- **Mac:** each tool opens in its own window. Click its button again to reopen it after closing.
- To keep popped-out tools above the game, tick **Keep popped-out tools on top of other windows** in **Settings** (the game has to be in windowed or borderless mode).
- **Reload** reloads the page; **Open in browser** opens it in your normal browser instead.
- **Rotation Maker:** build a rotation on the site, copy it, then click **Send copied rotation to Paste**. It opens in the Paste tab, where you can check it, load it and save it.

The calculators are made by LufelNet ([lufel.net](https://lufel.net)) and the Rotation Maker by Koduck ([p5x-rotations.com](https://p5x-rotations.com/vfrp/)); the app just shows their pages.

**Ads:** the pages may show ads, which pay for these free sites. If you'd rather not see them, tick **Block ads in the Tools tab** on the Settings tab (off by default). Please consider supporting LufelNet and Koduck another way if you do.

### Settings: hotkeys that work in the game

Flip turns without leaving the game. On the **Settings** tab, tick **Use global hotkeys**, then click **Change…** next to *Next turn*, *Previous turn* or *Restart* and press the combo you want. These keys work even when the tracker isn't the active window.

- The suggested keys are **Ctrl + Alt + →** and **Ctrl + Alt + ←**. Pick keys the game doesn't use. Plain letters need Ctrl or Alt, so you can still type them.
- Turn on **On top** and play in windowed or borderless mode to see the tracker over the game.
- **Windows:** works straight away. The hotkey goes to the tracker, not the game. If a key is already taken by another app, Settings says so.
- **Mac:** macOS asks for **Input Monitoring** permission the first time (System Settings → Privacy & Security → Input Monitoring → turn on Rotation Tracker, then reopen the app). After an update you may need to turn it off and on again. On a Mac the key also still reaches the game.

## Rotation formats

### JSON

The rotation-builder JSON format (with `setup`, `units`, `elucidator`, `personas` and `turns`) loads as is.

### Shorthand text

The quick style people post in chat works when saved as a `.txt` file:

```
Berry DoD ALL A6R6:

Credits: Misu
13-14 Billion
R6 Cursed Ties

Berry - Perseverance/Sorrow
Kotone - Nativity/Strife
Wonder Personas: Vasuki (Media, Sukukaja), Janosik (Rakunda), Dionysus (Universal Theoria, Cohesion)

T1 Twins Button + Guard, Wonder Guard, Kotone Guard, Berry S1 on Adds
T2 (6) HP Lock, Twins Guard, Berry HL, Wonder Guard, Kotone Guard, Berry S3
T7-8-9 Guard or Heal

Break

B1 (82) Miku S3, Twins S2, Dio Cohesion, Kotone GFBx2, Dio HL, S2, S2
```

- The first line is the title. `13-14 Billion` becomes the score, `R6 Cursed Ties` becomes Wonder's weapon.
- `Name - Card1/Card2` lines and `Wonder Personas:` fill the Team window.
- `T1` is a turn, `B1` is a break turn, `(6)` is the action count, and `T7-8-9` makes three turns.
- Commas separate actions; `+` splits a combo into steps.
- Persona names count as Wonder, so you don't need to write `Wonder` every time: `Janosik Taru` shows as **WONDER [Janosik] Taru**, with the persona in its own colored tag. This works for personas listed in the rotation (including short forms like `Dio` for `Dion`) and for every persona Wonder can use even when the rotation doesn't list them (`Jano` → Janosik, `Jiko` → Jikokuten, `Pyro Jack`, `Qing Long`, and so on). A capitalised name the app doesn't know yet, followed by HL or a move, is also taken as Wonder's persona (`Nian Sig`), while one followed by S1/S2/S3 still goes to the previous character (`Double S3`).
- A bare skill like `S2` goes to the last character who acted (skipping Wonder's HL).
- Short names count as the character: `Liz`, `Eliza` or `Beth` is **Elizabeth** (shown in her own color).
- Elizabeth's and the Twins' elements show as colored tags: `Liz B/C Wind` shows Bless/Curse and Wind, `Twins F/I HL` shows Fire/Ice.
- `VoA` on its own is Yui's.
- Miku's songs count as Miku: `Heaven 2` is her S2 with Heaven, `Fire S1` her S1 with Play-With-Fire.
- `F/I HL` and `P/N HL` count as Twins.
- `Action 19 - T4: ...` works as well as `T4 (19) ...`.
- A `-Break-` line before plain `T8`, `T9` turns marks them as Break 1, Break 2, and so on.
- `Weapon - Persona (skills), Persona (skills)` sets Wonder's weapon and personas, `Borrow Xion's Puppet` adds a borrowed unit, and `Twins > Wonder > Kotone > Puppet` records the turn order.

See the [`examples`](examples) folder for complete rotations in each format.

### Structured text

For full control, write one action per line:

```
title: My Rotation
unit: WONDER DGR R3 | weapon: Cursed Ties | Preferably R6
unit: MIKU A1 R0 | cards: Hope / Labor | elucidator
persona: Vasuki - Mediarama, Matarukaja (healing passives)
button: KOTONE Ast = Go for Broke

TURN 1
TWINS: Gd
BERRY: S1 Skulls
note: shown under the turn name
(alt) BERRY: HL
HP: ON
Any other line shows as a highlighted warning.
```

## Button names

Badges show friendlier names: `Gd` → **Guard**, Kotone's `Ast` → **Go for Broke**. Add more in the `BTN_NAMES` and `CHAR_BTN_NAMES` lists near the top of `rotation_tracker.py`.

## License and privacy

Rotation Tracker is open source under the [MIT license](LICENSE). It sends nothing about you anywhere: it only asks GitHub for updates (you can turn that off in **Settings → Updates**) and loads LufelNet's or Koduck's pages when you open a tool in the **Tools** tab. Details are in the [code signing policy](CODE_SIGNING_POLICY.md#privacy-policy).
