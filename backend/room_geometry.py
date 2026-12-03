from backend.models import RectangleShape, RoomPoint

EPSILON = 1e-8


def edges(points):
    return zip(points, points[1:] + points[:1])


def cross(a, b, point):
    return (b.x - a.x) * (point.y - a.y) - (b.y - a.y) * (point.x - a.x)


def on_segment(a, b, point):
    return (
        abs(cross(a, b, point)) <= EPSILON
        and min(a.x, b.x) - EPSILON <= point.x <= max(a.x, b.x) + EPSILON
        and min(a.y, b.y) - EPSILON <= point.y <= max(a.y, b.y) + EPSILON
    )


def intersects(a, b, c, d):
    return (
        any((on_segment(a, b, c), on_segment(a, b, d),
             on_segment(c, d, a), on_segment(c, d, b)))
        or (cross(a, b, c) * cross(a, b, d) < 0
            and cross(c, d, a) * cross(c, d, b) < 0)
    )


def valid_outline(points, width, height):
    if any(not (0 <= p.x <= width and 0 <= p.y <= height) for p in points):
        return False

    outline = list(edges(points))
    area = sum(a.x * b.y - a.y * b.x for a, b in outline)
    if abs(area) <= EPSILON or len({(p.x, p.y) for p in points}) != len(points):
        return False

    for i, (a, b) in enumerate(outline):
        previous = points[i - 1]
        if on_segment(a, b, previous) or on_segment(previous, a, b):
            return False
        for j in range(i + 2, len(outline)):
            if (i, j) != (0, len(outline) - 1) and intersects(a, b, *outline[j]):
                return False
    return True


def contains_point(points, point):
    inside = False
    for a, b in edges(points):
        if on_segment(a, b, point):
            return True
        if (a.y > point.y) != (b.y > point.y):
            crossing_x = a.x + (b.x - a.x) * (point.y - a.y) / (b.y - a.y)
            if point.x < crossing_x:
                inside = not inside
    return inside


def edge_crosses_table(a, b, table: RectangleShape):
    # Clip the segment against the open interior of the rectangle.
    first, last = 0.0, 1.0
    for start, end, lower, upper in (
        (a.x, b.x, table.x, table.x + table.width),
        (a.y, b.y, table.y, table.y + table.height),
    ):
        lower += EPSILON
        upper -= EPSILON
        delta = end - start
        if abs(delta) <= EPSILON:
            if not lower < start < upper:
                return False
            continue
        enter, leave = sorted(((lower - start) / delta, (upper - start) / delta))
        first, last = max(first, enter), min(last, leave)
    return first < last


def contains_table(points, table: RectangleShape):
    corners = (
        RoomPoint(x=x, y=y)
        for x in (table.x, table.x + table.width)
        for y in (table.y, table.y + table.height)
    )
    return all(contains_point(points, corner) for corner in corners) and not any(
        edge_crosses_table(a, b, table) for a, b in edges(points)
    )
