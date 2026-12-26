"""Discord e Claude: la struttura delle loro finestre, letta dai ruoli standard e non dalla lingua o dai colori."""

from __future__ import annotations

import re

from .uia import Node

_UNREAD = re.compile(r"^(unread|non lett\w*|da leggere|\d+ (mention|menzion|new|nuov))|\b\d+ (mentions?|menzion[ei])\b|in attesa del tuo intervento|awaiting|needs", re.I)
_TIME = re.compile(r"((?:(?:oggi|ieri|today|yesterday)\D{0,8}|\d{1,4}[/.-]\d{1,2}[/.-]\d{2,4},?\s*)?\d{1,2}[:.]\d{2}(?:\s?[AP]M)?)\s*$", re.I)
_CLAUDE = re.compile(r"^claude\b[^:]{0,30}:", re.I)
_PERMIT = re.compile(r"^(consenti|nega|autorizza|approva|rifiuta|allow|deny|approve|reject)\b", re.I)
_STOP = re.compile(r"^(interrompi|stop)\b", re.I)


_COUNT = re.compile(r"\b\d+\+? (unread|mentions?|menzion\w*|messagg\w* non lett\w*)|\bunread\b|non lett", re.I)


def _server(name: str) -> str:
    """Discord legge i server come «Nome, folder , 3 unread mentions»: resta il nome."""
    name = re.sub(r"\s*,?\s*\b\d+\+? (unread|mentions?|menzion|messagg).*$", "", name, flags=re.I)
    return re.sub(r"\s*,\s*(folder|cartella)\b[\s,]*$", "", name, flags=re.I).strip(" ,")[:80] or "Server"


def box(tree: Node) -> Node | None:
    """La casella in cui si scrive: l'ultimo campo di testo su più righe."""
    return next((n for n in reversed(list(tree.walk())) if n.role == "textbox" and n.kind in ("field", "document", "group") and n.editable), None)


def skip(node: Node, *roots: Node):
    """Tutti i nodi, senza entrare nei rami indicati."""
    if any(node is r for r in roots):
        return
    yield node
    for c in node.children:
        yield from skip(c, *roots)


def words(node: Node, out: list[str]) -> list[str]:
    """Il testo leggibile di un messaggio, senza pulsanti e barre di azioni."""
    for c in node.children:
        if c.role in ("toolbar", "time"):
            continue
        if c.kind == "text" and not c.children:
            out.append(c.name)
        elif c.kind in ("image", "link") and c.name:
            out.append(c.name if c.kind == "link" else f"[immagine: {c.name}]")
        elif c.kind != "button":
            if c.role == "listitem":
                out.append("\n• ")
            words(c, out)
    return out


def join(parts: list[str]) -> str:
    text = ""
    for p in parts:
        if not p:
            continue
        glue = "" if not text or text[-1] in "\n (" or p[0] in "\n.,;:!?)" else "\n" if text[-1] in ".!?:" and p[0].isupper() else " "
        text += glue + p
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def discord(mask, tree: Node) -> dict | None:
    items = [n for n in tree.walk() if n.kind == "item" and n.auto.startswith("chat-messages-")]
    entry = box(tree)
    holders = [n for n in tree.all("list") if n.role == "list"]
    talk = next((n for n in holders if any(i is c for i in items for c in n.children)), None)
    servers = [n for n in tree.walk() if n.role == "treeitem" and n.name]
    if not servers and not talk:
        return None
    before = []
    for n in tree.walk():
        if n is talk:
            break
        if any(n is h for h in holders):
            before.append(n)
    rows = []
    for item in (before[0].walk() if before else ()):
        if item.kind == "item" and (door := next((x for x in item.walk() if x is not item and x.kind in ("link", "button") and x.name), None)):
            if not rows or rows[-1]["id"] != door.id:
                rows.append({"id": mask._keep(door), "label": (item.name or door.name)[:80], "new": bool(_UNREAD.search(door.name)), "on": None})
    messages, who = [], ""
    for i in items[-60:]:
        head = next((n for n in i.walk() if n.role == "heading"), None)
        when = ""
        if head:
            author = next((b.name for b in head.all("button") if b.name), "") or head.name
            who, when = author, (m[1] if (m := _TIME.search(head.name)) else "")
        body = [n for n in i.children] if not i.children or i.children[0].role != "article" else i.children[0].children
        text = join(words(Node("group", "", "", children=[b for b in body if b is not head and b.kind != "button"]), []))
        if text:
            messages.append({"who": who, "mine": False, "when": when, "text": text[:3000]})
    document = next((d.name for d in tree.all("document") if d.name), "")
    title = " · ".join(p.strip() for p in document.split("|")[1:]) or document
    talk_keys = [n for n in skip(tree, *([talk] if talk else [])) if n.kind == "button" and n.on is not None and n.editable][:2]
    return pack(mask, title, [{"title": "Conversazioni e canali", "rows": rows[:80]},
                              {"title": "Server", "rows": [{"id": mask._keep(n), "label": _server(n.name), "new": bool(_COUNT.search(n.name)), "on": None} for n in servers[:80]]}],
                messages, entry, talk_keys)


def claude(mask, tree: Node) -> dict | None:
    feed = next((n for n in tree.walk() if n.role == "feed"), None)
    entry = box(tree)
    if not feed and not entry:
        return None
    nav = next((n for n in tree.walk() if n.role == "navigation" and n.all("link")), None) or \
        next((n for n in tree.walk() if n.kind == "group" and re.match(r"navigazione|navigation", n.name, re.I) and n.all("link")), None)
    rows, top = [], []
    for n in nav.walk() if nav else ():
        if n.kind == "link" and n.name:
            rows.append({"id": mask._keep(n), "label": n.name[:80], "new": bool(_UNREAD.search(n.name)), "on": None})
        elif n.kind == "button" and not rows and len(top) < 3 and len(n.name) < 20:
            top.append(n)
    messages, older = [], ""
    parts: list[str] = []

    def start(mine: bool) -> None:
        nonlocal parts
        parts = []
        messages.append({"who": "Tu" if mine else "Claude", "mine": mine, "when": "", "text": parts})

    def read(node: Node) -> None:
        nonlocal older, parts
        for c in node.children:
            if c.role == "heading" and "sr-only" in c.css and ":" in c.name:
                start(not _CLAUDE.match(c.name))
            elif c.kind == "button":
                if "sr-only" in c.css and not messages and not older and feed:
                    older = mask._keep(c)
            elif c.role == "toolbar":
                continue
            elif c.kind == "text" and not c.children:
                parts.append(("\n" if c.role == "heading" else "") + c.name if messages else "")
            else:
                if c.role == "listitem" and messages:
                    parts.append("\n• ")
                read(c)
                if c.role == "article" and messages and messages[-1]["mine"]:
                    start(False)        # dopo un messaggio della persona parla Claude, anche senza intestazione
    read(feed or Node("group", "", "", children=[c for c in tree.children]))
    messages = [m | {"text": text[-6000:]} for m in messages if (text := join(m["text"]))][-40:]
    outside = list(skip(tree, *[x for x in (feed, nav) if x]))
    title = next((d.name for d in reversed(tree.all("document")) if d.name), "Claude")
    modes = [n for n in outside if n.kind == "radio" and n.name][:4]
    stop = [n for n in outside if n.kind == "button" and _STOP.match(n.name)][:1]
    view = pack(mask, re.sub(r"\s+[-–]\s+Claude.*$", "", title), [{"title": "", "rows": [{"id": mask._keep(n), "label": n.name, "new": False, "on": None} for n in top]},
                                                               {"title": "Recenti", "rows": rows[:80]}], messages, entry, [*modes, *stop])
    # I permessi si leggono per intero e si danno nella finestra di Claude: qui non hanno pulsanti.
    asks = any(n.kind == "button" and _PERMIT.match(n.name) for n in tree.walk())
    mask.talk = feed
    return view | {"older": older, "newer": bool(feed) and not mask.at_end(), "busy": bool(stop), "asks": asks}


def pack(mask, title, places, messages, entry, keys) -> dict:
    mask.steady = {k.id for k in keys}
    return {"title": title[:120], "places": [p for p in places if p["rows"]], "messages": messages, "older": "", "newer": False, "busy": False, "asks": False,
            "keys": [{"id": mask._keep(k), "label": k.name[:60], "on": k.on, "enabled": k.enabled} for k in keys],
            "entry": {"id": mask._keep(entry), "label": entry.name[:120], "draft": entry.value.strip("\n\ufeff ")} if entry else None}


READERS = {"discord": discord, "claude": claude}
