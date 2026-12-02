# AI Usage (Build Stack)

How AI coding tools were used to build Pantry, and where they got things
wrong. This is the source for the **Build Stack** and **Build Process & Bug
Testing** slides. Facts here come from the commit history (co-author lines)
and `docs/BUG_LOG.md`.

The models *inside* the app (Qwen3.6-35B-A3B for recipes and photos,
Nemotron-3-Embed-1B for name matching) are part of the product, not coding
tools; see README → Model / API stack.

## Tools and who used them

| Tool / model | Used by | For |
|---|---|---|
| **Claude Code** with **Claude Opus 5.5** (Anthropic) | Jack Collins (16 of 17 commits credit it) | Bug bashes and fixes (amounts, units, retries, pricing, allergy/diet gaps, input checks); the UI redesign (CU colors, Home tab, photo banners, My Kitchen cards, cravings and sliders, source links); docs |
| **Claude Code** with **Claude Opus 5.5** | Lucas Schanz | Cook Now preferences, diet & allergies, I Cooked This, cost per serving, dark-mode readability |
| **Claude Code** with **Claude Opus 5.5** | Marco Schanz (15 of 18 commits credit it) | Loading overlay, impossible-goal warning, guided 1-2-3 Home path, Goals auto-balance / Balance for Me, USDA lookup fix |
| **Hermes Agent** with **DeepSeek-V4-Flash-0731** (class endpoint, port 9000) | Braden Anderson (braden-anderson1) | Initial build of the app (first commit) |
| **Hermes Agent** with **DeepSeek-V4-Flash-0731** (class endpoint, port 9000) | Ethan Steinmetz (esteinmetz23) | Runtime QA report and its fixes |
| **ChatGPT** (OpenAI) | Jack Collins | The "Pantry: The Cookbook" cover image on the Saved tab (see docs/SOURCES.md) |
| **Claude Code** with **Claude Opus 5.5** | Jack Collins | The final presentation in `presentation/`: slide text, speaker notes and demo script drawn from this repo, its docs and git history; the HTML deck’s animations and architecture diagram; the build script |

Commits made with Claude Code carry a `Co-Authored-By: Claude …` line, so
`git log` shows exactly which changes had its help. Hermes Agent doesn't add
such a line, so Braden's and Ethan's commits are credited here instead. The
model for Hermes is the one the class endpoint serves for it
(`deepseek-ai/DeepSeek-V4-Flash-0731`, per the class endpoints handout).

## Where the AI got it wrong, and how we caught it

Each of these was written by the AI coding agent, looked fine, and was only
caught by testing against the real app or real data:

| What went wrong | How it was caught | What we did |
|---|---|---|
| A "cooked rice" fix read the word *cooked* in recipe notes; a live recipe said "uncooked; cooked weight approx. 250 g" and was miscounted | Live recipes against USDA | Dropped the keyword check; the prompt defines amounts as uncooked weight |
| A shorter-search fallback priced "gluten-free bread" as **hummus**, making a ✅ VERIFIED recipe cost $20.62 | Real recipe in the browser | Search the descriptive part of a name first; real price $7.26 |
| The custom theme crashed the app at launch (a font setting) | Starting the app | Fixed; a test now does the same check launch does |
| A blur effect on cards hid every dropdown menu behind the next card | Clicking a dropdown in the browser | Removed the blur from cards |
| Fade-in animations could leave the page invisible | Browser timing check | Animations no longer start invisible |
| Scroll-to-top code on the Home buttons broke them in Gradio 6.32 | Marco testing Home | Marco split the click into two steps |
| The loading overlay's 10-minute safety limit never released a stuck page, and its "progress" steps were invented | Code review + simulated stuck request | Fixed the limit; honest text with a real timer |
| The credential sweep reported "OK" while checking **zero** class keys | Planting a fake key in a test copy | Fixed the pattern; tests added |
| The allergy never-use list let "tomato" through when "tomatoes" was listed | In-depth bug test of tricky names | Singular forms matched; tests added |

## What we learned

- **Verify live, not just in tests.** Most of the misses above passed the
  unit tests; they showed up with real model output, real prices or a real
  browser.
- **Review AI code like a teammate's.** Several bugs were in code that read
  well but did the wrong thing in an edge case (stuck requests, plurals,
  hyphens).
- **Make the AI prove claims.** Asking for a measurement ("does the tab bar
  move? by how many pixels?") or a reproduction beat accepting "fixed".
- **Keep a paper trail.** Bugs go in `docs/BUG_LOG.md` with how they were
  found, and AI-assisted commits are labelled, which made this page and the
  contributions slide easy to write.
