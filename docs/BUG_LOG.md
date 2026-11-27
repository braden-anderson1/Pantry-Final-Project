# Bug Log

Format: Bug (as observed) | How it was found | Fix (as applied)

| Bug | How found | Fix |
|-----|-----------|-----|
| Config header regex read `API Key: foo-9001`-style values as new section headers | Milestone 1 unit tests; key values ending in dash+4 digits got swallowed | Header pattern now excludes colons (`[^:]+?`); headers checked before field lines (M1) |
| http_request used `requests.request()` so tests patching `requests.post/get` couldn't intercept | Milestone 2 mocked tests failed on real-network attempts | Transport dispatches to `requests.post`/`requests.get` directly (M2) |
| Kroger `products()` re-resolved the store location on every call, doubling API traffic | Milestone 2 test recorded unexpected extra call | Callers pass an explicit `location_id`; `nearest_location()` result is cached 30 days (M2) |
| Alias-table entries written as bare strings iterated character-by-character ("basmati" -> "b"...) | M4 regression check found non-tuple values after aliases like scallions were missed | `_RAW_ALIASES` normalized to tuples at module load; regression check added (M4) |
| Shallow `dict(RECIPE)` copies in tests shared the ingredients list, so one test's appends poisoned later tests | M4 suite failed in unrelated tests with phantom "dragonfruit" | Tests deep-copy the recipe fixture (M4) |

