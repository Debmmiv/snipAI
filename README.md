# SnipAI

Press a hotkey, drag a box over any text on your screen, and get a short AI summary in a side
panel. Ask follow-up questions, switch modes (explain, translate, extract text), and keep a local
history of past summaries.

**Windows only.** It uses the Windows global-hotkey hook and Windows' built-in OCR engine.

```
hotkey -> frozen screenshot -> drag a selection -> OCR on your PC -> text to Gemini -> summary
```

Only the **text** found by OCR is sent to Google's Gemini API. If OCR finds little or no text
(a chart, a photo), SnipAI sends the image of your selection instead (this can be turned off).
The **Extract text** mode never leaves your PC.

## Privacy: read this once

- On the **free Gemini tier, Google may use what you send to improve its products.** Avoid
  snipping passwords, private messages or confidential documents unless you are on a paid tier.
  SnipAI shows this notice on first run.
- Screenshots are never written to disk. History stores summaries only (optionally the captured
  text too, off by default), in a local database you can clear from the History window.
- The API key is stored in Windows Credential Manager, not in a file.

## Install (from source)

1. Install Python 3.10 or newer.
2. In this folder:

   ```
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   python -m snipai
   ```

3. On first run, accept the privacy notice and paste a Gemini API key
   (free: <https://aistudio.google.com/apikey>) in the Settings window that opens.

For development (tests, building the exe): `pip install -r requirements-dev.txt`.

### OCR

- **Windows OCR (default).** Needs an OCR-capable language installed under
  *Settings > Time & language > Language & region*. Add one if the first snip says no OCR
  language is installed.
- **Tesseract (optional fallback).** Install the Tesseract program
  (<https://github.com/UB-Mannheim/tesseract/wiki>) and `pip install pytesseract`.
  Choose it in Settings > OCR engine, or leave on `auto`.
- With neither working, SnipAI falls back to sending the image (if enabled in Settings).

## Using it

| Action | Default |
|---|---|
| Snip and run the selected mode | `Ctrl+Alt+S` |
| Snip and run a fixed mode (Extract text) | `Ctrl+Alt+E` |
| Cancel a selection | `Esc` or right-click |

Both hotkeys and the direct mode are configurable in Settings. If a hotkey does not work inside
an app running as administrator, run SnipAI as administrator too (Windows blocks hooks across
privilege levels).

Modes: **Summarize** (default), **TL;DR**, **Explain**, **Extract text**, **Translate**, **Answer**.
Pick one in the panel, then press **Re-run** to run it again on the last capture. Type under the
answer to ask follow-ups; Pressing **Snip** again starts a fresh conversation.

The tray icon menu has *Pause hotkeys*, *Snip now*, *History*, *Settings* and *Quit*.

### Models and free-tier limits

The default model is `gemini-3.8-flash`. Model names and free-tier availability change, so if you
see "cannot find that model", open Settings, press **Fetch models**, and pick one from the list.
Free-tier rate limits are per project and per model; when you hit one, SnipAI retries once for
short waits and otherwise tells you how to proceed.

## Build a single .exe

```
pip install -r requirements-dev.txt
pyinstaller snipai.spec
```

Result: `dist\SnipAI.exe`. The key is entered in Settings on first run (a `.env` file is not
bundled). Optional: tick *Start SnipAI when Windows starts* in Settings.

## Tests

```
python -m unittest discover -s tests -v
```

(or `pytest`). The suite covers capture math, OCR dispatch, the Gemini client (HTTP mocked),
the pipeline, history, settings and the controller's state handling. When PyQt6 is not
installed the controller tests use a small Qt stand-in (`tests/qt_stub.py`); with PyQt6
installed they are skipped. Real-screen behavior (overlay, DPI, multi-monitor, Windows OCR,
hotkeys) needs the manual checklist in `tests/MANUAL_TESTS.md`.

## Project layout

```
src/snipai/
  __main__.py        entry point (python -m snipai)
  app.py             controller: wires hotkey, tray, overlay, panel and worker thread
  config.py          settings, storage paths, API key lookup (env var, then Credential Manager)
  state.py           snip lifecycle state machine (no Qt)
  capture.py         freeze screen, DPI-correct crop, downscale and encode
  ocr.py             Windows OCR and Tesseract
  pipeline.py        OCR -> Gemini orchestration, follow-ups
  history.py         SQLite history
  hotkey.py          global hotkeys
  autostart.py       start with Windows
  tray.py            system tray
  prompts.py         one prompt per mode
  ai/client.py       Gemini REST client, streaming, typed errors
  ui/                overlay, side panel, settings and history windows, styles
tests/               unit tests and a manual checklist
```

## Files and logs

| What | Where |
|---|---|
| Settings | `%APPDATA%\SnipAI\settings.json` |
| History | `%LOCALAPPDATA%\SnipAI\history.db` |
| Log | `%LOCALAPPDATA%\SnipAI\Logs\snipai.log` |

## Troubleshooting

- **Nothing happens on the hotkey:** check the tray menu is not on *Resume hotkeys* (paused), and
  that another program is not using the same combination.
- **"Windows has no OCR language installed":** add a language pack as described above.
- **"rate limit or quota":** wait a minute, or choose another model.
- **Wrong region captured:** please report it with your monitor layout and scaling; see the manual
  checklist.
