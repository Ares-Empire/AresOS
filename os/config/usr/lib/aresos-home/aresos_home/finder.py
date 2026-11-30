"""The hub's finder ranking and row widths."""

import re
import unicodedata


def row_columns(name_width, kind_width, room):
    """53c's finder row is a flex line: when its name and kind do not fit, both shrink in proportion to their widths
    and are ellipsized there."""
    if name_width + kind_width <= room:
        return name_width, kind_width
    share = max(0, room) / (name_width + kind_width)
    return name_width * share, kind_width * share


def squeeze(text):
    return ''.join(c for c in text.casefold() if unicodedata.category(c)[0] in 'LN')


def word_starts(text, needle):
    if not text:
        return False
    words = re.split(r'[^\w]+|_+', text.casefold())
    return any(word.startswith(needle) for word in words if word)


def score(app, needle):
    # The order follows the seven kinds of hits in the Apps screen.
    short = squeeze(app['short']) if app.get('short') else None
    name = squeeze(app['name'])
    if short == needle:
        return 7
    if short is not None and short.startswith(needle):
        return 6
    if name.startswith(needle):
        return 5
    if word_starts(app['name'], needle):
        return 4
    if needle in name:
        return 3
    if word_starts(app.get('generic_name'), needle):
        return 2
    if any(squeeze(word).startswith(needle) for word in app.get('keywords') or () if isinstance(word, str)):
        return 1
    return 0


def number_weight(digits):
    """A number's primary weight from its digit values: fewer significant digits first, then the digits themselves.
    The same order as by value, without int(), which refuses runs past 4,300 digits."""
    significant = ''.join(str(unicodedata.digit(digit)) for digit in digits).lstrip('0')
    return (1, len(significant), significant)


def natural(name):
    """localeCompare('en', {numeric: true}) closely enough for ties: first by base letters, with runs of decimal
    digits by value and spaces, punctuation and symbols before digits before letters; then accents; then case, lower
    first; then the name itself. Only decimal digits (Unicode Nd) are numbers, as in ICU: '²' is a symbol.

    Case folding can turn one character into several ('ß' into 'ss', 'ﬁ' into 'fi', 'İ' into 'i' and a combining
    dot), so each folded letter is weighed on its own and keeps its character's case, and a folded accent joins the
    accents: 'Strasse', 'Straße', 'STRASSE', as ICU orders them."""
    primary, accents, case = [], [], []
    for part in re.split(r'(\d+)', unicodedata.normalize('NFD', name)):
        if not part:
            continue
        if part.isdecimal():
            primary.append(number_weight(part))
            continue
        for character in part:
            upper = 0 if character == character.lower() else 1
            for folded in unicodedata.normalize('NFD', character.casefold()):
                if unicodedata.combining(folded):
                    if accents:
                        accents[-1] += folded
                    continue
                accents.append('')
                case.append(upper)
                if unicodedata.digit(folded, None) is not None:
                    primary.append(number_weight(folded))   # '²' weighs as a 2, never as part of a number run
                else:
                    primary.append((2, 0, folded) if folded.isalnum() else (0, 0, folded))
    return primary, accents, case, name


def search(by_id, query):
    """The ranked ids for a query, or None while nothing is typed."""
    if not query:
        return None
    needle = squeeze(query)
    if not needle:
        return []
    ranked = [(score(app, needle), app) for app in by_id.values()]
    ranked = [(hit, app) for hit, app in ranked if hit]
    ranked.sort(key=lambda item: (-item[0], -bool(item[1].get('mine')), natural(item[1]['name'])))
    return [app['id'] for _, app in ranked]


def catalogue_index(programs, houses):
    by_id = {app['id']: dict(app) for app in programs}
    for app in houses:
        by_id[app['id']] = {**by_id.get(app['id'], {}), **app}
    return by_id
