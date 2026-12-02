---
name: Streamlit multipage component registration
description: Component declarations need importable namespaces and distinct source identities for cloned modules.
---

Keep custom iframe component declarations in imported Python modules when using
Streamlit's multipage navigation.

**Why:** A page script's execution namespace may not be registered in Python's
module table. Streamlit inspects the declaration's caller and can raise
`RuntimeError: module is None` when the same declaration worked as the entry script.

**How to apply:** Put the declaration in an imported helper and call that helper
from the page. Verify the actual page route, not only the default landing page.

Private source clones must also have distinct module and compiled-frame
filenames, not just distinct Python module names. Preserve original filesystem
resource paths separately from runtime introspection identity.

**Why:** Streamlit uses Python caller inspection, whose filename-based module
cache can mistake SOXL for its TQQQ clone when both share the same source
filename. One page can then overwrite the other's component registration even
when their state and calculations are isolated.

**How to apply:** Test original-first and clone-first import orders. Verify a
drawn line survives page navigation and never appears on the other instrument.
