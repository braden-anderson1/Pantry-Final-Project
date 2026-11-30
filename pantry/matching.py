"""Ingredient-name matching: exact -> aliases -> embedding similarity.

Order of operations (documented in docs/SOURCES.md):
1. Exact match on normalized names (case/whitespace/plural-insensitive).
2. Curated alias table (e.g. "scallions" -> "green onions").
3. Nemotron embedding cosine similarity with a documented threshold. The
   embeddings client is only touched when steps 1-2 fail, and match_all
   batches every needed embedding into ONE request.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

# Nemotron-3-Embed-1B cosine threshold treated as "same ingredient".
#
# Tuned from live measurements (table in docs/SOURCES.md): Nemotron scores
# ALL food terms between ~0.73 and ~0.90 (e.g. salt ~ sugar = 0.900, while
# whole milk ~ milk = only 0.808). A lower threshold would fabricate matches
# ("salt" matching an inventory of "sugar"). 0.92 therefore fires only for
# near-identical phrasings; common name variants are handled by the curated
# alias table above, which is matched EXACTLY and never guesses.
EMBED_MATCH_THRESHOLD = 0.92

# canonical ingredient -> common synonyms (all matched both ways)
_RAW_ALIASES: dict[str, tuple[str, ...]] = {
    "green onions": ("scallion", "scallions", "spring onion", "spring onions"),
    "cilantro": ("coriander leaves", "fresh coriander", "coriander",
                 "fresh cilantro"),
    "bell pepper": ("capsicum", "bell peppers", "sweet pepper", "sweet peppers"),
    "zucchini": ("courgette", "courgettes", "zucchinis"),
    "eggplant": ("aubergine", "aubergines", "eggplants"),
    "ground beef": ("minced beef", "hamburger meat", "ground chuck",
                    "beef mince", "ground beef"),
    "heavy cream": ("heavy whipping cream", "whipping cream", "double cream"),
    "all-purpose flour": ("plain flour", "ap flour", "all purpose flour"),
    "baking soda": ("bicarbonate of soda", "sodium bicarbonate"),
    "brown sugar": ("light brown sugar", "dark brown sugar"),
    "white sugar": ("granulated sugar", "sugar"),
    "olive oil": ("extra virgin olive oil", "evoo"),
    "unsalted butter": ("butter", "sweet cream butter"),
    "baby spinach": ("spinach", "fresh spinach", "baby spinach leaves"),
    "roma tomatoes": ("plum tomatoes", "roma tomato", "plum tomato"),
    "yogurt": ("yoghurt", "greek yogurt", "greek yoghurt"),
    "chicken breast": ("chicken breasts", "boneless chicken breast",
                       "boneless chicken breasts", "chicken"),
    "red onion": ("red onions"),
    "yellow onion": ("yellow onions", "brown onion", "brown onions"),
    "garlic": ("garlic cloves", "clove of garlic", "cloves of garlic"),
    "lemon juice": ("fresh lemon juice", "juice of a lemon", "juice of lemon"),
    "soy sauce": ("soya sauce"),
    "ketchup": ("tomato ketchup"),
    "cornstarch": ("cornflour", "corn starch"),
    "sweet potato": ("sweet potatoes", "yam", "yams"),
    "chickpeas": ("garbanzo beans", "chick peas", "chickpea"),
    "egg noodles": ("egg noodle"),
    "parmesan": ("parmesan cheese", "parmigiano"),
    "cheddar": ("cheddar cheese"),
    "mozzarella": ("mozzarella cheese", "fresh mozzarella"),
    "cream cheese": ("soft cream cheese"),
    "sour cream": ("creme fraiche", "creme fraîche"),
    "bacon": ("bacon strips", "streaky bacon"),
    "chicken thighs": ("chicken thigh", "boneless chicken thighs"),
    "pork chops": ("pork chop", "pork loin chops"),
    "tomato paste": ("tomato puree", "tomato concentrate"),
    "tomato sauce": ("passata", "tomato passata", "marinara sauce"),
    "vegetable oil": ("canola oil", "sunflower oil", "neutral oil",
                      "cooking oil"),
    "sesame oil": ("toasted sesame oil"),
    "rice": ("white rice", "long grain rice"),
    "basmati rice": ("basmati",),
    "jasmine rice": ("jasmine",),
    "potatoes": ("potato", "russet potatoes", "yukon gold potatoes"),
    "onion": ("onions", "white onion", "white onions", "yellow onion",
              "yellow onions", "brown onion", "brown onions"),
    "carrots": ("carrot",),
    "broccoli": ("broccoli florets"),
    "cauliflower": ("cauliflower florets"),
    "green beans": ("green bean", "string beans", "string bean"),
    "peas": ("pea", "frozen peas", "garden peas"),
    "corn": ("sweet corn", "corn kernels", "frozen corn"),
    "mushrooms": ("mushroom", "cremini", "cremini mushrooms", "button mushrooms"),
    "strawberries": ("strawberry"),
    "blueberries": ("blueberry"),
    "bananas": ("banana"),
    "apples": ("apple"),
    "lemons": ("lemon"),
    "limes": ("lime"),
    "chicken stock": ("chicken broth"),
    "beef stock": ("beef broth"),
    "vegetable stock": ("vegetable broth"),
    "coconut milk": ("canned coconut milk", "light coconut milk"),
    "rolled oats": ("oatmeal", "old fashioned oats", "rolled oat"),
    "breadcrumbs": ("bread crumbs", "panko", "panko breadcrumbs"),
    "whole wheat flour": ("wholemeal flour", "whole grain flour"),
    "honey": ("liquid honey"),
    "maple syrup": ("pure maple syrup"),
    "chili powder": ("chile powder", "chilli powder"),
    "paprika": ("smoked paprika", "sweet paprika"),
    "cumin": ("ground cumin", "cumin seeds"),
    "cinnamon": ("ground cinnamon", "cinnamon powder"),
    "ginger": ("fresh ginger", "ginger root"),
    "turmeric": ("ground turmeric"),
    "black pepper": ("pepper", "ground black pepper", "freshly ground black pepper"),
}

# Bare-string entries above become single-element tuples so aliases always
# iterate as names, never as characters.
ALIASES: dict[str, tuple[str, ...]] = {
    k: (v if isinstance(v, tuple) else (v,)) for k, v in _RAW_ALIASES.items()
}


# Size / prep / state words the LLM puts in front of an ingredient. They do
# not change WHAT the ingredient is, so "Large Eggs" is "eggs" and "cooked
# jasmine rice" is "jasmine rice". Words that do change it (whole milk,
# ground beef, frozen peas, green onions, white rice) are NOT listed.
_DESCRIPTORS = {
    "large", "medium", "small", "extra-large", "jumbo", "big",
    "fresh", "freshly", "cooked", "uncooked", "raw", "chilled", "cold",
    "warm", "leftover", "day-old", "chopped", "diced", "minced", "sliced",
    "shredded", "grated", "beaten", "peeled", "boneless", "skinless",
    "organic", "ripe",
}
_PARENS = re.compile(r"\([^)]*\)")


def normalize_name(name) -> str:
    """Lowercase, collapse whitespace, and strip common plural 's'.

    Also drops parenthetical notes ("Scallions (Green Onions)"), anything
    after a comma ("chicken breast, cubed") and leading size/prep words
    ("Large Eggs"), so LLM-styled names still match the inventory.

    Applied to BOTH sides before exact/alias comparison, so "egg" matches
    inventory "eggs" and vice versa.
    """
    text = _PARENS.sub(" ", str(name or "")).split(",")[0]
    text = re.sub(r"\s+", " ", text).strip().lower()
    words = text.split(" ")
    while len(words) > 1 and words[0] in _DESCRIPTORS:
        words.pop(0)
    text = " ".join(words)
    # "-oes" (tomatoes, potatoes) and "-ies" (berries, cherries) plurals
    if len(text) > 4 and text.endswith("oes") and not text.endswith("shoes"):
        return text[:-2]
    # "-ies" -> "-y" (berries -> berry); singular "-ie" words get the same
    # spelling so cookie/cookies and veggie/veggies still compare equal.
    if len(text) > 4 and text.endswith("ies"):
        return text[:-3] + "y"
    if len(text) > 3 and text.endswith("ie"):
        return text[:-2] + "y"
    if (text.endswith("s") and not text.endswith(("ss", "us"))
            and len(text) > 3 and " " not in text[-3:]):
        text = text[:-1]
    return text


def lexical_conflict(a, b) -> bool:
    """True when two names share a word but name different things.

    Embeddings score "white pepper" ~ "white rice" above the threshold
    because of the shared word; a shared modifier with a different head noun
    ("chicken thigh" vs "chicken breast") is never the same ingredient. A
    name contained in the other ("cheddar" / "cheddar cheese") is allowed.
    """
    ta, tb = normalize_name(a).split(), normalize_name(b).split()
    if not ta or not tb:
        return False
    sa, sb = set(ta), set(tb)
    if sa <= sb or sb <= sa:
        return False
    return bool(sa & sb) and ta[-1] != tb[-1]


def cosine(a, b) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


@dataclass(frozen=True)
class MatchResult:
    matched: bool
    matched_name: str | None
    method: str  # exact | alias | embedding | none
    similarity: float | None = None

    def __str__(self):
        if self.matched:
            return f"'{self.matched_name}' ({self.method})"
        sim = f" ({self.similarity:.2f})" if self.similarity is not None else ""
        return f"no match ({self.method}){sim}"


def _alias_reverse_map() -> dict[str, str]:
    rev: dict[str, str] = {}
    for canonical, synonyms in ALIASES.items():
        rev[normalize_name(canonical)] = canonical
        for syn in synonyms:
            rev[normalize_name(syn)] = canonical
    return rev


_ALIAS_REVERSE = _alias_reverse_map()


def _canonical_map(names) -> dict:
    """{canonical-or-normalized name: original name} for alias lookups, so
    an inventory entry stored under ANY synonym is found by any other."""
    out: dict = {}
    for n in names:
        norm = normalize_name(n)
        out.setdefault(_canon_norm(norm), n)
    return out


def _canon_norm(norm: str) -> str:
    canonical = _ALIAS_REVERSE.get(norm)
    return normalize_name(canonical) if canonical else norm


def _exact_or_alias(norm: str, norm_available: dict, norm_staples: dict,
                    canon_available: dict | None = None,
                    canon_staples: dict | None = None) -> tuple | None:
    if norm in norm_available:
        return norm_available[norm], "exact"
    if norm in norm_staples:
        return norm_staples[norm], "exact"
    if norm not in _ALIAS_REVERSE:
        return None
    # Both sides are reduced to their canonical name, so "green onions" in a
    # recipe finds "scallions" in the inventory and vice versa.
    canonical_norm = _canon_norm(norm)
    for canon_map, norm_map in ((canon_available, norm_available),
                                (canon_staples, norm_staples)):
        if canon_map is None:
            canon_map = _canonical_map(norm_map.values())
        if canonical_norm in canon_map:
            return canon_map[canonical_norm], "alias"
    return None


def canonical_of(name) -> str | None:
    """Canonical ingredient name for an alias (None when not an alias)."""
    norm = normalize_name(name)
    canonical = _ALIAS_REVERSE.get(norm)
    if canonical is None:
        return None
    return normalize_name(canonical)


def match_ingredient(
    name,
    available: list[str],
    staples: list[str],
    *,
    embeddings=None,
    threshold: float = EMBED_MATCH_THRESHOLD,
) -> MatchResult:
    """Match one ingredient name against available inventory + staples."""
    norm = normalize_name(name)
    norm_available = {normalize_name(a): a for a in available}
    norm_staples = {normalize_name(s): s for s in staples}
    hit = _exact_or_alias(norm, norm_available, norm_staples,
                          _canonical_map(available), _canonical_map(staples))
    if hit:
        return MatchResult(True, hit[0], hit[1])
    if embeddings and available:
        vecs = embeddings.embed([name, *available])
        best_name, best_sim = None, 0.0
        for av_name, av_vec in zip(available, vecs[1:]):
            if lexical_conflict(name, av_name):
                continue
            sim = cosine(vecs[0], av_vec)
            if sim > best_sim:
                best_name, best_sim = av_name, sim
        if best_sim >= threshold:
            return MatchResult(True, best_name, "embedding", best_sim)
        return MatchResult(False, None, "embedding", best_sim)
    return MatchResult(False, None, "none")


def match_all(
    queries,
    available: list[str],
    staples: list[str],
    *,
    embeddings=None,
    threshold: float = EMBED_MATCH_THRESHOLD,
) -> list[MatchResult]:
    """Match many ingredient names against inventory + staples.

    Embeddings (when needed) are computed in ONE batched request: all queries
    plus all available names share a single embed call.
    """
    norm_available = {normalize_name(a): a for a in available}
    norm_staples = {normalize_name(s): s for s in staples}
    results: list[MatchResult | None] = []
    unmatched_idx: list[int] = []
    unmatched_names: list[str] = []
    canon_available = _canonical_map(available)
    canon_staples = _canonical_map(staples)
    for q in queries:
        hit = _exact_or_alias(normalize_name(q), norm_available, norm_staples,
                              canon_available, canon_staples)
        if hit:
            results.append(MatchResult(True, hit[0], hit[1]))
        else:
            results.append(None)
            unmatched_idx.append(len(results) - 1)
            unmatched_names.append(q)
    if embeddings and unmatched_names:
        vecs = embeddings.embed([*unmatched_names, *available])
        n_unmatched = len(unmatched_names)
        for pos, i in enumerate(unmatched_idx):
            best_name, best_sim = None, 0.0
            for av_name, av_vec in zip(available, vecs[n_unmatched:]):
                if lexical_conflict(unmatched_names[pos], av_name):
                    continue
                sim = cosine(vecs[pos], av_vec)
                if sim > best_sim:
                    best_name, best_sim = av_name, sim
            if best_sim >= threshold:
                results[i] = MatchResult(True, best_name, "embedding", best_sim)
            else:
                results[i] = MatchResult(False, None, "embedding", best_sim)
    for i, r in enumerate(results):
        if r is None:
            results[i] = MatchResult(False, None, "none")
    return results  # type: ignore[return-value]
