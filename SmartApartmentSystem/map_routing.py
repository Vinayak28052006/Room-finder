from collections import deque
from heapq import heappop, heappush
from math import asin, cos, radians, sin, sqrt


MODE_SPEED_KMH = {"driving": 30.0, "walking": 4.5, "transit": 20.0}
MODE_COST_PER_KM = {"driving": 8.0, "walking": 0.0, "transit": 12.0}
BELAGAVI_CITY_CENTER = {"lat": 15.8497, "lng": 74.4977}
BELAGAVI_MAX_DISTANCE_KM = 15.0
BELAGAVI_CITY_NAMES = {"belagavi", "belgavi", "belgaum"}


def is_belagavi_city(city):
    return (city or "").strip().lower() in BELAGAVI_CITY_NAMES


def is_belagavi_location(city, location):
    return (
        not is_belagavi_city(city)
        or haversine_km(BELAGAVI_CITY_CENTER, location) <= BELAGAVI_MAX_DISTANCE_KM
    )


def haversine_km(first, second):
    latitude1, longitude1 = radians(first["lat"]), radians(first["lng"])
    latitude2, longitude2 = radians(second["lat"]), radians(second["lng"])
    latitude_delta = latitude2 - latitude1
    longitude_delta = longitude2 - longitude1
    value = (
        sin(latitude_delta / 2) ** 2
        + cos(latitude1) * cos(latitude2) * sin(longitude_delta / 2) ** 2
    )
    return 6371.0 * 2 * asin(sqrt(max(0.0, min(1.0, value))))


def _build_graph(locations, start_id, goal_id):
    graph = {location["id"]: {} for location in locations}
    by_id = {location["id"]: location for location in locations}
    pairs = []
    for index, first in enumerate(locations):
        for second in locations[index + 1:]:
            distance = haversine_km(first, second)
            pairs.append((distance, first["id"], second["id"]))
            if distance <= 5:
                graph[first["id"]][second["id"]] = distance
                graph[second["id"]][first["id"]] = distance

    while True:
        reached = {start_id}
        pending = [start_id]
        while pending:
            current = pending.pop()
            for neighbor in graph[current]:
                if neighbor not in reached:
                    reached.add(neighbor)
                    pending.append(neighbor)
        if goal_id in reached:
            return graph, by_id

        bridge = min(
            (pair for pair in pairs if (pair[1] in reached) != (pair[2] in reached)),
            key=lambda pair: pair[0],
            default=None,
        )
        if bridge is None:
            return graph, by_id
        distance, first_id, second_id = bridge
        graph[first_id][second_id] = distance
        graph[second_id][first_id] = distance


def _reconstruct_path(previous, start_id, goal_id):
    if goal_id not in previous and goal_id != start_id:
        return []
    path = [goal_id]
    while path[-1] != start_id:
        path.append(previous[path[-1]])
    return list(reversed(path))


def _breadth_first(graph, start_id, goal_id):
    pending = [start_id]
    previous = {start_id: None}
    for current in pending:
        if current == goal_id:
            break
        neighbors = sorted(graph[current], key=lambda item: graph[current][item])
        for neighbor in neighbors:
            if neighbor not in previous:
                previous[neighbor] = current
                pending.append(neighbor)
    return _reconstruct_path(previous, start_id, goal_id)


def _depth_first(graph, start_id, goal_id):
    pending = [start_id]
    previous = {start_id: None}
    while pending:
        current = pending.pop()
        if current == goal_id:
            break
        neighbors = sorted(graph[current], key=lambda item: graph[current][item], reverse=True)
        for neighbor in neighbors:
            if neighbor not in previous:
                previous[neighbor] = current
                pending.append(neighbor)
    return _reconstruct_path(previous, start_id, goal_id)


def _weighted_route(graph, by_id, start_id, goal_id, mode, use_heuristic):
    speed = MODE_SPEED_KMH[mode]

    def estimate(location_id):
        if not use_heuristic:
            return 0.0
        return haversine_km(by_id[location_id], by_id[goal_id]) / speed * 60

    costs = {start_id: 0.0}
    previous = {start_id: None}
    pending = [(estimate(start_id), 0.0, str(start_id), start_id)]
    while pending:
        _, cost, _, current = heappop(pending)
        if cost > costs[current]:
            continue
        if current == goal_id:
            return _reconstruct_path(previous, start_id, goal_id)
        for neighbor, distance in graph[current].items():
            next_cost = cost + distance / speed * 60
            if next_cost < costs.get(neighbor, float("inf")):
                costs[neighbor] = next_cost
                previous[neighbor] = current
                heappush(
                    pending,
                    (next_cost + estimate(neighbor), next_cost, str(neighbor), neighbor),
                )
    return []


def find_route(locations, start_id, goal_id, strategy, mode):
    if mode not in MODE_SPEED_KMH:
        raise ValueError("Unsupported travel mode.")
    if strategy not in {"nearby", "alternatives", "efficient", "lowest_cost"}:
        raise ValueError("Unsupported route option.")
    if len(locations) < 2 or len(locations) > 15:
        raise ValueError("Route planning requires between 2 and 15 locations.")
    ids = [location["id"] for location in locations]
    if len(ids) != len(set(ids)) or start_id not in ids or goal_id not in ids:
        raise ValueError("Route locations must have unique IDs and include both endpoints.")

    graph, by_id = _build_graph(locations, start_id, goal_id)
    if strategy == "nearby":
        path = _breadth_first(graph, start_id, goal_id)
    elif strategy == "alternatives":
        path = _depth_first(graph, start_id, goal_id)
    else:
        path = _weighted_route(
            graph, by_id, start_id, goal_id, mode, use_heuristic=strategy == "efficient"
        )
    if not path:
        raise ValueError("No connected route could be found for these locations.")

    distance_km = sum(
        haversine_km(by_id[first], by_id[second])
        for first, second in zip(path, path[1:])
    )
    return {
        "path": [by_id[location_id] for location_id in path],
        "distance_km": round(distance_km, 2),
        "estimated_minutes": round(distance_km / MODE_SPEED_KMH[mode] * 60),
    }


def _apartment_graph(origin, apartments):
    nodes = [{"id": "destination", "title": "Destination", **origin}]
    nodes.extend(apartments)
    latitude_scale = 111.0
    longitude_scale = max(1.0, 111.0 * cos(radians(origin["lat"])))
    for ring in range(1, 4):
        radius_km = ring * 0.75
        for spoke in range(8):
            angle = 2 * 3.141592653589793 * spoke / 8
            latitude = origin["lat"] + radius_km * sin(angle) / latitude_scale
            longitude = origin["lng"] + radius_km * cos(angle) / longitude_scale
            nodes.append({
                "id": f"waypoint-{ring}-{spoke}",
                "title": f"Generated waypoint {ring}-{spoke + 1}",
                "lat": min(90.0, max(-90.0, latitude)),
                "lng": (longitude + 180.0) % 360.0 - 180.0,
                "waypoint": True,
            })

    graph = {node["id"]: {} for node in nodes}
    for index, first in enumerate(nodes):
        neighbors = sorted(
            (
                (haversine_km(first, second), second["id"])
                for second in nodes
                if second["id"] != first["id"]
            ),
            key=lambda item: (item[0], item[1]),
        )
        for distance, neighbor_id in neighbors[:4]:
            graph[first["id"]][neighbor_id] = distance
            graph[neighbor_id][first["id"]] = distance

    for apartment in apartments:
        distance = haversine_km(origin, apartment)
        graph["destination"][apartment["id"]] = distance
        graph[apartment["id"]]["destination"] = distance

    # A nearest-prior edge keeps the spatial graph connected, including distant listings.
    ordered = sorted(nodes, key=lambda node: (haversine_km(origin, node), node["id"]))
    for index, node in enumerate(ordered[1:], 1):
        previous_nodes = ordered[:index]
        nearest = min(
            previous_nodes,
            key=lambda candidate: (
                haversine_km(node, candidate),
                candidate["id"],
            ),
        )
        distance = haversine_km(node, nearest)
        graph[node["id"]][nearest["id"]] = distance
        graph[nearest["id"]][node["id"]] = distance

    return graph, {node["id"]: node for node in nodes}


def _search_graph(graph, nodes, apartments, strategy, mode):
    apartment_ids = {apartment["id"] for apartment in apartments}
    start_id = "destination"
    previous = {start_id: None}
    visited_order = []
    costs = {start_id: 0.0}
    pending = []

    def heuristic(node_id):
        if strategy != "efficient":
            return 0.0
        return min(
            (haversine_km(nodes[node_id], apartment) for apartment in apartments),
            default=0.0,
        )

    def neighbors(node_id):
        return sorted(graph[node_id], key=lambda item: (graph[node_id][item], item))

    if strategy == "nearby":
        pending = deque([start_id])
        while pending:
            current = pending.popleft()
            if current in visited_order:
                continue
            visited_order.append(current)
            if current in apartment_ids:
                break
            for neighbor in neighbors(current):
                if neighbor not in previous:
                    previous[neighbor] = current
                    pending.append(neighbor)
    elif strategy == "alternatives":
        pending = [(start_id, None)]
        while pending:
            current, parent = pending.pop()
            if current in visited_order:
                continue
            if current != start_id:
                previous[current] = parent
            visited_order.append(current)
            if current in apartment_ids:
                break
            deep_first_order = sorted(
                graph[current],
                key=lambda neighbor: (
                    neighbor not in apartment_ids,
                    graph[current][neighbor],
                    neighbor,
                ),
            )
            for neighbor in deep_first_order:
                if neighbor not in visited_order:
                    pending.append((neighbor, current))
    else:
        target_id = "__apartment_goal__"
        graph[target_id] = {}
        rent_weight = {
            apartment["id"]: 0.0 if strategy == "efficient" else float(apartment["rent"])
            for apartment in apartments
        }
        for apartment in apartments:
            graph[apartment["id"]][target_id] = rent_weight[apartment["id"]]
            graph[target_id][apartment["id"]] = rent_weight[apartment["id"]]
        nodes[target_id] = {"id": target_id, "title": "Apartment selection"}
        costs = {start_id: 0.0}
        previous = {start_id: None}
        pending = [(heuristic(start_id), 0.0, start_id)]
        while pending:
            _, cost, current = heappop(pending)
            if cost > costs.get(current, float("inf")):
                continue
            if current == target_id:
                break
            if current not in visited_order:
                visited_order.append(current)
            for neighbor in graph[current]:
                edge_cost = graph[current][neighbor]
                if current != target_id and neighbor != target_id:
                    if strategy == "lowest_cost":
                        edge_cost *= MODE_COST_PER_KM[mode]
                next_cost = cost + edge_cost
                if next_cost < costs.get(neighbor, float("inf")):
                    costs[neighbor] = next_cost
                    previous[neighbor] = current
                    estimate = heuristic(neighbor) if neighbor != target_id else 0.0
                    heappush(pending, (next_cost + estimate, next_cost, neighbor))

        selected = previous.get(target_id)
        if selected is None:
            raise ValueError("No matching apartment could be reached.")
        previous[target_id] = selected
        path = []
        current = selected
        while current is not None:
            path.append(current)
            current = previous.get(current)
        path.reverse()
        return path, visited_order

    selected_id = next(
        (node_id for node_id in visited_order if node_id in apartment_ids),
        None,
    )
    if selected_id is None:
        raise ValueError("No matching apartment could be reached.")

    path = []
    current = selected_id
    while current is not None:
        path.append(current)
        current = previous.get(current)
    return list(reversed(path)), visited_order


def search_apartments(origin, apartments, strategy, mode):
    if strategy not in {"nearby", "alternatives", "efficient", "lowest_cost"}:
        raise ValueError("Unsupported route option.")
    if mode not in MODE_SPEED_KMH:
        raise ValueError("Unsupported travel mode.")
    if not apartments:
        raise ValueError("No apartments have mappable locations.")

    graph, nodes = _apartment_graph(origin, apartments)
    path, visited = _search_graph(graph, nodes, apartments, strategy, mode)
    selected = nodes[path[-1]]
    edges = [
        {"from": first, "to": second, "distance_km": round(distance, 3)}
        for first, neighbors in graph.items()
        for second, distance in neighbors.items()
        if first < second and second != "__apartment_goal__"
    ]
    visited_ids = set(visited)
    explored_edges = [
        edge for edge in edges
        if edge["from"] in visited_ids and edge["to"] in visited_ids
    ]
    distance_km = sum(
        graph[first][second]
        for first, second in zip(path, path[1:])
    )
    results = []
    visitation_rank = {
        node_id: index for index, node_id in enumerate(visited)
    }
    for apartment in apartments:
        apartment_id = apartment["id"]
        direct_distance = haversine_km(origin, apartment)
        transport_cost = direct_distance * MODE_COST_PER_KM[mode]
        if strategy == "nearby":
            rank = (
                visitation_rank.get(apartment_id, float("inf")),
                direct_distance,
                apartment["rent"],
            )
        elif strategy == "alternatives":
            rank = (
                visitation_rank.get(apartment_id, float("inf")),
                direct_distance,
                apartment["rent"],
            )
        elif strategy == "efficient":
            rank = (
                direct_distance,
                apartment["rent"],
            )
        else:
            rank = (
                apartment["rent"] + transport_cost,
                direct_distance,
                apartment["rent"],
            )
        results.append({
            **apartment,
            "distance_km": round(direct_distance, 2),
            "estimated_cost": round(apartment["rent"] + transport_cost),
            "_rank": rank,
        })
    results.sort(key=lambda result: result["_rank"])
    for result in results:
        result.pop("_rank")
    results.sort(key=lambda result: result["id"] != selected["id"])

    return {
        "strategy": strategy,
        "selected_apartment_id": selected["id"],
        "path": [nodes[node_id] for node_id in path],
        "nodes": [node for node in nodes.values() if node["id"] != "__apartment_goal__"],
        "edges": edges,
        "explored_edges": explored_edges,
        "visited": [nodes[node_id] for node_id in visited],
        "nodes_visited": len(visited),
        "distance_km": round(distance_km, 2),
        "estimated_cost": round(selected["rent"] + distance_km * MODE_COST_PER_KM[mode]),
        "ranked_apartments": results,
    }
