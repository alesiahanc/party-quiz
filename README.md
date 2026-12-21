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
- **Picture hints:** up to three (or more) pictures per question, shown one after another. A picture appears only when the buttons open, and each new picture lets every team tap again.
- **Soundtracks:** put a video (file or YouTube link) in `media`. Only its sound plays during the question; with the answer, the TV shows the video from the same second.
- **Answer clips and pictures:** a video, a YouTube link or a picture (for example the full film poster) shown on the TV with the answer.
- **Themes:** Christmas, Meadow and Simple, switchable during the game.
- **Autosave** after every click, and **Undo**.

## Your own questions

Edit them in the app, or upload a CSV or JSON file. `questions.csv` is a demo to copy:

```
category,points,question,answer,media,start,clip,clip_start
Music,300,Name this song,Song title,song.mp3,45,,
Films,200,Name the cartoon,The Snowman,hint1.jpg | hint2.jpg | hint3.jpg,,https://youtu.be/VIDEO_ID,30
```

- `media`: a file from the `media` folder, a Spotify song link, or several pictures separated by `|` for picture hints.
- `start`: the second the song starts from.
- `media` can also be a video file or a YouTube link: a soundtrack question, heard during the question and seen with the answer.
- `clip`: a video, a picture or a YouTube link shown when the answer is shown; `clip_start` is the second a video starts from.

Only `category`, `points`, `question` and `answer` are needed. Commas or semicolons both work, and a title line that Numbers or Pages adds above the columns is skipped.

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

Made with love by [@alesiahancdraws](https://www.instagram.com/alesiahancdraws/).

The saved game goes into `data/` and is not part of the repo. Licences of the fonts and libraries used are in `app/LICENSES.txt`.
