import unittest

from map_routing import (
    _breadth_first,
    _depth_first,
    _weighted_route,
    is_belagavi_location,
    search_apartments,
)


class MapRoutingTests(unittest.TestCase):
    def setUp(self):
        self.graph = {
            "start": {"near": 2.0, "other": 1.0},
            "near": {"start": 2.0, "goal": 3.0},
            "other": {"start": 1.0, "middle": 1.0},
            "middle": {"other": 1.0, "goal": 1.0},
            "goal": {"near": 3.0, "middle": 1.0},
        }
        self.locations = {
            "start": {"id": "start", "lat": 0.0, "lng": 0.0},
            "near": {"id": "near", "lat": 0.0, "lng": 0.01},
            "other": {"id": "other", "lat": 0.01, "lng": 0.0},
            "middle": {"id": "middle", "lat": 0.01, "lng": 0.01},
            "goal": {"id": "goal", "lat": 0.0, "lng": 0.02},
        }

    def test_breadth_first_prefers_fewer_connections(self):
        self.assertEqual(
            _breadth_first(self.graph, "start", "goal"),
            ["start", "near", "goal"],
        )

    def test_depth_first_explores_an_alternative_branch(self):
        self.assertEqual(
            _depth_first(self.graph, "start", "goal"),
            ["start", "other", "middle", "goal"],
        )

    def test_weighted_search_uses_route_cost(self):
        route = _weighted_route(
            self.graph,
            self.locations,
            "start",
            "goal",
            "driving",
            use_heuristic=False,
        )
        self.assertEqual(route, ["start", "other", "middle", "goal"])

    def test_weighted_search_uses_heuristic_without_losing_route(self):
        route = _weighted_route(
            self.graph,
            self.locations,
            "start",
            "goal",
            "driving",
            use_heuristic=True,
        )
        self.assertEqual(route, ["start", "other", "middle", "goal"])

    def test_graph_searches_return_ranked_paths_and_metrics(self):
        apartments = [
            {
                "id": "1",
                "title": "Nearby home",
                "address": "First street",
                "rent": 30000,
                "lat": 12.001,
                "lng": 77.0,
            },
            {
                "id": "2",
                "title": "Budget home",
                "address": "Second street",
                "rent": 10000,
                "lat": 12.002,
                "lng": 77.0,
            },
        ]
        for strategy in ("nearby", "alternatives", "efficient", "lowest_cost"):
            with self.subTest(strategy=strategy):
                result = search_apartments(
                    {
                        "lat": 12.0,
                        "lng": 77.0,
                        "title": "My current location",
                    },
                    apartments,
                    strategy,
                    "driving",
                )
                self.assertEqual(result["path"][0]["id"], "destination")
                self.assertEqual(result["path"][0]["title"], "My current location")
                self.assertEqual(
                    result["path"][-1]["id"],
                    result["selected_apartment_id"],
                )
                self.assertEqual(
                    result["ranked_apartments"][0]["id"],
                    result["selected_apartment_id"],
                )
                self.assertGreater(result["nodes_visited"], 0)
                self.assertEqual(len(result["nodes"]), 27)
                self.assertTrue(result["edges"])

    def test_uniform_cost_search_favors_lower_rent_when_travel_is_close(self):
        apartments = [
            {
                "id": "near-expensive",
                "title": "Nearby expensive home",
                "rent": 30000,
                "lat": 12.001,
                "lng": 77.0,
            },
            {
                "id": "slightly-farther-cheap",
                "title": "Affordable home",
                "rent": 10000,
                "lat": 12.01,
                "lng": 77.0,
            },
        ]
        result = search_apartments(
            {"lat": 12.0, "lng": 77.0},
            apartments,
            "lowest_cost",
            "driving",
        )
        self.assertEqual(result["selected_apartment_id"], "slightly-farther-cheap")

    def test_astar_selects_nearest_apartment_without_rent_bias(self):
        apartments = [
            {
                "id": "near-expensive",
                "title": "Nearest expensive home",
                "rent": 30000,
                "lat": 12.001,
                "lng": 77.0,
            },
            {
                "id": "far-cheap",
                "title": "Far cheap home",
                "rent": 1000,
                "lat": 12.02,
                "lng": 77.0,
            },
        ]
        result = search_apartments(
            {"lat": 12.0, "lng": 77.0},
            apartments,
            "efficient",
            "driving",
        )
        self.assertEqual(result["selected_apartment_id"], "near-expensive")
        self.assertEqual(result["ranked_apartments"][0]["id"], "near-expensive")
        self.assertEqual(result["path"][-1]["id"], "near-expensive")
        self.assertAlmostEqual(result["path"][0]["lat"], 12.0)
        self.assertAlmostEqual(result["path"][0]["lng"], 77.0)

    def test_bfs_selects_nearest_apartment_in_the_first_layer(self):
        apartments = [
            {
                "id": "near",
                "title": "Near home",
                "rent": 30000,
                "lat": 12.001,
                "lng": 77.0,
            },
            {
                "id": "far",
                "title": "Far home",
                "rent": 5000,
                "lat": 12.02,
                "lng": 77.0,
            },
        ]
        result = search_apartments(
            {"lat": 12.0, "lng": 77.0},
            apartments,
            "nearby",
            "driving",
        )
        self.assertEqual(result["selected_apartment_id"], "near")
        self.assertEqual(result["path"][-1]["id"], "near")

    def test_dfs_route_explores_waypoints_before_selecting_a_listing(self):
        apartments = [
            {
                "id": "home",
                "title": "Home",
                "rent": 10000,
                "lat": 12.01,
                "lng": 77.01,
            },
            {
                "id": "other",
                "title": "Other home",
                "rent": 12000,
                "lat": 12.02,
                "lng": 77.02,
            },
        ]
        result = search_apartments(
            {"lat": 12.0, "lng": 77.0},
            apartments,
            "alternatives",
            "driving",
        )
        self.assertEqual(result["path"][0]["id"], "destination")
        self.assertTrue(any(node.get("waypoint") for node in result["path"]))
        self.assertIn(result["path"][-1]["id"], {"home", "other"})

    def test_belagavi_location_guard_rejects_out_of_city_results(self):
        self.assertTrue(
            is_belagavi_location("Belagavi", {"lat": 15.87, "lng": 74.52})
        )
        self.assertTrue(
            is_belagavi_location("Mysuru", {"lat": 12.3, "lng": 76.6})
        )
        self.assertFalse(
            is_belagavi_location("Belgavi", {"lat": 16.3, "lng": 74.5})
        )


if __name__ == "__main__":
    unittest.main()
