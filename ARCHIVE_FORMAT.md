# WUAR1 daily archive format

A `.wuar.gz` file is a gzip stream with the following decompressed bytes. All integers are little-endian. JSON is UTF-8, with sorted object keys, no extra whitespace, no NaN, and non-ASCII characters encoded directly. The encoder and decoder are in `scripts/monthly.py` (Python standard library only).

- Magic: ASCII `WUAR`, byte `0x01`, newline `0x0a`.
- Metadata frame: ASCII `M`, unsigned 32-bit JSON byte length, JSON object. The object contains all observation fields except `status` and `players`. Append to a zero-based metadata dictionary.
- Batch frame: ASCII `B`, unsigned 32-bit JSON byte length, JSON object containing all original batch fields except `observations`, unsigned 32-bit row count, followed by that many nine-byte records.
- Each record: unsigned 32-bit metadata dictionary index, unsigned 8-bit status (`0` online, `1` offline, `2` unknown), signed 32-bit player count (`-1` null; 0–65535 valid). Reconstruct each observation from the dictionary object and these two fields. Preserve the recorded row order.
- End marker: ASCII `E`. No trailing decompressed bytes.

Each companion day manifest lists SHA-256 of the compressed file, canonical logical SHA-256 (one canonical decoded JSON batch plus newline at a time), batch count, observation count, server UUIDs, first and last timestamps, byte count, format version, filename and release tag. The monthly manifest indexes every daily asset and its companion manifest. `SHA256SUMS.txt` lists all monthly assets except itself.

Missing measurements are not added by the encoder. The format preserves unknown fields, null values, non-ASCII metadata, row order and per-batch timestamps. It is lossless at the parsed JSON data level, not the original whitespace/key-order byte level. No game client or third-party library is needed to decode it.

### Optional collection provenance (1.1.2+)

New batch headers contain `collection`, with a `trigger` of `scheduled`, `manual`, `local`, or `other`, and optional numeric-string `run_id` and `run_attempt`. The WUAR1 codec preserves the entire batch header losslessly. Older records lack this field; their trigger is unknown. No legacy data is rewritten. The public index includes a bounded seven-day collection view.
