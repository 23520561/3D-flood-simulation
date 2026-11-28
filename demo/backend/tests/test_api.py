"""Automated unit and optional live PostGIS integration tests."""
import asyncio
import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.config import Settings, settings
from app.core.database import configured, get_connection
from app.repositories.postgis_repo import _read_terrain_tin
from app.schemas.common import BBox
from app.schemas.scene import SceneResponse, TerrainTinModel
from app.services import SceneService, SimulationService, TileService, extreme_scenarios
from app.services.scene_service import clear_scene_cache
from app.tiler import _local_to_root_enu
from app.main import app


class TestWebGISAPI(unittest.TestCase):
    """Fast deterministic unit tests (runs offline in demo mode)."""

    def setUp(self):
        self._orig_db_url = settings.database_url
        settings.database_url = ""
        clear_scene_cache()
        self.scene_service = SceneService()
        self.simulation_service = SimulationService()
        self.tile_service = TileService()

    def tearDown(self):
        settings.database_url = self._orig_db_url
        clear_scene_cache()

    def test_settings_loaded_and_cors_spec(self):
        self.assertTrue(settings.title.startswith("FloodLab"))
        self.assertEqual(settings.api_v1_prefix, "/api/v1")

        wildcard_cfg = Settings(cors_origins=["*"])
        self.assertFalse(wildcard_cfg.cors_allow_credentials)

        explicit_cfg = Settings(cors_origins=["http://127.0.0.1:5500"])
        self.assertTrue(explicit_cfg.cors_allow_credentials)

    def test_database_read_only_and_local_timeout(self):
        settings.database_url = "postgresql://user:pass@localhost:5432/db"
        mock_cur = MagicMock()
        mock_conn = MagicMock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cur
        mock_conn.__enter__.return_value = mock_conn

        with patch("psycopg.connect", return_value=mock_conn):
            with get_connection() as con:
                self.assertIs(con, mock_conn)

        executed_sql = [call.args[0] for call in mock_cur.execute.call_args_list]
        self.assertIn("SET TRANSACTION READ ONLY", executed_sql)
        self.assertTrue(
            any(sql.startswith("SET LOCAL statement_timeout = ") for sql in executed_sql),
            f"Expected SET LOCAL statement_timeout in {executed_sql}",
        )

    def test_bbox_validation(self):
        bbox = BBox.from_list([0.0, 10.0, 100.0, 150.0])
        self.assertIsNotNone(bbox)
        self.assertEqual(bbox.min_x, 0.0)
        self.assertEqual(bbox.max_y, 150.0)

        with self.assertRaises(ValueError):
            BBox.from_list([100.0, 10.0, 50.0, 150.0])

        with self.assertRaises(ValueError):
            BBox.from_list([0.0, 10.0, 50.0])

    def test_scene_service_and_cache(self):
        scene1 = self.scene_service.get_scene()
        self.assertEqual(scene1["mode"], "demo")
        self.assertGreater(len(scene1["cells"]), 0)
        self.assertGreater(len(scene1["buildings"]), 0)
        self.assertIn("origin_utm", scene1)
        self.assertIn("scenarios", scene1)

        with patch("app.services.scene_service.demo_repo.get_demo_scene") as mock_demo:
            scene2 = self.scene_service.get_scene()
            mock_demo.assert_not_called()
            self.assertEqual(len(scene2["buildings"]), len(scene1["buildings"]))

    def test_scene_service_bbox_filtering(self):
        bbox = BBox.from_list([0.0, 0.0, 50.0, 50.0])
        scene = self.scene_service.get_scene(bbox)
        self.assertGreater(len(scene["cells"]), 0)
        for c in scene["cells"]:
            self.assertTrue(c["x"] < 50.0 and c["x"] + c["width"] > 0.0)
            self.assertTrue(c["z"] < 50.0 and c["z"] + c["depth"] > 0.0)

    def test_simulation_timesteps(self):
        scenarios_res = self.simulation_service.list_scenarios()
        self.assertIn("scenarios", scenarios_res)
        self.assertGreater(len(scenarios_res["scenarios"]), 0)

        res = self.simulation_service.get_timesteps("DEMO_RAIN_MODERATE")
        self.assertEqual(res["scenario_id"], "DEMO_RAIN_MODERATE")
        self.assertEqual(len(res["timesteps"]), 25)

    def test_simulation_state(self):
        state = self.simulation_service.get_water_state("DEMO_RAIN_MODERATE", step=6)
        self.assertEqual(state["scenario_id"], "DEMO_RAIN_MODERATE")
        self.assertEqual(state["step"], 6)
        self.assertGreater(len(state["cells"]), 0)
        self.assertIn("max_depth", state["stats"])

        pipes = self.simulation_service.get_pipe_flow_state("DEMO_RAIN_MODERATE", step=6)
        self.assertEqual(pipes["source"], "demo-mock")

        damage = self.simulation_service.get_building_damage_state("DEMO_RAIN_MODERATE", step=6)
        self.assertEqual(damage["source"], "demo-mock")

        nodes = self.simulation_service.get_node_flow_state("DEMO_RAIN_MODERATE", step=6)
        self.assertEqual(nodes["source"], "demo-mock")
        self.assertEqual(nodes["stats"]["total_nodes"], 0)

        basins = self.simulation_service.get_basin_flood_summary("DEMO_RAIN_MODERATE")
        self.assertEqual(basins["source"], "demo-mock")
        self.assertEqual(basins["basins"], [])

        prox = self.simulation_service.get_conduit_building_proximity("DEMO_RAIN_MODERATE", buffer_m=5.0)
        self.assertEqual(prox["source"], "demo-mock")
        self.assertEqual(prox["stats"]["buffer_m"], 5.0)

        exposure = self.simulation_service.get_flood_buffer_exposure("DEMO_RAIN_MODERATE", buffer_m=10.0)
        self.assertEqual(exposure["source"], "demo-mock")
        self.assertEqual(exposure["stats"]["buffer_m"], 10.0)

    def test_tile_service_status(self):
        status = self.tile_service.get_status()
        self.assertIn("exists", status)
        self.assertIn("status", status)
        if status["exists"]:
            self.assertIn("?v=", status["tileset_url"])

    def test_extreme_scenarios_metadata_and_damage_curve(self):
        extreme_scenarios.clear_extreme_cache()
        items = extreme_scenarios.list_extreme_scenario_items()
        self.assertEqual([i["return_period"] for i in items], [250, 500, 1000])
        for item in items:
            self.assertTrue(item["is_extrapolated"])
            self.assertGreaterEqual(item["peak_step"], 0)
            self.assertLess(item["peak_step"], 60)
            self.assertTrue(extreme_scenarios.is_extreme_scenario(item["id"]))

        self.assertEqual(extreme_scenarios.compute_damage_index(0.0), 0.0)
        d_yellow = extreme_scenarios.compute_damage_index(0.15)
        d_orange = extreme_scenarios.compute_damage_index(0.60)
        d_red = extreme_scenarios.compute_damage_index(1.50)
        self.assertTrue(0.05 < d_yellow <= 0.20)
        self.assertTrue(0.20 < d_orange <= 0.50)
        self.assertGreater(d_red, 0.50)

    def test_classify_conduit_state(self):
        from app.repositories import postgis_repo

        flow_sur = postgis_repo.classify_conduit_state(1.2, 0.4, 1.1, 0.5)
        self.assertEqual(flow_sur["pipe_status"], "FLOW_SURCHARGED")
        self.assertTrue(flow_sur["is_surcharged"])
        self.assertTrue(flow_sur["is_flow_surcharged"])
        self.assertFalse(flow_sur["is_full_backwater"])

        backwater = postgis_repo.classify_conduit_state(1.747, 2.2, 0.20, 2.2)
        self.assertEqual(backwater["pipe_status"], "FULL_BACKWATER")
        self.assertTrue(backwater["is_surcharged"])
        self.assertFalse(backwater["is_flow_surcharged"])
        self.assertTrue(backwater["is_full_backwater"])
        self.assertGreaterEqual(backwater["fill_ratio"], 0.95)

        near = postgis_repo.classify_conduit_state(0.4, 0.39, 0.80, 0.5)
        self.assertEqual(near["pipe_status"], "NEAR_FULL")
        self.assertFalse(near["is_surcharged"])

        normal = postgis_repo.classify_conduit_state(0.05, 0.1, 0.2, 0.5)
        self.assertEqual(normal["pipe_status"], "NORMAL")
        self.assertFalse(normal["is_surcharged"])

    def test_terrain_tin_schema_and_wkt_parser(self):
        class FakeCursor:
            def __init__(self, rows):
                self._rows = rows
                self._one = None

            def execute(self, sql, params=None):
                if "to_regclass" in sql:
                    self._one = {"present": True}
                else:
                    self._one = None

            def fetchone(self):
                return self._one

            def fetchall(self):
                return self._rows

        rows = [
            {"wkt": "TIN Z (((579400 6131700 10.5,579420 6131700 11.0,579420 6131720 11.5,579400 6131700 10.5)),((579400 6131700 10.5,579420 6131720 11.5,579400 6131720 10.8,579400 6131700 10.5)))"},
        ]
        tin = _read_terrain_tin(FakeCursor(rows), (579400.0, 6131700.0, 579450.0, 6131750.0), 579400.0, 6131700.0)
        self.assertIsNotNone(tin)
        self.assertEqual(len(tin["vertices"]), 12)
        self.assertEqual(len(tin["triangles"]), 6)

        model = TerrainTinModel(**tin)
        self.assertEqual(model.triangles, tin["triangles"])

        scene_payload = self.scene_service.get_scene()
        validated = SceneResponse(**scene_payload)
        self.assertIsNone(validated.terrain_tin)
        self.assertIsNone(_read_terrain_tin(FakeCursor([]), (0.0, 0.0, 10.0, 10.0), 0.0, 0.0))

    def test_tiler_ellipsoidal_projection_accounts_for_earth_curvature(self):
        ex0, ny0, uz0 = _local_to_root_enu(0.0, 0.0, 20.0)
        self.assertAlmostEqual(ex0, 0.0, places=3)
        self.assertAlmostEqual(ny0, 0.0, places=3)
        self.assertAlmostEqual(uz0, 20.0, places=3)

        # Across ~7.4 km E / 4.4 km N, WGS84 curvature drops local Z (~ -R^2 / 2a ≈ -5.8 m)
        ex1, ny1, uz1 = _local_to_root_enu(7400.0, 4400.0, 20.0)
        self.assertAlmostEqual(ex1, 7400.0, delta=15.0)
        self.assertAlmostEqual(ny1, 4400.0, delta=15.0)
        self.assertLess(uz1, 16.0)
        self.assertGreater(uz1, 10.0)

    def test_simulation_service_prefers_real_swmm_over_extreme_fallback(self):
        from app.services import simulation_service as sim_mod

        settings.database_url = "postgresql://user:pass@localhost:5432/db"
        sim_mod._scenarios_cache = None
        real_rows = [
            {"id": "BELLINGE_STORM_100YR", "name": "T=100y", "subtitle": "SWMM", "return_period": 100, "is_extrapolated": False},
            {"id": "BELLINGE_STORM_250YR", "name": "T=250y", "subtitle": "SWMM", "return_period": 250, "is_extrapolated": False},
        ]
        try:
            with patch("app.services.simulation_service.postgis_repo.read_scenarios", return_value=real_rows), \
                 patch("app.services.extreme_scenarios._load_baseline", return_value={"scenario_peak_steps": {}}):
                listed = self.simulation_service.list_scenarios()["scenarios"]
                by_id = {s["id"]: s for s in listed}
                self.assertFalse(by_id["BELLINGE_STORM_250YR"]["is_extrapolated"])
                self.assertTrue(by_id["BELLINGE_STORM_500YR"]["is_extrapolated"])

                with patch("app.services.simulation_service.postgis_repo.read_water_state", return_value={"scenario_id": "BELLINGE_STORM_250YR", "step": 1, "cells": [], "stats": {}}) as mock_pg, \
                     patch("app.services.simulation_service.extreme_scenarios.get_extreme_water_state") as mock_ext:
                    self.simulation_service.get_water_state("BELLINGE_STORM_250YR", step=1)
                    mock_pg.assert_called_once()
                    mock_ext.assert_not_called()
        finally:
            sim_mod._scenarios_cache = None

    def test_asgi_endpoints(self):
        async def run_asgi(path, query="", parse_json=True):
            body_chunks = []
            status_code = None
            headers_map = {}
            scope = {
                "type": "http",
                "method": "GET",
                "path": path,
                "query_string": query.encode("utf-8"),
                "headers": [(b"host", b"localhost")],
            }

            received = False
            done_event = asyncio.Event()

            async def receive():
                nonlocal received
                if not received:
                    received = True
                    return {"type": "http.request", "body": b"", "more_body": False}
                await done_event.wait()
                return {"type": "http.disconnect"}

            async def send(message):
                nonlocal status_code
                if message["type"] == "http.response.start":
                    status_code = message["status"]
                    headers_map.update({
                        k.decode("latin-1").lower(): v.decode("latin-1")
                        for k, v in message.get("headers", [])
                    })
                elif message["type"] == "http.response.body":
                    body_chunks.append(message.get("body", b""))
                    if not message.get("more_body", False):
                        done_event.set()

            await app(scope, receive, send)
            raw = b"".join(body_chunks).decode("utf-8")
            return status_code, (json.loads(raw) if parse_json else raw), headers_map

        async def run_all():
            code, data, _ = await run_asgi("/api/health")
            self.assertEqual(code, 200)
            self.assertEqual(data["status"], "ok")

            code, _, _ = await run_asgi("/api/v1/health")
            self.assertEqual(code, 200)

            code, data, _ = await run_asgi("/api/scene")
            self.assertEqual(code, 200)
            self.assertIn("cells", data)
            if data.get("tileset_url"):
                self.assertIn("?v=", data["tileset_url"])

            code, data, _ = await run_asgi("/api/scenarios/DEMO_RAIN_MODERATE/timesteps")
            self.assertEqual(code, 200)
            self.assertEqual(len(data["timesteps"]), 25)

            code, data, _ = await run_asgi("/api/state", "scenario_id=DEMO_RAIN_MODERATE&step=0")
            self.assertEqual(code, 200)
            self.assertIn("cells", data)

            code, data, _ = await run_asgi("/api/v1/scenarios/DEMO_RAIN_MODERATE/pipes", "step=0")
            self.assertEqual(code, 200)
            self.assertIn("conduits", data)
            self.assertIn("stats", data)

            code, data, _ = await run_asgi("/api/v1/scenarios/DEMO_RAIN_MODERATE/damage", "step=0")
            self.assertEqual(code, 200)
            self.assertIn("structures", data)
            self.assertIn("stats", data)

            code, data, _ = await run_asgi("/api/v1/scenarios/DEMO_RAIN_MODERATE/basins")
            self.assertEqual(code, 200)
            self.assertEqual(data["basins"], [])

            code, data, _ = await run_asgi("/api/v1/scenarios/DEMO_RAIN_MODERATE/analysis/conduit-proximity", "buffer_m=5.0")
            self.assertEqual(code, 200)
            self.assertEqual(data["stats"]["buffer_m"], 5.0)

            code, data, _ = await run_asgi("/api/v1/scenarios/DEMO_RAIN_MODERATE/analysis/flood-buffer", "buffer_m=10.0")
            self.assertEqual(code, 200)
            self.assertEqual(data["stats"]["buffer_m"], 10.0)

            code, data, _ = await run_asgi("/api/v1/scene/buildings/metrics", "limit=10&offset=0")
            self.assertEqual(code, 200)
            self.assertIn("buildings", data)
            self.assertIn("stats", data)

            code, data, _ = await run_asgi("/api/v1/tiles/status")
            self.assertEqual(code, 200)
            self.assertIn("status", data)

            if self.tile_service.has_tileset():
                code, _, hdrs = await run_asgi("/tiles/buildings/tileset.json")
                self.assertEqual(code, 200)
                self.assertEqual(hdrs.get("cache-control"), "no-cache")

        asyncio.run(run_all())


@unittest.skipUnless(
    os.getenv("RUN_INTEGRATION_TESTS") == "1",
    "Set RUN_INTEGRATION_TESTS=1 to run live PostGIS integration tests",
)
class TestLivePostGISIntegration(unittest.TestCase):
    """Live PostgreSQL/PostGIS integration verification."""

    def test_live_connection_timeout_and_queries(self):
        from app.repositories import postgis_repo

        self.assertTrue(configured(), "DATABASE_URL must be configured for integration tests")

        with get_connection() as con, con.cursor() as cur:
            cur.execute("SHOW statement_timeout")
            timeout_row = cur.fetchone()
            self.assertEqual(timeout_row["statement_timeout"], "5s")

        scenarios = postgis_repo.read_scenarios()
        self.assertGreater(len(scenarios), 0)

        scene = postgis_repo.read_scene()
        self.assertIsNotNone(scene)
        self.assertEqual(scene["mode"], "database")
        self.assertGreater(len(scene["cells"]), 0)
        self.assertLess(len(scene["cells"]), 10000)
        self.assertIsNotNone(scene.get("terrain_tin"))
        self.assertGreater(len(scene["terrain_tin"]["triangles"]), 100000)
        self.assertGreater(scene["max_step"], 24)
        self.assertGreaterEqual(scene["step_minutes"], 1)

        sc_id = scenarios[0]["id"]
        steps = postgis_repo.read_scenario_steps(sc_id)
        self.assertGreater(len(steps), 0)

        water = postgis_repo.read_water_state(sc_id, steps[min(30, len(steps) - 1)]["step"])
        self.assertIn("cells", water)
        self.assertIn("stats", water)

    def test_live_statement_timeout_cancels_slow_query(self):
        import time
        import psycopg

        t0 = time.monotonic()
        with self.assertRaises(psycopg.errors.QueryCanceled):
            with get_connection() as con, con.cursor() as cur:
                cur.execute("SET LOCAL statement_timeout = 200")
                cur.execute("SELECT pg_sleep(1)")
        elapsed = time.monotonic() - t0
        self.assertLess(elapsed, 3.0)

    def test_live_extreme_scenarios_progression(self):
        import time

        sim = SimulationService()
        scenarios = sim.list_scenarios()["scenarios"]
        by_id = {s["id"]: s for s in scenarios}
        for ext_id in ("BELLINGE_STORM_250YR", "BELLINGE_STORM_500YR", "BELLINGE_STORM_1000YR"):
            self.assertIn(ext_id, by_id)

        # Verify dynamic per-scenario peak_step (T=2y peaks at step 59, not hardcoded 29)
        self.assertEqual(by_id["BELLINGE_HIST_2013_W"]["peak_step"], 59)
        self.assertEqual(by_id["BELLINGE_STORM_100YR"]["peak_step"], 29)

        ordered = [
            "BELLINGE_HIST_2013_W",
            "BELLINGE_STORM_100YR",
            "BELLINGE_STORM_250YR",
            "BELLINGE_STORM_500YR",
            "BELLINGE_STORM_1000YR",
        ]
        peak_areas = []
        peak_depths = []
        peak_damaged = []
        peak_pipes = []
        peak_nodes = []
        for sc_id in ordered:
            step_num = int(by_id[sc_id]["peak_step"]) + 1
            w = sim.get_water_state(sc_id, step=step_num)
            dmg = sim.get_building_damage_state(sc_id, step=step_num)
            pipes = sim.get_pipe_flow_state(sc_id, step=step_num)
            nodes = sim.get_node_flow_state(sc_id, step=step_num)
            peak_areas.append(float(w["stats"]["flooded_area_m2"] or 0.0))
            peak_depths.append(float(w["stats"]["max_depth"] or 0.0))
            peak_damaged.append(int(dmg["stats"]["submerged_structures"] or 0))
            peak_pipes.append(int(pipes["stats"]["surcharged_pipes"] or 0))
            peak_nodes.append(int(nodes["stats"]["surcharged_nodes"] or 0))

            if sc_id in ("BELLINGE_STORM_250YR", "BELLINGE_STORM_500YR", "BELLINGE_STORM_1000YR"):
                self.assertGreater(len(w["cells"]), 0)
                self.assertLessEqual(w["stats"]["max_depth"], 4.8)
                self.assertLess(float(w["stats"]["flooded_area_m2"] or 0.0), 20_000_000.0)
                if by_id[sc_id].get("is_extrapolated"):
                    cell_map = {c["cell_id"]: c for c in w["cells"]}
                    self.assertIn("46258", cell_map, f"Expected cell 46258 flooded in {sc_id} (no checkerboard hole)")
                    self.assertGreater(cell_map["46258"]["depth"], 0.0)
                    if sc_id == "BELLINGE_STORM_250YR":
                        bmap = {s["structure_id"]: s for s in dmg["structures"]}
                        self.assertIn("bld_3543", bmap, "bld_3543 overlaps flooded cell and must be reported submerged")
                        self.assertGreater(bmap["bld_3543"]["submerged_depth"], 0.0)
                else:
                    self.assertEqual(w["source"], "postgis")

        # T=2y at its own peak has > 0.10m depth (not 0)
        self.assertGreater(peak_depths[0], 0.10)

        # Verify backwater full-pipe detection on G71F05R_G71F04R_l1 in standard T=100y SWMM step 30
        pipes_100 = sim.get_pipe_flow_state("BELLINGE_STORM_100YR", step=30)
        pmap_100 = {c["conduit_id"]: c for c in pipes_100["conduits"]}
        self.assertIn("G71F05R_G71F04R_l1", pmap_100)
        self.assertEqual(pmap_100["G71F05R_G71F04R_l1"]["pipe_status"], "FULL_BACKWATER")
        self.assertTrue(pmap_100["G71F05R_G71F04R_l1"]["is_full_backwater"])
        self.assertTrue(pmap_100["G71F05R_G71F04R_l1"]["is_surcharged"])
        self.assertGreater(pipes_100["stats"]["backwater_full_pipes"], 0)

        # Strictly escalating severity at each scenario's peak: T=2y < 100y < 250y < 500y < 1000y
        for i in range(len(ordered) - 1):
            self.assertLess(peak_areas[i], peak_areas[i + 1], f"Expected area {ordered[i]} < {ordered[i+1]}: {peak_areas}")
            self.assertLess(peak_depths[i], peak_depths[i + 1], f"Expected depth {ordered[i]} < {ordered[i+1]}: {peak_depths}")
            self.assertLess(peak_damaged[i], peak_damaged[i + 1], f"Expected damaged {ordered[i]} < {ordered[i+1]}: {peak_damaged}")
            self.assertLessEqual(peak_pipes[i], peak_pipes[i + 1], f"Expected pipes {ordered[i]} <= {ordered[i+1]}: {peak_pipes}")
            self.assertLess(peak_nodes[i], peak_nodes[i + 1], f"Expected nodes {ordered[i]} < {ordered[i+1]}: {peak_nodes}")

        # Verify SceneService TTL cache hits quickly on repeated call
        scene_svc = SceneService()
        s1 = scene_svc.get_scene()
        t0 = time.monotonic()
        s2 = scene_svc.get_scene()
        self.assertLess(time.monotonic() - t0, 0.05)
        self.assertEqual(len(s2["cells"]), len(s1["cells"]))


if __name__ == "__main__":
    unittest.main()
