# Pantry: Final Presentation (Group D)

The slide deck for our MBAX 6418 final presentation: 15 slides, a 10–12
minute talk plus 3 minutes of Q&A.

**To present:** open `Pantry-Presentation-Group-D.html` in any browser. No
install needed: the photos, screenshots and QR code are built into the file.

## Presenting keys

| Key | Does |
|-----|------|
| → / Space / click | Next slide (click the left third to go back) |
| ← | Previous slide |
| F | Full screen |
| N | Show this slide's speaker notes |
| S | Speaker window (notes, timer, next slide); drag it to your laptop screen |
| O | Grid of all slides; click one to jump |
| L | Laser pointer |
| B | Backup screenshots (on the “Let’s cook.” slide), ← → to flip |

Slide 4 (**Run a recipe through the checks**) and slide 7 (**Trace one
recipe**) play short animations. Click the button again to pause or resume.

## Live demo

Before class, double-click **`start-pantry.command`** (macOS), or run
`.venv/bin/python run.py` from the repo root. Keep that window open for the
whole talk. The **Open Pantry** button on the “Let’s cook.” slide only opens
the app at http://127.0.0.1:7860; it can’t start it. The demo script is in
the speaker notes of slide 5.

## Editing the deck

1. Edit the slide you want in `deck/slides/` (one HTML file per slide). The
   text inside `<aside>…</aside>` is that slide’s speaker notes.
2. Rebuild from the repo root:

   ```bash
   python3 presentation/build.py
   ```

3. Open the new `Pantry-Presentation-Group-D.html` to check it, then commit
   both the slide file and the rebuilt HTML.

`build.py` uses only the Python standard library. Slide order is the
`order` list in `deck/deck.json` (`backup.html` is kept but no longer shown).
Styles are in `deck/deck.css`. The interactive extras live in
`interactive.py` and `posh.py`: the animations, the architecture diagram,
the build-stack slide and the photo slides. The photo comes from
`pantry/assets/home.jpg`, and screenshots from `docs/images/`.

**Placeholders to fill in:** `[Speaker 1–3]` in the speaker
notes, and the three `[Role]` cells on the contributions slide. Jack and Marco
run the live demo.

**PDF/PPTX for Canvas:** Jack keeps a matching copy of this deck on claude.ai
that exports to PowerPoint and PDF. Once the text is final here, ask Jack to
sync it before exporting. You can also print the HTML to PDF from Chrome;
each slide comes out as one page.

## How this deck was made

Written and coded with Claude Code (Claude Opus 5.5) from this repo, its docs
and its git history, as slide 8 says. See `docs/AI_USAGE.md`.
