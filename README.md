# Party quiz

A quiz for playing with friends at home. The host runs it on a Mac, the board is on the TV, and each team answers with one phone. Nothing to install on the phones, and no internet needed (except for Spotify songs).

## Start

1. Download this repo (**Code → Download ZIP**) and unzip it.
2. Double-click `Start Quiz.command`. The host page opens in the browser.
   - If macOS says the file can't be opened, go to System Settings → Privacy & Security → **Open Anyway**.
   - If it asks about incoming network connections, choose **Allow**, or the phones can't connect.
3. In **Teams & questions**, add the teams.
4. Click **Open TV window** and move that window to the TV. Use the TV as an *extended* display: a mirrored one shows the answers.
5. Each team scans the code on the TV with one phone on the same Wi-Fi.

It needs Python 3.8 or newer. If it's missing, the start file offers Apple's free Command Line Tools.

## What it does

- **Buttons:** the first team to tap gets the turn and a timer. Mark the answer wrong and the turn passes to the next team in the queue. **Reset queue** starts a new round on the same question.
- **Points:** give them to one team or split them between several, never more than the question is worth.
- **Music:** a file from the `media` folder, or a Spotify song link played through the Spotify app on the Mac. The first tap pauses it.
- **Themes:** Christmas, Meadow and Simple, switchable during the game.
- **Autosave** after every click, and **Undo**.

## Your own questions

Edit them in the app, or upload a CSV or JSON file. `questions.csv` is a demo to copy:

```
category,points,question,answer,media,start
Music,300,Name this song,Song title,song.mp3,45
```

`media` is a file name from the `media` folder or a Spotify song link; `start` is the second the song starts from. Both can stay empty.

More detail, with keyboard shortcuts: `How to play.txt`.

## Files

| File | What it is |
|---|---|
| `app/server.py` | The program: game rules, saving, Spotify |
| `app/host.html` | Host page (opens only on the Mac that runs the quiz) |
| `app/tv.html` | TV screen |
| `app/phone.html` | Phone page |
| `app/base.css`, `app/common.js` | Colours of each theme, live updates, animations |
| `app/art.js`, `app/*.svg` | Creatures and scenery |

The saved game goes into `data/` and is not part of the repo. Licences of the fonts and libraries used are in `app/LICENSES.txt`.
