from io import BytesIO, StringIO
import json

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase
from PIL import Image

from access_control.models import AccessRequest, FilePermission
from accounts.models import CustomUser, UserProfile, UserRole
from analytics.models import ActivityLog
from core.clock import reset_clock
from data_structures.lab_catalog import LAB_STRUCTURES
from data_structures.registry import registry
from file_manager.models import File, FileVersion, Folder
from file_manager.services import handle_file_upload
from sharing.models import SharingLink
from sharing.services import create_sharing_link


def _png_bytes():
    img = Image.new("RGB", (32, 32), color=(10, 120, 220))
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _pdf_bytes():
    return b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\n%%EOF\n"


class RolesAndCoverageTests(TestCase):
    def setUp(self):
        reset_clock()
        registry.rebuild_all()
        self.admin = CustomUser.objects.create_user("rc_admin", "a@t.local", "StrongPass!123", role=UserRole.ADMIN)
        self.mgr = CustomUser.objects.create_user("rc_mgr", "m@t.local", "StrongPass!123", role=UserRole.MANAGER)
        self.emp = CustomUser.objects.create_user("rc_emp", "e@t.local", "StrongPass!123", role=UserRole.EMPLOYEE)
        self.guest = CustomUser.objects.create_user("rc_guest", "g@t.local", "StrongPass!123", role=UserRole.GUEST)
        for u in (self.admin, self.mgr, self.emp, self.guest):
            UserProfile.objects.create(user=u)
        self.csv_file, _, _ = handle_file_upload(self.mgr, SimpleUploadedFile("data.csv", b"col1,col2\n1,2\n3,4\n"))
        self.png_file, _, _ = handle_file_upload(self.mgr, SimpleUploadedFile("pic.png", _png_bytes()))
        self.pdf_file, _, _ = handle_file_upload(self.mgr, SimpleUploadedFile("doc.pdf", _pdf_bytes()))
        self.zip_file, _, _ = handle_file_upload(self.mgr, SimpleUploadedFile("arch.zip", b"PK\x03\x04dummyzip"))

    def tearDown(self):
        reset_clock()

    def test_preview_csv_png_pdf_and_zip_fallback(self):
        self.client.force_login(self.mgr)
        r_csv = self.client.get(f"/files/{self.csv_file.id}/preview/")
        self.assertEqual(r_csv.status_code, 200)
        self.assertContains(r_csv, "col1")

        r_png = self.client.get(f"/files/{self.png_file.id}/preview/")
        self.assertEqual(r_png.status_code, 200)
        self.assertEqual(r_png["Content-Type"], "image/png")

        r_pdf = self.client.get(f"/files/{self.pdf_file.id}/preview/")
        self.assertEqual(r_pdf.status_code, 200)
        self.assertEqual(r_pdf["Content-Type"], "application/pdf")

        r_zip = self.client.get(f"/files/{self.zip_file.id}/preview/")
        self.assertEqual(r_zip.status_code, 200)
        self.assertContains(r_zip, "Preview")

    def test_view_only_sharing_link_blocks_download_route(self):
        link = create_sharing_link(self.pdf_file, self.mgr, mode=SharingLink.MODE_VIEW, hours=10)
        self.client.logout()
        self.assertEqual(self.client.get(f"/s/{link.token}/").status_code, 200)
        self.assertEqual(self.client.get(f"/s/{link.token}/?action=download").status_code, 403)

    def test_access_request_rejection_and_employee_cannot_approve(self):
        self.client.force_login(self.emp)
        self.client.post("/access/requests/", {
            "file_id": self.csv_file.id,
            "requested_permission": "edit",
            "priority": 2,
            "justification": "Need edit",
        })
        req = AccessRequest.objects.get(file=self.csv_file, requester=self.emp)
        # Employee cannot approve their own or others' requests
        self.assertEqual(self.client.post(f"/access/requests/{req.id}/decide/", {"decision": "approve"}).status_code, 403)

        self.client.force_login(self.mgr)
        self.client.post(f"/access/requests/{req.id}/decide/", {"decision": "reject", "review_comment": "Not needed"})
        req.refresh_from_db()
        self.assertEqual(req.status, AccessRequest.STATUS_REJECTED)

    def test_denied_file_access_writes_activity_log(self):
        self.client.force_login(self.emp)
        resp = self.client.get(f"/files/{self.csv_file.id}/download/")
        self.assertEqual(resp.status_code, 403)
        self.assertTrue(ActivityLog.objects.filter(user=self.emp, action="denied_download", success=False).exists())

    def test_version_compare_side_by_side_view(self):
        self.client.force_login(self.mgr)
        self.client.post(f"/files/{self.csv_file.id}/versions/", {
            "file": SimpleUploadedFile("data.csv", b"col1,col2\n1,2\n3,4\n5,6\n"),
            "comment": "Added row",
        })
        versions = list(FileVersion.objects.filter(file=self.csv_file).order_by("version_number"))
        resp = self.client.get(f"/files/{self.csv_file.id}/versions/?v1={versions[1].id}&v2={versions[0].id}")
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Size delta")

    def test_guest_role_navigation_and_restrictions(self):
        self.client.force_login(self.guest)
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/files/recycle-bin/").status_code, 403)
        self.assertEqual(self.client.get("/files/duplicates/").status_code, 403)
        self.assertEqual(self.client.get("/files/recent/").status_code, 403)
        self.assertEqual(self.client.get("/files/archive/").status_code, 403)
        self.assertEqual(self.client.get("/graph/").status_code, 403)
        self.assertEqual(self.client.get("/access/groups/").status_code, 403)

    def test_admin_reports_filters_and_pagination(self):
        self.client.force_login(self.admin)
        resp = self.client.get("/analytics/reports/?range=monthly&action=upload")
        self.assertEqual(resp.status_code, 200)
        resp2 = self.client.get("/analytics/?period=weekly")
        self.assertEqual(resp2.status_code, 200)

    def test_password_change_and_logout(self):
        self.client.force_login(self.emp)
        r = self.client.post("/auth/password/", {
            "old_password": "StrongPass!123",
            "new_password1": "NewStrongPass!456",
            "new_password2": "NewStrongPass!456",
        })
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.client.post("/auth/logout/").status_code, 302)
        self.assertTrue(self.client.login(username="rc_emp", password="NewStrongPass!456"))

    def test_lab_clear_on_all_19_structures(self):
        self.client.force_login(self.emp)
        for item in LAB_STRUCTURES:
            slug = item["slug"]
            r = self.client.post(f"/api/lab/{slug}/clear/", json.dumps({}), content_type="application/json")
            self.assertEqual(r.status_code, 200, f"clear failed on {slug}")

    def test_analytics_periods_daily_weekly_monthly(self):
        self.client.force_login(self.admin)
        for p in ("daily", "weekly", "monthly"):
            self.assertEqual(self.client.get(f"/analytics/?period={p}").status_code, 200)

    def test_graph_analyze_modes(self):
        self.client.force_login(self.mgr)
        for mode, extra in [
            ("bfs", f"start=user:{self.mgr.id}"),
            ("dfs", f"start=user:{self.mgr.id}"),
            ("who_can_reach", f"start=file:{self.csv_file.id}"),
            ("shortest", f"start=user:{self.mgr.id}&target=file:{self.csv_file.id}"),
            ("orphans", ""),
        ]:
            r = self.client.get(f"/api/graph/analyze/?mode={mode}&{extra}")
            self.assertEqual(r.status_code, 200)

    def test_file_permissions_grant_and_revoke_via_views(self):
        self.client.force_login(self.mgr)
        self.client.post(f"/access/permissions/{self.csv_file.id}/", {
            "target_type": "role",
            "role_name": UserRole.EMPLOYEE,
            "permission": FilePermission.READ,
            "expires_hours": "5",
        })
        perm = FilePermission.objects.get(file=self.csv_file, role_name=UserRole.EMPLOYEE)
        self.client.force_login(self.emp)
        self.assertEqual(self.client.get(f"/files/{self.csv_file.id}/").status_code, 200)

        self.client.force_login(self.mgr)
        self.client.post(f"/access/permissions/{perm.id}/revoke/")
        self.client.force_login(self.emp)
        self.assertEqual(self.client.get(f"/files/{self.csv_file.id}/").status_code, 403)

    def test_file_move_and_folder_breadcrumbs(self):
        self.client.force_login(self.mgr)
        self.client.post("/files/folders/create/", {"name": "ParentF"})
        pf = Folder.objects.get(name="ParentF", owner=self.mgr)
        self.client.post("/files/folders/create/", {"name": "ChildF", "parent_id": pf.id})
        cf = Folder.objects.get(name="ChildF", owner=self.mgr)
        self.assertEqual(len(cf.get_breadcrumbs()), 2)
        self.client.post(f"/files/{self.csv_file.id}/move/", {"folder_id": cf.id})
        self.csv_file.refresh_from_db()
        self.assertEqual(self.csv_file.folder_id, cf.id)

    def test_recommendations_custom_weights(self):
        self.client.force_login(self.mgr)
        r = self.client.get("/recommendations/?w_dl=5&w_open=2&w_share=3&decay_days=14")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "no external AI")

    def test_archive_page_renders(self):
        self.client.force_login(self.mgr)
        r = self.client.get("/files/archive/?days=1")
        self.assertEqual(r.status_code, 200)

    def test_seed_demo_idempotent_command(self):
        out = StringIO()
        call_command("seed_demo", stdout=out)
        self.assertIn("Demo Credentials", out.getvalue())
