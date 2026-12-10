"""Axis-aligned rectangles in desktop coordinates."""

from collections import Counter, defaultdict


def intersection(first, second):
    x, y, width, height = first
    other_x, other_y, other_width, other_height = second
    left, top = max(x, other_x), max(y, other_y)
    right = min(x+width, other_x+other_width)
    bottom = min(y+height, other_y+other_height)
    if right <= left or bottom <= top:
        return None
    return left, top, right-left, bottom-top


def area(rectangle):
    return rectangle[2]*rectangle[3] if rectangle else 0


def uncovered(rectangle, blockers):
    """Split the exposed area into disjoint rectangles."""
    parts = [rectangle]
    for blocker in blockers:
        remaining = []
        for part in parts:
            cut = intersection(part, blocker)
            if cut is None:
                remaining.append(part)
                continue
            x, y, width, height = part
            left, top, cut_width, cut_height = cut
            right, bottom = left+cut_width, top+cut_height
            strips = (
                (x, y, width, top-y),
                (x, bottom, width, y+height-bottom),
                (x, top, left-x, cut_height),
                (right, top, x+width-right, cut_height),
            )
            remaining.extend(rect for rect in strips if rect[2] > 0 and rect[3] > 0)
        parts = remaining
        if not parts:
            break
    return tuple(parts)


def horizontal_coverage(rectangles, bounds):
    """Return x edges and the covered area and height at each edge."""
    events = defaultdict(list)
    for rectangle in rectangles:
        clipped = intersection(rectangle, bounds)
        if clipped is None:
            continue
        x, y, width, height = clipped
        events[x].append((y,y+height,1))
        events[x+width].append((y,y+height,-1))
    edges = sorted({bounds[0],bounds[0]+bounds[2],*events})
    active = Counter()
    prefixes = []
    height = total = 0
    previous = edges[0]
    for edge in edges:
        total += (edge-previous)*height
        for top,bottom,delta in events.get(edge, ()):
            interval = (top,bottom)
            active[interval] += delta
            if not active[interval]:
                del active[interval]
        # Merge the vertical intervals currently intersecting the sweep.
        height = 0
        limit = None
        for top,bottom in sorted(active):
            start = top if limit is None else max(top,limit)
            if start < bottom:
                height += bottom-start
                limit = bottom
        prefixes.append((total,height))
        previous = edge
    return edges, prefixes
