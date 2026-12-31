"""A small, escaping markdown renderer for the overwatch state files.

Covers what those files use: headings, paragraphs, bullet and numbered lists (nested by
indent), pipe tables, fenced code, inline code, bold, italics and links. Everything is
HTML-escaped first; nothing in a state file can inject markup.
"""

import html
import re

_INLINE_CODE = re.compile(r"`([^`]+)`")
_BOLD = re.compile(r"\*\*([^*]+)\*\*")
_ITALIC = re.compile(r"(?<![\w*])\*([^*\s][^*]*)\*(?![\w*])")
_LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
_LIST = re.compile(r"^(\s*)([-*]|\d+\.)\s+(.*)$")
_TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")


def inline(text):
    codes = []

    def keep(m):
        codes.append("<code>{}</code>".format(html.escape(m.group(1))))
        return "\x00{}\x00".format(len(codes) - 1)

    s = _INLINE_CODE.sub(keep, text)
    s = html.escape(s, quote=False)
    s = _BOLD.sub(r"<strong>\1</strong>", s)
    s = _ITALIC.sub(r"<em>\1</em>", s)

    def link(m):
        url = html.unescape(m.group(2))
        if not re.match(r"^(https?://|/|#)", url):
            return m.group(0)
        return '<a href="{}">{}</a>'.format(html.escape(url), m.group(1))

    s = _LINK.sub(link, s)
    return re.sub("\x00(\\d+)\x00", lambda m: codes[int(m.group(1))], s)


def _cells(line):
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [c.strip() for c in s.split("|")]


def render(text):
    lines = text.split("\n")
    out, para, i = [], [], 0

    def flush():
        if para:
            out.append("<p>{}</p>".format(" ".join(inline(p) for p in para)))
            para.clear()

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if stripped.startswith("```"):
            flush()
            j = i + 1
            while j < len(lines) and not lines[j].strip().startswith("```"):
                j += 1
            out.append("<pre><code>{}</code></pre>".format(html.escape("\n".join(lines[i + 1:j]))))
            i = j + 1
            continue
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m:
            flush()
            n = len(m.group(1))
            out.append("<h{0}>{1}</h{0}>".format(n, inline(m.group(2))))
            i += 1
            continue
        if stripped.startswith("|") and i + 1 < len(lines) and _TABLE_SEP.match(lines[i + 1]):
            flush()
            head = _cells(line)
            rows = []
            j = i + 2
            while j < len(lines) and lines[j].strip().startswith("|"):
                rows.append(_cells(lines[j]))
                j += 1
            out.append(table_html(head, rows))
            i = j
            continue
        if _LIST.match(line):
            flush()
            i = _render_list(lines, i, out)
            continue
        if not stripped:
            flush()
        else:
            para.append(stripped)
        i += 1
    flush()
    return "\n".join(out)


def _render_list(lines, i, out):
    """Render consecutive list lines starting at i; nesting follows indentation."""
    stack = []  # (indent, tag)
    while i < len(lines):
        m = _LIST.match(lines[i])
        if not m:
            # A continuation line indented under the current item joins it.
            if stack and lines[i].startswith(" ") and lines[i].strip():
                out[-1] = out[-1][:-5] + " " + inline(lines[i].strip()) + "</li>"
                i += 1
                continue
            break
        indent = len(m.group(1).expandtabs(4))
        tag = "ol" if m.group(2)[0].isdigit() else "ul"
        while stack and indent < stack[-1][0]:
            out.append("</{}>".format(stack.pop()[1]))
        if not stack or indent > stack[-1][0]:
            stack.append((indent, tag))
            out.append("<{}>".format(tag))
        out.append("<li>{}</li>".format(inline(m.group(3))))
        i += 1
    while stack:
        out.append("</{}>".format(stack.pop()[1]))
    return i


def table_html(head, rows):
    t = ["<div class=\"table-wrap\"><table><thead><tr>"]
    t += ["<th>{}</th>".format(inline(c)) for c in head]
    t.append("</tr></thead><tbody>")
    for r in rows:
        t.append("<tr>" + "".join("<td>{}</td>".format(inline(c)) for c in r) + "</tr>")
    t.append("</tbody></table></div>")
    return "".join(t)


def with_tables(text):
    """Plain text as it was written (escaped, line breaks kept for a pre-wrap box) except its pipe tables, which
    become real tables. For the console, where a paragraph must not be reflowed. A table cut at its end (the bridge
    clips long messages) keeps the rows it has."""
    lines = text.split("\n")
    out, plain, i = [], [], 0

    def flush():
        if plain:
            out.append(html.escape("\n".join(plain), quote=False))
            plain.clear()

    while i < len(lines):
        line = lines[i]
        if line.strip().startswith("|") and i + 1 < len(lines) and _TABLE_SEP.match(lines[i + 1]):
            while plain and not plain[-1].strip():
                plain.pop()  # the blank line before a table is the table's own margin
            flush()
            j = i + 2
            rows = []
            while j < len(lines) and lines[j].strip().startswith("|"):
                rows.append(_cells(lines[j]))
                j += 1
            out.append(table_html(_cells(line), rows))
            i = j
            while i < len(lines) and not lines[i].strip():
                i += 1  # and the blank line after it
            continue
        plain.append(line)
        i += 1
    flush()
    return "".join(out)

