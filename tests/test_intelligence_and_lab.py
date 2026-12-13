import json
from datetime import date

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from accounts.models import CustomUser, UserProfile, UserRole
from analytics.models import StorageSnapshot
from analytics.services import compute_storage_prediction, linear_regression_least_squares
from core.clock import reset_clock
from data_structures.lab_catalog import LAB_STRUCTURES
from data_structures.registry import registry
from file_manager.models import FileTag
from file_manager.services import archive_file, handle_file_upload, restore_archived_file
from recommendations.services import compute_popularity_ranking, get_recommendations_for_user
from security_monitor.models import SecurityEvent


class IntelligenceAnalyticsAndLabTests(TestCase):
    def setUp(self):
        reset_clock()
        registry.rebuild_all()
        self.admin = CustomUser.objects.create_user("il_admin", "a@t.local", "StrongPass!123", role=UserRole.ADMIN)
        self.emp = CustomUser.objects.create_user("il_emp", "e@t.local", "StrongPass!123", role=UserRole.EMPLOYEE)
        self.other = CustomUser.objects.create_user("il_other", "o@t.local", "StrongPass!123", role=UserRole.EMPLOYEE)
        for u in (self.admin, self.emp, self.other):
            UserProfile.objects.create(user=u)

        self.f1, _, _ = handle_file_upload(
            self.emp,
            SimpleUploadedFile("report_q3.txt", b"quarterly revenue growth margin trie analytics"),
            raw_tags="finance,q3",
        )
        self.f2, _, _ = handle_file_upload(
            self.emp,
            SimpleUploadedFile("budget_q3.txt", b"quarterly budget allocation finance plan"),
            raw_tags="finance,budget",
        )
        self.f_priv, _, _ = handle_file_upload(
            self.other,
            SimpleUploadedFile("topsecret_other.txt", b"other private keyword xenon"),
            raw_tags="private",
        )

    def tearDown(self):
        reset_clock()

    def test_trie_autocomplete_per_user_scope_and_keywords(self):
        self.client.force_login(self.emp)
        r = self.client.get("/api/search/autocomplete/?q=rep")
        self.assertEqual(r.status_code, 200)
        names = [m["name"] for m in r.json()["matches"]]
        self.assertIn("report_q3.txt", names)
        self.assertNotIn("topsecret_other.txt", names)

        # Content keyword extracted by TF-IDF is searchable via Trie
        r_kw = self.client.get("/api/search/autocomplete/?q=marg")
        self.assertIn("report_q3.txt", [m["name"] for m in r_kw.json()["matches"]])

        # Private keyword from other user must NOT leak
        r_priv = self.client.get("/api/search/autocomplete/?q=xen")
        self.assertEqual(r_priv.json()["matches"], [])

    def test_recommendations_and_popularity_ranking(self):
        self.client.force_login(self.emp)
        self.client.get(f"/files/{self.f1.id}/")
        rec_data = get_recommendations_for_user(self.emp)
        self.assertGreaterEqual(len(rec_data["recommendations"]), 1)

        pop = compute_popularity_ranking(self.emp.owned_files.all())
        self.assertGreaterEqual(len(pop["full_ranking"]), 2)

    def test_storage_prediction_ols_math_and_honest_low_data_state(self):
        # Honest <3 points check (with fresh user who has 0 files)
        fresh = CustomUser.objects.create_user("fresh_u", "f@t.local", "StrongPass!123", role=UserRole.EMPLOYEE)
        UserProfile.objects.create(user=fresh)
        low_pred = compute_storage_prediction(fresh)
        self.assertFalse(low_pred["enough_data"])

        # Exact OLS math: y = 10x + 20
        slope, intercept = linear_regression_least_squares([(0.0, 20.0), (1.0, 30.0), (2.0, 40.0)])
        self.assertAlmostEqual(slope, 10.0, places=5)
        self.assertAlmostEqual(intercept, 20.0, places=5)

        # With >=3 StorageSnapshot points for admin
        StorageSnapshot.objects.create(month_date=date(2026, 7, 1), total_bytes=10 * 1024 * 1024, file_count=5)
        StorageSnapshot.objects.create(month_date=date(2026, 8, 1), total_bytes=20 * 1024 * 1024, file_count=10)
        StorageSnapshot.objects.create(month_date=date(2026, 9, 1), total_bytes=30 * 1024 * 1024, file_count=15)
        admin_pred = compute_storage_prediction(self.admin)
        self.assertTrue(admin_pred["enough_data"])
        self.assertGreater(admin_pred["slope_bytes_per_month"], 0)

    def test_sensitive_endpoints_and_csv_export_permissions(self):
        self.client.force_login(self.emp)
        self.assertEqual(self.client.get("/security/").status_code, 403)
        self.assertEqual(self.client.get("/analytics/reports/").status_code, 403)
        self.assertEqual(self.client.get("/analytics/export/audit/").status_code, 403)
        self.assertEqual(self.client.get("/analytics/export/security/").status_code, 403)
        self.assertEqual(self.client.post("/api/core/time-machine/", json.dumps({"action": "advance", "minutes": 10}), content_type="application/json").status_code, 403)

        # Employee CAN export their own storage CSV
        self.assertEqual(self.client.get("/analytics/export/storage/").status_code, 200)

        # Admin CAN access all audit/security routes & CSV exports
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get("/security/").status_code, 200)
        self.assertEqual(self.client.get("/analytics/reports/").status_code, 200)
        audit_csv = self.client.get("/analytics/export/audit/")
        self.assertEqual(audit_csv.status_code, 200)
        self.assertIn("text/csv", audit_csv["Content-Type"])
        self.assertEqual(self.client.get("/analytics/export/security/").status_code, 200)

    def test_security_event_review_workflow(self):
        ev = SecurityEvent.objects.create(
            user=self.emp,
            event_type="test_alert",
            severity=SecurityEvent.SEVERITY_HIGH,
            description="Test alert",
        )
        self.client.force_login(self.admin)
        self.client.post(f"/security/events/{ev.id}/review/", {
            "action": "confirmed",
            "review_note": "Confirmed during audit",
        })
        ev.refresh_from_db()
        self.assertEqual(ev.status, SecurityEvent.STATUS_CONFIRMED)
        self.assertEqual(ev.reviewed_by_id, self.admin.id)

    def test_archive_and_restore_file(self):
        ok, _ = archive_file(self.f1, self.emp)
        self.assertTrue(ok)
        self.f1.refresh_from_db()
        self.assertTrue(self.f1.is_archived)
        ok2, _ = restore_archived_file(self.f1, self.emp)
        self.assertTrue(ok2)
        self.f1.refresh_from_db()
        self.assertFalse(self.f1.is_archived)

    def test_graph_analyze_api_and_all_pages_render(self):
        self.client.force_login(self.emp)
        for url in ["/", "/files/", "/files/recent/", "/files/duplicates/", "/files/recycle-bin/", "/files/archive/", "/sharing/", "/access/requests/", "/access/groups/", "/graph/", "/recommendations/", "/analytics/", "/notifications/"]:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200, f"Expected 200 on {url}")

        g_resp = self.client.get(f"/api/graph/analyze/?mode=bfs&start=user:{self.emp.id}")
        self.assertEqual(g_resp.status_code, 200)
        self.assertIn(f"file:{self.f1.id}", g_resp.json()["order"])

    def test_all_19_lab_visualizers_and_extras(self):
        self.client.force_login(self.emp)
        self.assertEqual(len(LAB_STRUCTURES), 19)
        for item in LAB_STRUCTURES:
            slug = item["slug"]
            page = self.client.get(f"/lab/{slug}/")
            self.assertEqual(page.status_code, 200, f"Lab page failed for {slug}")

            real_res = self.client.post(f"/api/lab/{slug}/load_real_data/", json.dumps({}), content_type="application/json")
            self.assertEqual(real_res.status_code, 200, f"load_real_data failed for {slug}")

            rand_res = self.client.post(f"/api/lab/{slug}/random_fill/", json.dumps({}), content_type="application/json")
            self.assertEqual(rand_res.status_code, 200, f"random_fill failed for {slug}")

        # Benchmark, Viva, Cheat-Sheet
        self.assertEqual(self.client.get("/lab/benchmark/").status_code, 200)
        bench_api = self.client.get("/api/lab/benchmark/")
        self.assertEqual(bench_api.status_code, 200)
        self.assertEqual(len(bench_api.json()["sizes"]), 6)

        self.assertEqual(self.client.get("/lab/viva/").status_code, 200)
        self.assertEqual(self.client.get("/lab/cheatsheet/").status_code, 200)
        md = self.client.get("/lab/cheatsheet/?format=md")
        self.assertEqual(md.status_code, 200)
        self.assertIn("text/markdown", md["Content-Type"])
