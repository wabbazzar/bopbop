# Media discovery

Typed movie discovery for an existing protected `scripts/media-fetch` workflow.
The pack never requests downloads, cancellation, metadata repair, or imports.
It preserves the wrapper's network protection checks. Wrapper logs and caches
may change during searches.

Install with `bopbop pack install ./packs/media-discovery`. Set
`BOPBOP_MEDIA_WORKSPACE=/absolute/path/to/your/media/workspace` in the installed
BopBop env, then select `media-discovery` in `BOPBOP_CLI_PACKS` or `--packs`.
This pack does not provision the media workflow, credentials, or a VPN.

Tools: `movie_library {}`, `movie_download_status {}`, and
`movie_search {"title":"Lost Eden","limit":3}`. Year is an optional filter,
for example `{"title":"The Matrix","year":1999,"limit":3}`. Search always
passes `--candidates` and `--dry-run`; it does not require or guess a year. No release suitability claim is inferred from results.

Results retain wrapper output and exit status. Output above 12,000 bytes is
explicitly marked truncated; magnet URIs and hexadecimal info hashes are
redacted. Staging names are not verified transfer activity or playback success.
The original result object is available in the terminal result inspector.

`search movies for lost eden` now produces a ready title-only search. Three
results is a declared default. This requires an installed media workflow that
supports yearless search-only calls; the protected wrapper and underlying movie
script were updated together. Downloads and library repair still require an
identified release year. Broad search results may include unrelated releases;
listing a candidate does not identify it as the intended movie.
