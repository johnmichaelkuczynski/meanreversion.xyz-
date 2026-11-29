"""Keep the cloned page's drawings, widgets, jobs, and results separate."""
from collections.abc import MutableMapping

import streamlit as st

PREFIX = "tqqq_workspace::"


def widget_key(value):
    if value is None:
        return None
    text = str(value)
    return text if text.startswith(PREFIX) else PREFIX + text


class InstrumentState(MutableMapping):
    def __init__(self, backing=None):
        object.__setattr__(self, "_backing", backing)

    @property
    def backing(self):
        return st.session_state if self._backing is None else self._backing

    def __getitem__(self, key):
        return self.backing[widget_key(key)]

    def __setitem__(self, key, value):
        self.backing[widget_key(key)] = value

    def __delitem__(self, key):
        del self.backing[widget_key(key)]

    def __iter__(self):
        return (key[len(PREFIX):] for key in self.backing if key.startswith(PREFIX))

    def __len__(self):
        return sum(1 for _ in self)

    def to_dict(self):
        return dict(self)

    def __getattr__(self, key):
        try:
            return self[key]
        except KeyError:
            raise AttributeError(key) from None

    def __setattr__(self, key, value):
        self[key] = value


session_state = InstrumentState()
