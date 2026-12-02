"""Pure lookalike domain permutation generator (F09).

Replicates a bounded subset of dnstwist techniques:
- omission
- transposition
- insertion
- homoglyph (IDN/punycode via idna UTS #46)
- bitsquatting
- tld_swap
"""

from __future__ import annotations

from dataclasses import dataclass

import idna

MAX_PERMUTATIONS = 300

# Common visual confusables (Latin -> Cyrillic/Greek/Latin lookalikes)
_HOMOGLYPHS: dict[str, tuple[str, ...]] = {
    "a": ("\u0430",),  # Cyrillic small a
    "c": ("\u0441",),  # Cyrillic small es
    "e": ("\u0435",),  # Cyrillic small ie
    "i": ("\u0456", "1", "l"),  # Cyrillic small dotted i, 1, l
    "l": ("1", "i"),
    "o": ("\u043e", "0"),  # Cyrillic small o, 0
    "p": ("\u0440",),  # Cyrillic small er
    "s": ("\u0455",),  # Cyrillic small dze
    "x": ("\u0445",),  # Cyrillic small ha
    "y": ("\u0443",),  # Cyrillic small u
    "m": ("rn",),
    "w": ("vv",),
}

# QWERTY adjacent keys for insertion
_KEYBOARD_NEIGHBORS: dict[str, str] = {
    "a": "qwsz",
    "b": "vghn",
    "c": "xdfv",
    "d": "erfcxs",
    "e": "wsdr",
    "f": "rtgvcd",
    "g": "tyhbvf",
    "h": "yujnbg",
    "i": "ujko",
    "j": "uikmnh",
    "k": "iolmj",
    "l": "opk",
    "m": "njk",
    "n": "bhjm",
    "o": "iklp",
    "p": "ol",
    "q": "wa",
    "r": "edft",
    "s": "wedxza",
    "t": "rfgy",
    "u": "yhji",
    "v": "cfgb",
    "w": "qase",
    "x": "zsdc",
    "y": "tghu",
    "z": "asx",
}

_SWAP_TLDS: tuple[str, ...] = (
    "com",
    "es",
    "net",
    "org",
    "eu",
    "co",
    "io",
    "info",
    "biz",
    "online",
    "site",
    "app",
)

_VALID_LABEL_CHARS = frozenset("abcdefghijklmnopqrstuvwxyz0123456789-")


@dataclass(frozen=True, slots=True)
class LookalikeCandidate:
    """A generated lookalike domain candidate with its permutation technique."""

    domain: str
    technique: str


def normalize_domain(domain: str) -> str:
    """Normalize a domain to lowercase ASCII punycode without trailing dot."""
    cleaned = domain.strip().rstrip(".").lower()
    if not cleaned:
        return ""
    try:
        return idna.encode(cleaned, uts46=True).decode("ascii")
    except idna.IDNAError:
        return cleaned


def _split_domain(domain: str) -> tuple[str, str] | None:
    """Split a normalized domain into (sld, tld). Returns None if invalid."""
    parts = domain.split(".")
    if len(parts) < 2 or not parts[0] or not parts[-1]:
        return None
    # Keep last label as TLD; join remaining as SLD (handles simple domains cleanly)
    return ".".join(parts[:-1]), parts[-1]


def _encode_candidate(sld: str, tld: str) -> str | None:
    """Validate and punycode-encode a candidate domain."""
    if not sld or sld.startswith("-") or sld.endswith("-"):
        return None
    raw = f"{sld}.{tld}"
    try:
        encoded = idna.encode(raw, uts46=True).decode("ascii")
    except idna.IDNAError:
        return None
    if len(encoded) > 253:
        return None
    return encoded


def _omissions(sld: str, tld: str) -> list[LookalikeCandidate]:
    out: list[LookalikeCandidate] = []
    if len(sld) <= 2:
        return out
    for i in range(len(sld)):
        candidate = _encode_candidate(sld[:i] + sld[i + 1 :], tld)
        if candidate:
            out.append(LookalikeCandidate(domain=candidate, technique="omission"))
    return out


def _transpositions(sld: str, tld: str) -> list[LookalikeCandidate]:
    out: list[LookalikeCandidate] = []
    for i in range(len(sld) - 1):
        if sld[i] == sld[i + 1]:
            continue
        swapped = sld[:i] + sld[i + 1] + sld[i] + sld[i + 2 :]
        candidate = _encode_candidate(swapped, tld)
        if candidate:
            out.append(LookalikeCandidate(domain=candidate, technique="transposition"))
    return out


def _tld_swaps(sld: str, tld: str) -> list[LookalikeCandidate]:
    out: list[LookalikeCandidate] = []
    for alt_tld in _SWAP_TLDS:
        if alt_tld == tld:
            continue
        candidate = _encode_candidate(sld, alt_tld)
        if candidate:
            out.append(LookalikeCandidate(domain=candidate, technique="tld_swap"))
    return out


def _homoglyphs(sld: str, tld: str) -> list[LookalikeCandidate]:
    out: list[LookalikeCandidate] = []
    for i, ch in enumerate(sld):
        replacements = _HOMOGLYPHS.get(ch)
        if not replacements:
            continue
        for rep in replacements:
            mutated = sld[:i] + rep + sld[i + 1 :]
            candidate = _encode_candidate(mutated, tld)
            if candidate:
                out.append(LookalikeCandidate(domain=candidate, technique="homoglyph"))
    return out


def _bitsquatting(sld: str, tld: str) -> list[LookalikeCandidate]:
    out: list[LookalikeCandidate] = []
    masks = (1, 2, 4, 8, 16, 32, 64, 128)
    for i, ch in enumerate(sld):
        code = ord(ch)
        for mask in masks:
            flipped = chr(code ^ mask)
            if flipped in _VALID_LABEL_CHARS and flipped != ch:
                mutated = sld[:i] + flipped + sld[i + 1 :]
                candidate = _encode_candidate(mutated, tld)
                if candidate:
                    out.append(
                        LookalikeCandidate(domain=candidate, technique="bitsquatting")
                    )
    return out


def _insertions(sld: str, tld: str) -> list[LookalikeCandidate]:
    out: list[LookalikeCandidate] = []
    for i, ch in enumerate(sld):
        # Double character
        doubled = sld[:i] + ch + ch + sld[i + 1 :]
        candidate = _encode_candidate(doubled, tld)
        if candidate:
            out.append(LookalikeCandidate(domain=candidate, technique="insertion"))
        # Keyboard neighbor insertion (bounded to first 2 neighbors)
        for neighbor in _KEYBOARD_NEIGHBORS.get(ch, "")[:2]:
            mutated = sld[:i] + ch + neighbor + sld[i + 1 :]
            candidate = _encode_candidate(mutated, tld)
            if candidate:
                out.append(LookalikeCandidate(domain=candidate, technique="insertion"))
    return out


def generate_lookalikes(
    domain: str,
    *,
    limit: int = MAX_PERMUTATIONS,
) -> list[LookalikeCandidate]:
    """Generate up to `limit` unique lookalike candidates for `domain`.

    The original normalized domain is always excluded.
    """
    normalized = normalize_domain(domain)
    split = _split_domain(normalized)
    if split is None:
        return []
    sld, tld = split

    # Interleave techniques so every technique is represented even under `limit`.
    buckets = [
        _tld_swaps(sld, tld),
        _omissions(sld, tld),
        _transpositions(sld, tld),
        _homoglyphs(sld, tld),
        _bitsquatting(sld, tld),
        _insertions(sld, tld),
    ]

    seen: set[str] = {normalized}
    result: list[LookalikeCandidate] = []
    max_len = max((len(b) for b in buckets), default=0)

    for idx in range(max_len):
        for bucket in buckets:
            if idx >= len(bucket):
                continue
            cand = bucket[idx]
            if cand.domain in seen:
                continue
            seen.add(cand.domain)
            result.append(cand)
            if len(result) >= limit:
                return result

    return result


def is_lookalike_of(candidate_domain: str, base_domain: str) -> bool:
    """Return True if candidate_domain is a generated lookalike of base_domain."""
    norm_cand = normalize_domain(candidate_domain)
    norm_base = normalize_domain(base_domain)
    if not norm_cand or not norm_base or norm_cand == norm_base:
        return False
    return any(c.domain == norm_cand for c in generate_lookalikes(norm_base))
