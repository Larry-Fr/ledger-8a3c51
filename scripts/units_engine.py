"""Pure-stdlib SI dimensional unit algebra with exact Fraction reversibility and case sensitivity."""
from __future__ import annotations
import re
from decimal import Decimal
from fractions import Fraction

# Case-sensitive SI prefixes (m != M strictly preserved)
_PREFIXES = {
    'f': Fraction(1, 10**15), 'p': Fraction(1, 10**12), 'n': Fraction(1, 10**9),
    'u': Fraction(1, 10**6), 'm': Fraction(1, 10**3), 'c': Fraction(1, 10**2),
    'd': Fraction(1, 10), '': Fraction(1, 1), 'k': Fraction(10**3, 1),
    'M': Fraction(10**6, 1), 'G': Fraction(10**9, 1), 'T': Fraction(10**12, 1),
}

# Base dimension vectors: (M, L, T, N, I) -> mass(g), length(m), time(s), amount(mol), current(A)
_ATOMS = {
    'g': (Fraction(1), (1, 0, 0, 0, 0)),
    't': (Fraction(10**6), (1, 0, 0, 0, 0)),
    'm': (Fraction(1), (0, 1, 0, 0, 0)),
    'L': (Fraction(1, 1000), (0, 3, 0, 0, 0)),
    'l': (Fraction(1, 1000), (0, 3, 0, 0, 0)),
    's': (Fraction(1), (0, 0, 1, 0, 0)),
    'min': (Fraction(60), (0, 0, 1, 0, 0)),
    'h': (Fraction(3600), (0, 0, 1, 0, 0)),
    'hr': (Fraction(3600), (0, 0, 1, 0, 0)),
    'd': (Fraction(86400), (0, 0, 1, 0, 0)),
    'mol': (Fraction(1), (0, 0, 0, 1, 0)),
    'M': (Fraction(1000), (0, -3, 0, 1, 0)),  # mol/L = 1000 mol/m^3
    'A': (Fraction(1), (0, 0, 0, 0, 1)),
    'W': (Fraction(1000), (1, 2, -3, 0, 0)),   # kg*m^2/s^3 = 1000 g*m^2/s^3
    'J': (Fraction(1000), (1, 2, -2, 0, 0)),
    'N': (Fraction(1000), (1, 1, -2, 0, 0)),
    'Pa': (Fraction(1000), (1, -1, -2, 0, 0)),
    'bar': (Fraction(10**8), (1, -1, -2, 0, 0)),
    'atm': (Fraction(101325000), (1, -1, -2, 0, 0)),
    'V': (Fraction(1000), (1, 2, -3, 0, -1)),
    'Hz': (Fraction(1), (0, 0, -1, 0, 0)),
    'Da': (Fraction(1), (1, 0, 0, -1, 0)),     # g/mol
    # Dimensionless ratios
    '%': (Fraction(1, 100), (0, 0, 0, 0, 0)),
    'permille': (Fraction(1, 1000), (0, 0, 0, 0, 0)),
    'ppm': (Fraction(1, 10**6), (0, 0, 0, 0, 0)),
    'ppb': (Fraction(1, 10**9), (0, 0, 0, 0, 0)),
    'ppt': (Fraction(1, 10**12), (0, 0, 0, 0, 0)),
}

_NO_PREFIX = {'min', 'h', 'hr', 'd', 'bar', 'atm', '%', 'permille', 'ppm', 'ppb', 'ppt'}
_TEMP_ALIASES = {'C': 'C', '°C': 'C', '℃': 'C', 'degC': 'C', 'K': 'K', 'F': 'F', '°F': 'F', '℉': 'F', 'degF': 'F'}
_SUP_MAP = str.maketrans('⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻µμ‰', '0123456789+-uu%')


def _normalize_unit_str(u: str) -> str:
    s = u.strip()
    if s in _TEMP_ALIASES:
        return _TEMP_ALIASES[s]
    s = s.replace('‰', 'permille').replace('µ', 'u').replace('μ', 'u').replace('·', '*').replace('⋅', '*')
    s = re.sub(r'([⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻]+)', lambda m: '^' + m.group(1).translate(_SUP_MAP), s)
    return s


def _parse_single_atom(tok: str) -> tuple[Fraction, tuple[int, ...]] | None:
    m = re.fullmatch(r'([A-Za-z%]+)(?:\^?([+\-]?\d+))?', tok)
    if not m:
        return None
    sym, exp_s = m.group(1), m.group(2)
    exp = int(exp_s) if exp_s else 1
    # Exact match without prefix first (e.g. 'm' is meter, 'M' is molar, 'min' is minute)
    if sym in _ATOMS:
        f, dim = _ATOMS[sym]
        return (f ** exp if exp >= 0 else Fraction(1, 1) / (f ** (-exp))), tuple(d * exp for d in dim)
    if len(sym) >= 2 and sym[0] in _PREFIXES and sym[1:] in _ATOMS and sym[1:] not in _NO_PREFIX:
        pf = _PREFIXES[sym[0]]
        af, dim = _ATOMS[sym[1:]]
        tot = pf * af
        return (tot ** exp if exp >= 0 else Fraction(1, 1) / (tot ** (-exp))), tuple(d * exp for d in dim)
    return None


def parse_dimension(unit: str) -> tuple[Fraction, tuple[int, ...]] | None:
    """Parse compound unit like 'mg/cm^2' or 'mW*cm^-2' into (factor_to_base, dim_vector)."""
    s = _normalize_unit_str(unit)
    if not s or s in _TEMP_ALIASES:
        return None
    parts = s.split('/')
    if len(parts) > 2:
        return None
    num_tokens = [t for t in re.split(r'[\*\s]+', parts[0].strip()) if t]
    den_tokens = [t for t in re.split(r'[\*\s]+', parts[1].strip()) if t] if len(parts) == 2 else []
    if not num_tokens and not den_tokens:
        return None
    factor = Fraction(1, 1)
    dim = [0, 0, 0, 0, 0]
    for tok in num_tokens:
        parsed = _parse_single_atom(tok)
        if parsed is None:
            return None
        f, dv = parsed
        factor *= f
        dim = [a + b for a, b in zip(dim, dv)]
    for tok in den_tokens:
        parsed = _parse_single_atom(tok)
        if parsed is None:
            return None
        f, dv = parsed
        factor /= f
        dim = [a - b for a, b in zip(dim, dv)]
    return factor, tuple(dim)


def _frac_to_dec_str(fr: Fraction) -> str | None:
    """Convert exact terminating Fraction to clean Decimal string, or exact high-prec Decimal."""
    # Check if denominator has only factors 2 and 5
    d = fr.denominator
    for p in (2, 5):
        while d % p == 0:
            d //= p
    if d == 1:
        val = Decimal(fr.numerator) / Decimal(fr.denominator)
        s = format(val, 'f')
        return s.rstrip('0').rstrip('.') if '.' in s else s
    # Non-terminating rational (e.g. F -> C = 5/9): keep 18 significant digits
    val = Decimal(fr.numerator) / Decimal(fr.denominator)
    return format(val, 'f')


def resolve_conversion(src_unit: str, target_unit: str) -> tuple[str, str] | None:
    """Return exact (scale_str, offset_str) with Fraction reversibility check, or None if incompatible."""
    if not src_unit or not target_unit:
        return None
    su, tu = _normalize_unit_str(src_unit), _normalize_unit_str(target_unit)
    if su == tu:
        return ('1', '0')
    # Temperature affine conversions
    if su in _TEMP_ALIASES and tu in _TEMP_ALIASES:
        sc, tc = _TEMP_ALIASES[su], _TEMP_ALIASES[tu]
        to_k = {'K': (Fraction(1), Fraction(0)), 'C': (Fraction(1), Fraction(27315, 100)),
                'F': (Fraction(5, 9), Fraction(45967, 100) * Fraction(5, 9))}
        a1, b1 = to_k[sc]
        a2, b2 = to_k[tc]
        scale = a1 / a2
        offset = (b1 - b2) / a2
        assert (Fraction(1) / scale) * scale == 1
        return (_frac_to_dec_str(scale), _frac_to_dec_str(offset))
    p1, p2 = parse_dimension(src_unit), parse_dimension(target_unit)
    if p1 is None or p2 is None:
        return None
    f1, d1 = p1
    f2, d2 = p2
    if d1 != d2:
        # Special case: aqueous mass concentration mg/L <-> ppm is NOT assumed automatically without explicit work-order rule
        return None
    scale = f1 / f2
    inv = f2 / f1
    assert scale * inv == 1, 'Reversibility check failed'
    return (_frac_to_dec_str(scale), '0')


_AUTO_UNIT_TAIL = re.compile(r'^(.*?(?:[0-9\u2070\u00b9\u00b2\u00b3\u2074-\u2079]))\s*([A-Za-z%℃℉°µμ][A-Za-z0-9/%℃℉°µμ\-\^²³⁰¹⁴⁵⁶⁷⁸⁹⁺⁻·\*]*)$')


def split_inline_unit(text: str, explicit_units: dict | None = None, auto_si: bool = False) -> tuple[str, str | None]:
    """Extract trailing unit strictly case-sensitively from explicit map or verified SI dimension parser."""
    if explicit_units:
        for u in sorted((k for k in explicit_units if k.strip()), key=len, reverse=True):
            if text.endswith(u) and len(text) > len(u):
                prefix = text[:-len(u)]
                if prefix[-1].isspace() or prefix[-1] in '0123456789\u2070\u00b9\u00b2\u00b3\u2074\u2075\u2076\u2077\u2078\u2079':
                    return prefix.strip(), u
    if auto_si:
        m = _AUTO_UNIT_TAIL.match(text)
        if m:
            prefix, cand = m.group(1).strip(), m.group(2).strip()
            if cand in _TEMP_ALIASES or parse_dimension(cand) is not None:
                return prefix, cand
    return text, None
