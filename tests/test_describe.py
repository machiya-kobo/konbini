"""A card's description is note text rendered as data: Markdown through vaultkit's sanitizer. vaultkit 0.29 keeps a class
attribute only when every class is on its allow-list (language-* from fenced code is: board.js draws ```mermaid blocks
from `code.language-mermaid`), and loads remote images by default (Konbini calls sanitize.clean directly)."""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
os.environ.setdefault("KANBAN_REPO", tempfile.mkdtemp())
import modern

html = modern.describe("A line.\n\n```mermaid\ngraph TD\n  A-->B\n```\n\n```python\nprint(1)\n```\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n"
                       "<p class=\"evil\" onclick=\"x()\">y</p> ![pic](https://example.com/p.png)\n")
assert '<code class="language-mermaid">' in html and '<code class="language-python">' in html, html
assert "<table>" in html and "<td>1</td>" in html, html
assert 'class="evil"' not in html and "onclick" not in html, html           # a class that isn't allowed goes, with the handler
assert 'src="https://example.com/p.png"' in html, html                      # remote images keep loading here (the default)
# text that takes too much work to render is shown as it was written, escaped, on the card page and in the kit, and soon
import time
from kit import Kits
deep = "<b onclick=x>\n" + "~~~a\n" * 20000 + "end"            # too much for every Python-Markdown from 3.11 on
start = time.time()
for shown in (modern.describe(deep), Kits.html(None, deep)):
    assert shown.startswith("<pre>&lt;b onclick=x&gt;\n~~~a\n~~~a\n") and shown.endswith("end</pre>") and "<b" not in shown, shown[:200]
assert time.time() - start < 20, time.time() - start
print("describe tests: all passed")
