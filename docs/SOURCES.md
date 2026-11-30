# Sources

Every data and service Pantry uses, and why. No paid services.

## Class endpoints (class-endpoints.txt, git-ignored)

- **Port 9001 — Qwen3.6-35B-A3B-AWQ-4bit** (cyankiwi/Qwen3.6-35B-A3B-AWQ-4bit,
  vLLM server): photo scanning (vision), recipe generation, substitutions,
  cheaper swaps, shopping-list grouping. OpenAI-compatible
  `POST /v1/chat/completions`. Thinking disabled via `reasoning_effort:
  "none"` (verified live: `completion_tokens_details.reasoning_tokens == 0`).
  Temperatures used: 0.0–0.3. Structured outputs request
  `response_format: {"type": "json_object"}` and are validated against JSON
  schemas, with repair/retry (default 3 attempts) before any error is shown.
- **Port 9002 — Nemotron-3-Embed-1B** (nvidia/Nemotron-3-Embed-1B-BF16):
  ingredient-name matching fallback. OpenAI-compatible
  `POST /v1/embeddings` (base URL has no `/v1` suffix, but the endpoint
  path is `/v1/embeddings`), 2048-dimensional vectors. Billed as "match
  ingredient names across sources"; used only after exact + alias matching,
  in ONE batched request.
- **Port 9000** is reserved for Hermes and is never called by this app.

### Embedding matching threshold (measured live, 2026-11-24)

Nemotron cosine similarities for real food terms:

| Pair | Cosine |
|------|--------|
| onion / yellow onion | 0.872 |
| scallions / green onions | 0.866 |
| breadcrumbs / flour | 0.831 |
| yogurt / greek yogurt | 0.810 |
| whole milk / milk | 0.808 |
| chicken breast / chicken | 0.785 |
| sriracha / hot sauce | 0.765 |
| egg noodles / spaghetti | 0.757 |
| truffle / milk | 0.756 |
| butter / unsalted butter | 0.739 |
| cilantro / parsley | 0.736 |
| **salt / sugar (unrelated)** | **0.900** |

Nemotron embeds ALL food terms in a tight ~0.73–0.90 band, so no moderately
low threshold separates true from false matches — "salt" would match a
" sugar" inventory at 0.900. Pantry therefore uses:

- exact matching (case/whitespace/plural-normalized),
- a curated alias table (scallions→green onions, butter→unsalted butter,
  …) — matched exactly, never guessed,
- embeddings only as a last resort at **threshold 0.92**, which lies above
  every measured unrelated pair; below that, no match is claimed.

Implied consequence: the embedding fallback rarely fires; the alias table is
the workhorse for common naming variants. This is a deliberate correctness
trade-off (no invented ingredient matches) and is documented in
docs/BUILD_LOG.md.

## External free APIs

- **USDA FoodData Central API** (free key: https://fdc.nal.usda.gov/api-key-signup.html)
  - Base: `https://api.nal.usda.gov/fdc/v1`
  - `foods/search` (by ingredient name) and `food/{fdc_id}` (nutrient detail).
  - Macros per 100 g, nutrient numbers 208 (energy), 203 (protein),
    205 (carbohydrate), 204 (total lipid/fat).
  - Every lookup cached in SQLite (searches 30 days, nutrient details
    90 days). Missing key ⇒ "macros unavailable" — LLM macro claims are
    never shown as facts.
- **Kroger Products API** (free developer key: https://developer.kroger.com/documentation/getting-started)
  - OAuth2 client-credentials flow (`scope=product.compact`), token cached
    until near expiry.
  - `locations` (store lookup by ZIP code) and `products`
    (`filter.term=<ingredient>` + `filter.locationId`).
  - Prices: cheapest listing found for the ingredient term at the user's
    store; every lookup cached in SQLite (stores 30 days, products 24 hours).
  - Missing credentials ⇒ "prices unavailable" — never invented numbers.

## Images

Tab banner photos live in `pantry/assets/` (see `pantry/assets/README.md`
for which file goes with which tab). A tab whose photo is missing shows a
gold gradient instead.

- `home.jpg` (Home hero: dark kitchen with a wood island) and `cook.jpg`
  (Cook Now: mezze board), plus crops of those two photos for the other
  tabs (`inventory`, `plan`, `saved`, `settings` from the kitchen;
  `reverse`, `targets` from the board), were supplied by Jack Collins on 2026-11-30 from
  **Adobe Stock** (free collection, per Jack). **Before submission, record
  each photo's Adobe Stock ID/URL here and confirm it was downloaded with a
  license (no watermark).**
- More Adobe Stock photos were chosen for the other tabs; the copies shared
  so far are watermarked previews, which can't be used in the finished app.
  Add the licensed, watermark-free downloads with the file names in
  `pantry/assets/README.md`.
- Heading font: Playfair Display (SIL Open Font License), loaded from
  Google Fonts; falls back to Didot/Georgia offline.

## Apps referenced

None. Pantry is built from scratch and not modeled on any existing app; it
only consumes the APIs above.

## Other libraries

Python/Gradio/SQLite stack — see requirements.txt for pinned versions.
