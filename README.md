# Traceleaf

A web browser for Windows and Android for people who need to show how they reached a result. Browse with tabs, history, private windows, split view, tracker blocking and 27 built-in search engines. Capture a sequence of visible pages with notes, then export a self-contained QA report.

## Install

Download the newest **Setup.exe** (Windows) or **Android-test.apk** from [Releases](https://github.com/Kunjan2003/Browser/releases). Neither is signed with a paid certificate, so Windows SmartScreen and Android show a warning first.

## Run from source on Windows

1. Install 64-bit Python 3.12 or 3.13 with its Windows Python launcher.
2. Extract or clone the project to a writable folder.
3. Double-click **Start-Traceleaf.cmd**. The first launch downloads the pinned PySide6 dependencies and creates a virtual environment. The window opens on the home page.

For Linux desktop development, run these commands from the project directory. Use a distribution supported by the PySide6 wheels and a working graphical session.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python browser.py
```

## Try a two-step report

1. Open **Dispatch desk** on the home page and filter the fictional orders by `1042`.
2. Select **Capture step**, enter “Order list shows ₹1,250” and save.
3. Open **TL-1042**. The practice data deliberately shows an order total of ₹1,250 and an invoice total of ₹1,350.
4. Capture a second step describing the ₹100 discrepancy. Double-click either entry in the trail to review the saved image and note.
5. Choose **Export trail**, extract the ZIP and open **index.html**. The report includes both steps in order, their visible URLs, UTC timestamps and viewport screenshots. **trail.json** contains the same metadata for other tools.

Each capture is manual. The application saves bookmarks, your working trail and a Chromium site profile in the operating system's user data directory. A shared export includes the visible page contents, address and notes you chose to capture. Remove steps from the panel to begin a fresh trail. Private windows keep no history, cookies or site data after they close; bookmarks, settings and captured steps you save from one are kept.

## Search engines

Choose the default from the button beside the address bar. If a search is open or typed, picking another engine repeats it there. Type `@` and a keyword to use an engine once:

- Web: `@d` DuckDuckGo, `@g` Google, `@b` Bing, `@br` Brave, `@y` Yahoo, `@sp` Startpage, `@e` Ecosia, `@q` Qwant, `@m` Mojeek, `@sw` Swisscows, `@k` Kagi, `@ya` Yandex, `@bd` Baidu, `@n` Naver
- AI: `@p` Perplexity, `@gpt` ChatGPT, `@ai` Google AI Mode
- Sites: `@yt` YouTube, `@w` Wikipedia, `@gi` Google Images, `@map` Google Maps, `@gs` Google Scholar, `@gh` GitHub, `@so` Stack Overflow, `@r` Reddit, `@az` Amazon India, `@fk` Flipkart

Add any other engine in **☰ → Settings** with its address and `%s` where the search words go. Address suggestions come only from local history and bookmarks.

## Features

All of these are in the **☰** menu.

- **Home page:** search, your own shortcuts, recent sites, daily picks to explore, news from BBC and The Hindu, and weather for a city you choose. News and weather are fetched only while they are switched on. Private windows show none of it.
- **Video player:** when you play a video on a site, it opens in the built-in player with quality, speed, pop-out and download. It also plays H.264 video, which the web engine here cannot. Switch it off in Settings, or press Esc to return to the page. Live, encrypted and DRM videos cannot be saved, and YouTube and paid streaming services keep their own players.
- **Passwords:** logins are encrypted with AES-256-GCM under a master password that is never stored and cannot be recovered. Logins are offered only to the exact site they were saved on, and only filled when you press Ctrl+Shift+L. Import a CSV exported from Chrome, Edge or Firefox.
- **Ad blocking:** EasyList, EasyPrivacy and IndianList, refreshed every four days. Switch it off for one site from the menu.
- **Sync:** choose a folder that OneDrive, Google Drive or Dropbox already copies between computers. Bookmarks, logins, search engines and open tabs go into one encrypted file. History is not synced.
- **Tab groups:** right-click a tab. **Reading mode:** F9. **Split view**, **screen sharing** and **passkeys** are supported.
- **AI:** summarise a page, ask about it, or let it carry out a task one approved step at a time. Works with an Anthropic API key, any OpenAI-compatible service, or free with [Ollama](https://ollama.com) on your computer. Page text is sent only when you press a button. Password, card and file fields are never shown to the AI.
- **Extensions:** add Manifest V3 extensions from a folder or ZIP. Many Chrome extensions rely on features this engine lacks.
- **Updates:** checked daily. The installer is run only after you agree and only if its published checksum matches.

## Android

The Android app has the same home page, search engines, video player, passwords, ad blocking, AI assistant, sync, tab groups, split view, reading mode, private tabs, evidence trail and settings. Both apps read the same files in `assets/` for the home page, page scripts, search engines and icons, so a change there reaches both.

To keep a phone and a computer in step, turn on sync on the computer with a cloud folder such as Google Drive. On the phone, choose **⋮ → Sync → Use the sync file from another device**, pick `traceleaf-sync.json` from that folder and enter the same sync password.

A few things differ because Android's web engine does not offer them: extensions, developer tools, passkeys and screen sharing are Windows only. Private tabs need a recent Android System WebView. The dark pages setting applies to tabs opened after you change it. Update checks open the download page instead of installing.

## Controls

| Action | Shortcut |
| --- | --- |
| Focus the address or search bar | Ctrl+L |
| Open or close a tab | Ctrl+T / Ctrl+W |
| Back or forward | Alt+Left / Alt+Right |
| Reload | Ctrl+R |
| Toggle bookmark | Ctrl+D |
| Capture a step | Ctrl+Shift+S |
| Reopen a closed tab | Ctrl+Shift+T |
| Next or previous tab | Ctrl+Tab / Ctrl+Shift+Tab |
| Private window | Ctrl+Shift+N |
| History / Downloads | Ctrl+H / Ctrl+J |
| Clear browsing data | Ctrl+Shift+Del |
| Find in page | Ctrl+F |
| Save as PDF | Ctrl+P |
| Fill a saved login | Ctrl+Shift+L |
| Reading mode | F9 |
| Zoom in, out, reset | Ctrl++ / Ctrl+- / Ctrl+0 |
| Full screen / Developer tools | F11 / F12 |

## Test

On Windows, run `.venv\Scripts\python.exe -m unittest discover -s tests -v`. On Linux, run `.venv/bin/python -m unittest discover -s tests -v`. For a headless Linux run, prefix the command with `QT_QPA_PLATFORM=offscreen`.

Tests create a temporary profile and journal, load the practice app and a loopback HTTP server in the real Qt WebEngine, operate native controls, and validate the resulting exports and downloads. The suite requires no external website. GitHub Actions runs it on Windows. `tests/test_android_core.py` runs the Android app's Java code beside the Python code and compares the answers; it needs a JDK and an `org.json` jar (`ORG_JSON_JAR`). `android/try_app.py` drives the real Android app on an emulator against dummy pages, a dummy AI service, dummy videos and a sync file that the desktop code reads and changes.

## Design and maintenance

The interface uses the familiar [Firefox bookmark star](https://support.mozilla.org/en-US/kb/bookmarks-firefox) and the tabbed browsing model illustrated by the [Qt Simple Browser](https://doc.qt.io/qtforpython-6/examples/example_webenginewidgets_simplebrowser.html). Traceleaf adds a local evidence trail for manual QA. There is no account service or cloud upload.

The renderer and network stack come from Qt WebEngine. This is an early desktop release. The Android app uses the phone's own System WebView. Dependency updates and security patches must be installed by the maintainer or user. Re-test after changing the version in requirements.txt. `version.py` holds the version; pushing a matching tag such as `v0.3.0` builds and publishes the installer and APK. Reading mode uses Mozilla Readability (Apache 2.0, in `vendor/`).

## Known limits

- The web engine in the PySide6 wheels has no H.264 or AAC support. The built-in player covers most of those videos, but some sites refuse to start at all, and video calls that need H.264 do not work.
- There is no DRM (Widevine) module, so paid streaming services will not play protected video.
- Google may refuse sign-in from browsers built on an embedded engine.
- Pages that hit these limits can be opened with **☰ → More → Open this page in your other browser**.
