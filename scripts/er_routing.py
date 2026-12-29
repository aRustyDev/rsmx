"""Orthogonal grid routing for the overview's table cards."""

from collections import defaultdict
from functools import lru_cache
from heapq import heappop, heappush
from itertools import count


GRID = 12
TILE_WIDTH = 192
TILE_HEIGHT = 48
DIRECTIONS = ((GRID, 0), (0, GRID), (-GRID, 0), (0, -GRID))


def move(point, direction):
    dx, dy = DIRECTIONS[direction]
    return point[0] + dx, point[1] + dy


def distance(a, b):
    return (abs(a[0] - b[0]) + abs(a[1] - b[1])) // GRID


def direction(a, b):
    return DIRECTIONS.index((b[0] - a[0], b[1] - a[1]))


def segment(a, b):
    return (a, b) if a < b else (b, a)


def turns(points):
    return [points[0], *(b for a, b, c in zip(points, points[1:], points[2:]) if a[0] != c[0] and a[1] != c[1]), points[-1]]


def expand(points):
    path = [tuple(points[0])]
    for x, y in points[1:]:
        a, b = path[-1]
        if (a != x and b != y) or (x - a) % GRID or (y - b) % GRID:
            return []
        while path[-1] != (x, y):
            a, b = path[-1]
            path.append((a + GRID * ((x > a) - (x < a)), b + GRID * ((y > b) - (y < b))))
    return path


def _grid_box(x, y, width, height):
    return (
        (a, b)
        for a in range((x + GRID - 1) // GRID * GRID, x + width + 1, GRID)
        for b in range((y + GRID - 1) // GRID * GRID, y + height + 1, GRID)
    )


class GridRouter:
    def __init__(self, locations, obstacles, width, height):
        self.locations = locations
        self.obstacles = obstacles
        self.width = width
        self.height = height
        self.used_ports = set()
        self.used_segments = set()
        self.uses = defaultdict(list)

    def ports(self, name):
        x, y = self.locations[name]
        right, bottom = x + TILE_WIDTH, y + TILE_HEIGHT
        return (
            *((right, b, 0) for b in range(y + GRID, bottom, GRID)),
            *((a, bottom, 1) for a in range(x + GRID, right, GRID)),
            *((x, b, 2) for b in range(y + GRID, bottom, GRID)),
            *((a, y, 3) for a in range(x + GRID, right, GRID)),
        )

    def _candidates(self, name, other, allowed):
        x, y = self.locations[name]
        target_x, target_y = self.locations[other]
        result = []
        for a, b, facing in self.ports(name):
            point = (a, b)
            outer = move(point, facing)
            if facing not in allowed or point in self.used_ports or outer in self.obstacles or outer in self.uses:
                continue
            dx, dy = DIRECTIONS[facing]
            preferred = (target_x - x) * dx + (target_y - y) * dy > 0
            off_center = abs(b - y - TILE_HEIGHT // 2) if dx else abs(a - x - TILE_WIDTH // 2)
            result.append((point, outer, facing, (0 if preferred else 4) + off_center / (5 * GRID)))
        return result

    def add(self, identity, path):
        self.used_ports.update((path[0], path[-1]))
        self.used_segments.update(segment(a, b) for a, b in zip(path, path[1:]))
        for a, b, c in zip(path, path[1:], path[2:]):
            orientation = "horizontal" if a[1] == b[1] == c[1] else "vertical" if a[0] == b[0] == c[0] else "bend"
            self.uses[b].append((orientation, identity))

    def can_keep(self, edge, points):
        if len(points) < 3 or len(points) != len(set(points)):
            return False
        start, end = points[0], points[-1]
        source_port = (*start, direction(start, points[1]))
        target_port = (*end, direction(end, points[-2]))
        if source_port not in self.ports(edge.source) or target_port not in self.ports(edge.target):
            return False
        if start in self.used_ports or end in self.used_ports:
            return False
        if any(point in self.obstacles for point in points[1:-1]):
            return False
        if any(segment(a, b) in self.used_segments for a, b in zip(points, points[1:])):
            return False
        for a, b, c in zip(points, points[1:], points[2:]):
            occupants = self.uses.get(b)
            if occupants:
                perpendicular = "vertical" if a[1] == c[1] else "horizontal"
                if len(occupants) != 1 or occupants[0][0] != perpendicular or direction(a, b) != direction(b, c):
                    return False
        return True

    def find(self, edge):
        self_link = edge.source == edge.target
        source = self._candidates(edge.source, edge.target, (0, 1) if self_link else range(4))
        target = self._candidates(edge.target, edge.source, (2, 3) if self_link else range(4))
        if not source or not target:
            return None
        goals = {outer: (port, facing, penalty) for port, outer, facing, penalty in target}

        @lru_cache(maxsize=None)
        def remaining(point):
            return min(distance(point, goal) for goal in goals)

        previous = {}
        best_cost = {}
        frontier = []
        order = count()
        for port, outer, facing, penalty in source:
            state = outer, facing
            previous[state] = port
            best_cost[state] = penalty
            heappush(frontier, (penalty + remaining(outer), penalty, next(order), state))

        best = None
        while frontier:
            bound, cost, _, state = heappop(frontier)
            if best is not None and bound >= best[0]:
                break
            if cost != best_cost[state]:
                continue
            point, facing = state
            if point in goals:
                end, end_facing, penalty = goals[point]
                final_direction = (end_facing + 2) % 4
                if final_direction != (facing + 2) % 4:
                    total = cost + penalty + (5 if final_direction != facing else 0)
                    if best is None or total < best[0]:
                        best = total, state, end
            options = (facing,) if point in self.uses else (facing, (facing + 1) % 4, (facing - 1) % 4)
            for option in options:
                next_point = move(point, option)
                x, y = next_point
                if not (GRID <= x <= self.width - GRID and GRID <= y <= self.height - GRID):
                    continue
                if next_point in self.obstacles or segment(point, next_point) in self.used_segments:
                    continue
                owners = self.uses.get(next_point)
                perpendicular = "horizontal" if option % 2 else "vertical"
                if owners and (len(owners) != 1 or owners[0][0] != perpendicular):
                    continue
                next_cost = cost + 1 + (5 if facing != option else 0) + (16 if owners else 0)
                next_state = next_point, option
                if next_cost >= best_cost.get(next_state, float("inf")):
                    continue
                best_cost[next_state] = next_cost
                previous[next_state] = state
                heappush(frontier, (next_cost + remaining(next_point), next_cost, next(order), next_state))
        if best is None:
            return None

        _, state, end = best
        path = [end, state[0]]
        while isinstance(previous[state][0], tuple):
            state = previous[state]
            path.append(state[0])
        path.append(previous[state])
        path.reverse()
        return path if self.can_keep(edge, path) else None


def route(locations, labels, edges, hints, width, height):
    obstacles = set()
    for x, y in locations.values():
        obstacles.update(_grid_box(x, y, TILE_WIDTH, TILE_HEIGHT))
    for bounds in labels:
        obstacles.update(_grid_box(*bounds))
    nearest = sorted(edges, key=lambda edge: distance(locations[edge.source], locations[edge.target]))
    degrees = defaultdict(int)
    for edge in edges:
        degrees[edge.source] += 1
        degrees[edge.target] += 1
    busiest = sorted(nearest, key=lambda edge: -max(degrees[edge.source], degrees[edge.target]))

    for keep_hints, order in ((True, nearest), (False, busiest), (False, nearest), (False, reversed(nearest))):
        router = GridRouter(locations, obstacles, width, height)
        paths = {}
        if keep_hints:
            for edge in edges:
                if edge.ident in hints:
                    path = expand(hints[edge.ident])
                    if router.can_keep(edge, path):
                        paths[edge.ident] = path
                        router.add(edge.ident, path)
        for edge in order:
            if edge.ident in paths:
                continue
            path = router.find(edge)
            if path is None:
                break
            paths[edge.ident] = path
            router.add(edge.ident, path)
        else:
            hops = defaultdict(set)
            for point, users in router.uses.items():
                if len(users) == 2:
                    horizontal, = [identity for orientation, identity in users if orientation == "horizontal"]
                    hops[horizontal].add(point)
            return paths, hops
    raise ValueError(f"Could not route {edge.source} → {edge.target}. Add spacing in er_assets/layout.json.")
