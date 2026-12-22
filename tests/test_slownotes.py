"""One note full of brackets that close nothing doesn't keep the calendar, the Now page or the writing kit waiting: the board's
patterns for links, embeds and images read a text once. An ordinary link, embed or image is found as before."""
import os, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
os.environ.setdefault("KANBAN_REPO", tempfile.mkdtemp())
import kit, timeline

assert timeline.clean("a [[Note]] b [[Folder/Other|the other]] c [[Note#Part]] d [[X#P|x]]") == "a Note b the other c Note d x"
assert kit.unwiki("[[A b]] and [[C|see]]") == "A b and see"
assert kit.EMBED_RE.findall("![[a.png]] ![[b c.jpg|300]] ![[d.webp|]]") == [("a.png", ""), ("b c.jpg", "300"), ("d.webp", "")]
assert kit.MDIMG_RE.findall('![alt](x.png) ![](https://e.example/y.png "title")') == [("alt", "x.png"), ("", "https://e.example/y.png")]
assert kit.MDLINK_RE.findall("[one](https://e.example/a) ![no](https://e.example/b) [two](https://e.example/c?d=(e)") == \
    [("one", "https://e.example/a"), ("two", "https://e.example/c?d=(e")]

start = time.time()
for text in ("[" * 20000, "[[" * 10000, "[[a" * 20000, "[[a|" * 10000, "![[a" * 10000, "![" * 10000, "![a](b" * 10000, "[a](https://b" * 10000):
    timeline.clean(text)
    for pattern in (kit.EMBED_RE, kit.MDIMG_RE, kit.MDLINK_RE):
        pattern.findall(text)
    assert time.time() - start < 20, (text[:12], time.time() - start)
print("slow note tests: all passed")
