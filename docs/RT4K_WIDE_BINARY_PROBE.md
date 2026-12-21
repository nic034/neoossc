# RetroTINK-4K Wide Tolerance binary probe

## Question and scope

Locate the code for **Wide Tolerance** or its predecessor **Slow Lock** in
the latest public RetroTINK-4K update (1.99.30), using the releases around
the documented introduction and field-detection change as comparisons.
This is a read-only format and byte-level investigation. It does not execute
the updater, decode the Cyclone V configuration, or recover C/HDL source.

## Reproducible evidence

The official [experimental release notes](https://retrotink-llc.github.io/firmware/4k-experimental.html)
say that 1.0.8 replaces Slow Lock with Wide Tolerance, that 1.0.9 shuts the
mode down when unused, and that 1.9.9.6 tweaks its field detection. The
archives 1.0.6, 1.0.8, 1.0.9, 1.9.9.5, 1.9.9.6 and 1.99.30 were downloaded
from the release links and matched their published SHA-256 values. The
1.99.30 ZIP SHA-256 is
`27598f08fdaba9cd871aa45b2a1b9fbfb8ff1d86a010e2cb0801b79f9be0be60`,
the same value recorded for Nicolas's earlier supplied archive in
[the package analysis](RT4K_199300_ANALYSIS.md).

The [probe script](../tools/probe_rt4k_sync_binary.py) checks each ZIP member
without launching or extracting it. It reports member hashes, the update
header, payload entropy, literal sync-related terms, ELF signatures and
complete zlib streams. It does **not** infer a code location from a byte
pattern alone. Run it with the six local official ZIP paths:

```sh
python3 tools/probe_rt4k_sync_binary.py /path/to/rt4k_106.zip \
  /path/to/rt4k_108.zip /path/to/rt4k_109.zip \
  /path/to/rt4k_1995.zip /path/to/rt4k_1996.zip \
  /path/to/rt4k_199300.zip --output /tmp/rt4k-wide-probe.json
```

| Version | `rt4kup.bin` bytes | Entropy after offset `0x100` | Sync terms in updater | Complete zlib streams |
| --- | ---: | ---: | ---: | ---: |
| 1.0.6 | 760,352 | 7.999812 | 0 | 0 |
| 1.0.8 | 761,888 | 7.999713 | 0 | 0 |
| 1.0.9 | 762,400 | 7.999730 | 0 | 0 |
| 1.9.9.5 | 893,984 | 7.999770 | 0 | 0 |
| 1.9.9.6 | 898,080 | 7.999784 | 0 | 0 |
| 1.99.30 | 924,688 | 7.999775 | 0 | 0 |

The latest updater begins with `RT4K Pro FW Image` and `1.99.30` at offset
`0x40`. After the header, no ELF header, full zlib stream, or literal
`wide`, `tolerance`, `slow lock`, `sync`, `field` or `neo geo` was found.
The very high entropy is compatible with compression or encryption; it does
not distinguish them. Its random-looking contents cannot be treated as
disassembled code. All three 1.99.30 `.rbf` members were identified as
FPGA configuration files and contain no literal sync term. The older
versions' `.rbf` members likewise have no such term.

Between 1.9.9.5 and 1.9.9.6, both the updater size and Pro FPGA bitstream
size changed, but the release also includes unrelated mask, scanline and
threshold changes. A raw binary difference therefore cannot isolate the
field-detection logic. Between 1.0.6 and 1.0.8, both artifacts changed,
also without a uniquely attributable Wide Tolerance region.

## Finding

**No Wide Tolerance or Slow Lock function was located in executable code or
FPGA logic.** Confidence is high for the absence of a readable symbol or
directly extractable program in these update containers; confidence is low
about the internal algorithm because the update payload format and the
relevant FPGA nets remain unresolved. The earlier [Cyclone V analysis](RT4K_199300_ANALYSIS.md)
decoded some configuration structure but did not map any net to this mode.
NeoOSSC's filtered 264-line detector is an independently developed behavior
match, not a port or a proven equivalent implementation.

For AES top-of-picture distortion, the next useful evidence is a capture of
raw H/V edges and the TVP7002 output at startup and during the first active
lines on the affected 24 MHz console. Without those observations, tuning the
analog PLL or shifting the capture origin would be guesswork.
