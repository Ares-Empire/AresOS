"""The native search's model (package 366): the query, its ranked hits, the framed row and the hint.

It finds exactly as the laptop home's typing line does (LAPTOP-HOME.md 2.2), through the same finder: the seven kinds
of hits, My apps first within a kind, then by name. Standard library only and no GTK; aresos-home imports it, the old
laptop home never does. The painter draws what the model hands over and decides nothing.
"""

from dataclasses import dataclass

from .finder import catalogue_index, score, search, squeeze

MAX_QUERY = 128
MAX_ROWS = 8
OFFLINE = 'Opening is back in a moment'
EMPTY = 'Type a name to find an app'
NOTHING = 'Nothing with that name'
CLOSE = ('close', None)
# Key names as Gdk.keyval_name gives them. Text never comes through key(): the input method's committed text goes to
# add_text, so dead keys, compose and other layouts type right.
ENTER_KEYS = frozenset({'Return', 'KP_Enter', 'ISO_Enter'})
UP_KEYS = frozenset({'Up', 'KP_Up'})
DOWN_KEYS = frozenset({'Down', 'KP_Down'})
STYLE_WORDS = ('home', 'style', 'world', 'minecraft', 'picture')
START_LABELS = {'picture': 'Home style: Minecraft world', 'closed': 'Start the Minecraft world',
                'memory': 'Start the Minecraft world anyway'}


@dataclass(frozen=True)
class WorldAction:
    name: str
    value: str
    start_id: int | None = None
    anyway: bool = False

    def score(self, query):
        keywords = STYLE_WORDS if self.value == 'picture' else STYLE_WORDS[:-1]
        return score({'name': self.name, 'keywords': keywords}, query)


def printable(text):
    """The text without C0 and C1 controls, DEL or lone surrogates: none of them can be typed into a name."""
    return ''.join(c for c in text if not (ord(c) < 0x20 or 0x7f <= ord(c) < 0xa0 or 0xd800 <= ord(c) < 0xe000))


class Search:
    """One search's state. set_catalogue takes HomeView's complete pair; reset clears the query when the search opens.

    After every change these attributes are current:
    - query: what was typed, at most MAX_QUERY characters, a leading slash ignored (as the typing line);
    - ranked: the ids of every hit in order, or None while nothing is typed or there is no catalogue;
    - rows: up to MAX_ROWS dicts {'id', 'name', 'framed'}, best first;
    - framed: the framed row's id (the best hit until Up or Down moves the frame), or None;
    - hint: 'Enter opens <name>', NOTHING, EMPTY, or OFFLINE while there is no catalogue.
    """

    def __init__(self):
        self.by_id = None
        self.query = ''
        self.moved = None
        self.ranked = None
        self.rows = []
        self.framed = None
        self.hint = OFFLINE
        self.start = self.picture = None
        self.frame_actions = True

    def set_catalogue(self, catalogue):
        """HomeView's pair (programs, houses), or None while there is none. The home's houses are My apps: marked
        mine before catalogue_index, as the typing line marks them (town.py's build_scene)."""
        if catalogue is None:
            self.by_id = None
        else:
            programs, houses = catalogue
            self.by_id = catalogue_index(programs, [dict(house, mine=True) for house in houses])
        self.update()

    def reset(self):
        self.query, self.moved = '', None
        self.frame_actions = True
        self.update()

    def set_world(self, state, *, wake=False):
        style = state.get('style') if state is not None else None
        start = state.get('start') if style in ('picture', 'minecraft') else None
        start_id = state.get('start_id') if isinstance(start, str) and start in START_LABELS else None
        action = None
        if (type(start_id) is int and start_id > 0 and (start != 'memory' or wake)
                and (style == 'picture') == (start == 'picture')):
            action = WorldAction(START_LABELS[start], 'minecraft', start_id, start == 'memory')
        picture = WorldAction('Home style: Picture', 'picture') if style == 'minecraft' else None
        if self.query and (self.start, self.picture) != (action, picture):
            self.frame_actions = False
        self.start, self.picture = action, picture
        self.update()

    def action(self, target):
        if any(row['id'] == target for row in self.rows):
            return ('world' if isinstance(target, WorldAction) else 'open', target)
        return None

    def add_text(self, text):
        """Committed text appends to the query."""
        if typed := printable(text):
            self.set_query(self.query + typed)

    def key(self, name):
        """One key by its Gdk name. Returns ('open', app_id) for Enter on a framed hit, CLOSE for Escape, else None
        (Enter with no hit does nothing)."""
        if name == 'Escape':
            return CLOSE
        if name in ENTER_KEYS:
            return self.action(self.framed)
        if name == 'BackSpace':
            if self.query:
                self.set_query(self.query[:-1])
        elif name in UP_KEYS or name in DOWN_KEYS:
            shown = [row['id'] for row in self.rows]
            if shown:
                if self.framed is None and name in UP_KEYS:
                    return None
                index = shown.index(self.framed) + (-1 if name in UP_KEYS else 1) if self.framed is not None else 0
                self.moved = shown[min(max(index, 0), len(shown) - 1)]
                self.update()
        return None

    def toast(self, app_id, result):
        """The toast line for an open's result, or None when it worked (a window brought back included). Failures show
        the helper's words, as the typing line did."""
        if result.get('state') != 'failed':
            return None
        message = result.get('message')
        if message == OFFLINE:
            return OFFLINE
        name = (self.by_id or {}).get(app_id, {}).get('name', app_id)
        return f"Couldn't open {name}: {message}"

    def set_query(self, text):
        self.query = text.removeprefix('/')[:MAX_QUERY]
        self.moved = None
        self.frame_actions = True
        self.update()

    def update(self):
        self.ranked = None if self.by_id is None else search(self.by_id, self.query)
        actions = []
        if self.by_id is not None:
            if not self.query:
                actions = [self.start] if self.start is not None else []
            elif needle := squeeze(self.query):
                matches = [(action.score(needle), action) for action in (self.start, self.picture) if action]
                actions = [action for hit, action in sorted(matches, key=lambda match: -match[0]) if hit]
        shown = (self.ranked or [])[:MAX_ROWS - len(actions)] + actions
        if self.moved not in shown:
            self.moved = None
        first = shown[0] if shown else None
        if isinstance(first, WorldAction) and (not self.query or not self.frame_actions):
            first = None
        self.framed = self.moved or first
        self.rows = [dict(id=target, name=target.name if isinstance(target, WorldAction) else self.by_id[target]['name'],
                          framed=target == self.framed) for target in shown]
        if self.by_id is None:
            self.hint = OFFLINE
        elif isinstance(self.framed, WorldAction):
            self.hint = f'Enter selects {self.framed.name}'
        elif self.framed is not None:
            self.hint = f'Enter opens {self.by_id[self.framed]["name"]}'
        elif actions:
            self.hint = 'Press Down to select'
        else:
            self.hint = NOTHING if self.query else EMPTY
