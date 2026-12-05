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
`movie_search {"title":"The Matrix","year":1999,"limit":3}`. Search always
passes `--candidates` and `--dry-run`; release year must be explicitly supplied
in suggestion requests. No release suitability claim is inferred from results.

Results retain wrapper output and exit status. Output above 12,000 bytes is
explicitly marked truncated; magnet URIs and hexadecimal info hashes are
redacted. Staging names are not verified transfer activity or playback success.
The original result object is available in the terminal result inspector.
