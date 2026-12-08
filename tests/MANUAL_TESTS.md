# Manual test checklist

The automated tests cannot see a real screen. Run these on Windows 10/11 before a release.
Tick each line; note the display setup you used.

## Capture and overlay
- [ ] Single monitor at 100% scaling: the captured text matches what was under the box.
- [ ] Single monitor at 125% and 150% scaling: same check (this was the original wrong-region bug).
- [ ] Two monitors, same scaling: snip on each monitor.
- [ ] Two monitors with different scaling (e.g. 100% and 150%): snip on each monitor.
- [ ] Monitor arranged to the left of / above the primary (negative coordinates): snip on it.
- [ ] The overlay and the dim layer never appear in the captured image (use *Copy extracted text* or a
      snip of a bright area and check the Extract text result).
- [ ] The side panel is open and sits over the text you want: the text still captures correctly.
- [ ] Click without dragging: nothing happens, overlay stays open.
- [ ] Tiny drag (under 10 px): nothing happens, overlay stays open.
- [ ] `Esc` cancels. Press the hotkey again immediately: the overlay opens (regression test).
- [ ] Right-click cancels, hotkey works again.
- [ ] Press the hotkey twice quickly: only one overlay opens.
- [ ] Drag from bottom-right to top-left: still captures the right area.

## Hotkeys and tray
- [ ] Default hotkeys work from Notepad, a browser and a game-style fullscreen window (windowed borderless).
- [ ] `Ctrl+Shift+S` still does "Save As" in your editor (it is no longer taken over).
- [ ] Tray: *Pause hotkeys* stops both hotkeys, *Resume hotkeys* restores them.
- [ ] Tray: *Snip now* captures without the tray menu showing in the image.
- [ ] Changing a hotkey in Settings takes effect without a restart; an invalid one is rejected.
- [ ] Quit from the tray and from the panel: process exits, hotkeys stop working.

## OCR and answers
- [ ] Article text: Summarize gives a short gist plus bullets.
- [ ] Each mode (TL;DR, Explain, Extract text, Translate, Answer) returns something sensible.
- [ ] Extract text on normal text: answer appears instantly and the status says nothing was sent.
- [ ] Snip a photo or chart with no text: the image fallback runs (status says so).
- [ ] Turn the fallback off and repeat: a clear "no readable text" message appears.
- [ ] Remove all Windows OCR languages (or test on a machine without one): a clear message appears.
- [ ] Non-English text with the matching Windows OCR language installed.

## Panel
- [ ] Panel hidden via *Hide*, then snip: it reappears with the answer.
- [ ] Answer streams in and is rendered as Markdown (bold, bullets).
- [ ] Cancel during a request: status says Cancelled, new snip works.
- [ ] Rapid second snip while the first is running: only the second answer is shown.
- [ ] Follow-up question keeps the context; follow-up after an image-fallback snip still knows the image.
- [ ] *Re-run* with another mode uses the same capture.
- [ ] *Copy answer* and *Copy extracted text* copy the right text.

## Errors
- [ ] Wrong API key: message points to Settings.
- [ ] Unplug network: "Could not reach Gemini" message, app recovers when plugged back in.
- [ ] Bad model name: "cannot find that model" message; *Fetch models* lists valid ones.
- [ ] Hit a rate limit (repeat snips quickly on the free tier): clear message, app recovers.

## Settings, history, startup
- [ ] First run: privacy notice appears; *Quit* exits; *I understand* continues and opens Settings for the key.
- [ ] Key saved in Credential Manager (visible under "SnipAI"); *Remove saved key* deletes it.
- [ ] History lists snips newest first; Delete and Clear all work; limits prune old entries.
- [ ] History off: new snips are not saved. Store captured text on: it appears in History.
- [ ] *Start with Windows* toggles the Run entry; reboot confirms.
- [ ] Packaged `dist\SnipAI.exe` works on a machine without Python, with no console window.
