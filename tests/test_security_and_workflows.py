import json
from io import StringIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings

from access_control.models import FilePermission, GroupMembership, UserGroup
from accounts.models import CustomUser, UserProfile, UserRole
from core.clock import get_offset_minutes, reset_clock
from data_structures.registry import registry
from file_manager.models import File, FileComment, FileTag, Folder
from file_manager.services import handle_file_upload, sanitize_filename
from notifications.models import Notification


class SecurityAndEndToEndWorkflowTests(TestCase):
    def setUp(self):
        reset_clock()
        registry.rebuild_all()
        self.admin = CustomUser.objects.create_user("sw_admin", "a@t.local", "StrongPass!123", role=UserRole.ADMIN)
        self.mgr = CustomUser.objects.create_user("sw_mgr", "m@t.local", "StrongPass!123", role=UserRole.MANAGER)
        self.emp = CustomUser.objects.create_user("sw_emp", "e@t.local", "StrongPass!123", role=UserRole.EMPLOYEE)
        self.guest = CustomUser.objects.create_user("sw_guest", "g@t.local", "StrongPass!123", role=UserRole.GUEST)
        for u in (self.admin, self.mgr, self.emp, self.guest):
            UserProfile.objects.create(user=u)
        self.f1, _, _ = handle_file_upload(self.mgr, SimpleUploadedFile("mgr_doc.txt", b"manager doc content"))
        self.f2, _, _ = handle_file_upload(self.emp, SimpleUploadedFile("emp_doc.txt", b"employee doc content"))

    def tearDown(self):
        reset_clock()

    def test_sanitize_filename_blocks_path_traversal(self):
        self.assertEqual(sanitize_filename("../../etc/passwd"), "passwd")
        self.assertEqual(sanitize_filename("..\\..\\windows\\system32\\cmd.exe"), "cmd.exe")

    @override_settings(MAX_UPLOAD_SIZE_BYTES=100)
    def test_oversized_upload_rejected(self):
        self.client.force_login(self.emp)
        resp = self.client.post("/files/upload/", {
            "files": SimpleUploadedFile("big.txt", b"x" * 250),
        }, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(resp.status_code, 400)

    def test_quota_exceeded_upload_rejected(self):
        self.emp.storage_quota_bytes = 10
        self.emp.save()
        self.client.force_login(self.emp)
        resp = self.client.post("/files/upload/", {
            "files": SimpleUploadedFile("overquota.txt", b"this exceeds 10 bytes"),
        }, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(resp.status_code, 400)

    def test_profile_and_theme_toggle(self):
        self.client.force_login(self.emp)
        r_prof = self.client.post("/auth/profile/", {
            "first_name": "Alice",
            "last_name": "Smith",
            "email": "alice.smith@t.local",
            "department": "R&D",
            "job_title": "Engineer",
            "phone": "555-0100",
            "bio": "DS enthusiast",
            "theme_preference": "dark",
        })
        self.assertEqual(r_prof.status_code, 302)
        self.emp.refresh_from_db()
        self.assertEqual(self.emp.first_name, "Alice")

        r_theme = self.client.post("/api/core/theme/", json.dumps({"theme": "light"}), content_type="application/json")
        self.assertEqual(r_theme.status_code, 200)
        self.assertEqual(r_theme.json()["theme"], "light")

    def test_command_palette_api_role_scoping(self):
        self.client.force_login(self.emp)
        r = self.client.get("/api/core/command-palette/?q=security")
        self.assertEqual(r.status_code, 200)
        labels = [i["label"] for i in r.json()["items"]]
        self.assertNotIn("Security Monitor", labels)

        self.client.force_login(self.admin)
        r2 = self.client.get("/api/core/command-palette/?q=security")
        labels2 = [i["label"] for i in r2.json()["items"]]
        self.assertIn("Security Monitor", labels2)

    def test_time_machine_admin_only_and_reset(self):
        self.client.force_login(self.admin)
        r = self.client.post("/api/core/time-machine/", json.dumps({"action": "advance", "minutes": 45}), content_type="application/json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(get_offset_minutes(), 45)
        self.client.post("/api/core/time-machine/", json.dumps({"action": "reset"}), content_type="application/json")
        self.assertEqual(get_offset_minutes(), 0)

    def test_groups_create_membership_and_sharing(self):
        self.client.force_login(self.mgr)
        self.client.post("/access/groups/", {"name": "CoreEng", "description": "Core team"})
        grp = UserGroup.objects.get(name="CoreEng")
        self.client.post(f"/access/groups/{grp.id}/", {"action": "add_member", "user_id": self.emp.id})
        self.assertTrue(GroupMembership.objects.filter(group=grp, user=self.emp).exists())

        self.client.post(f"/access/permissions/{self.f1.id}/", {
            "target_type": "group",
            "group_id": grp.id,
            "permission": FilePermission.READ,
        })
        self.client.force_login(self.emp)
        self.assertEqual(self.client.get(f"/files/{self.f1.id}/").status_code, 200)

    def test_comments_copy_tags_and_bulk_actions(self):
        self.client.force_login(self.emp)
        self.client.post(f"/files/{self.f2.id}/comments/", {"content": "Looks great!"})
        self.assertTrue(FileComment.objects.filter(file=self.f2, author=self.emp).exists())

        self.client.post(f"/files/{self.f2.id}/tags/", {"tags": "sprint,urgent"})
        self.assertTrue(FileTag.objects.filter(name="sprint").exists())

        self.client.post(f"/files/{self.f2.id}/copy/")
        self.assertTrue(File.objects.filter(original_name__startswith="Copy of ").exists())

        self.client.post("/files/bulk/", {"bulk_action": "tag", "file_ids": [self.f2.id], "bulk_tag": "reviewed"})
        self.assertTrue(self.f2.tags.filter(name="reviewed").exists())

    def test_notifications_mark_read_and_api(self):
        n1 = Notification.objects.create(user=self.emp, notif_type=Notification.TYPE_SHARE, title="Test 1", message="Body 1")
        n2 = Notification.objects.create(user=self.emp, notif_type=Notification.TYPE_EXPIRY, title="Test 2", message="Body 2")
        self.client.force_login(self.emp)
        api = self.client.get("/notifications/api/unread/")
        self.assertEqual(api.json()["unread_count"], 2)
        self.client.post(f"/notifications/{n1.id}/read/")
        n1.refresh_from_db()
        self.assertTrue(n1.is_read)
        self.client.post("/notifications/mark-all-read/")
        n2.refresh_from_db()
        self.assertTrue(n2.is_read)

    def test_employee_share_only_if_granted_share(self):
        self.client.force_login(self.emp)
        # Employee owns f2, but cannot create sharing link unless granted Share permission
        r_denied = self.client.post("/sharing/", {"file_id": self.f2.id, "mode": "view", "hours": 10})
        self.assertEqual(r_denied.status_code, 403)

        # Admin grants Share permission on f2 to emp
        FilePermission.objects.create(file=self.f2, user=self.emp, permission=FilePermission.SHARE, granted_by=self.admin)
        from access_control.services import invalidate_permission_cache
        invalidate_permission_cache()
        r_ok = self.client.post("/sharing/", {"file_id": self.f2.id, "mode": "view", "hours": 10})
        self.assertEqual(r_ok.status_code, 302)

    def test_lab_specific_operations_across_structures(self):
        self.client.force_login(self.emp)
        cases = [
            ("array", "append", {"value": "99"}),
            ("array", "insert_at", {"value": "55", "index": "1"}),
            ("stack", "push", {"value": "x"}),
            ("stack", "pop", {}),
            ("queue", "enqueue", {"value": "job9"}),
            ("queue", "dequeue", {}),
            ("circular-queue", "enqueue", {"value": "ev9"}),
            ("priority-queue", "enqueue_prio", {"priority": 1, "value": "Crit"}),
            ("priority-queue", "dequeue", {}),
            ("singly-linked-list", "prepend", {"value": "v0"}),
            ("doubly-linked-list", "move_next", {}),
            ("hashmap", "put", {"key": "k9", "value": "v9"}),
            ("hashmap", "get", {"key": "k9"}),
            ("hashset", "add", {"value": "unique_tag"}),
            ("bst", "insert", {"value": "45"}),
            ("bst", "search", {"value": "45"}),
            ("min-heap", "push", {"value": "3"}),
            ("min-heap", "extract_min", {}),
            ("trie", "insert", {"value": "smartvault"}),
            ("trie", "autocomplete", {"value": "sm"}),
            ("graph", "add_node", {"value": "Z"}),
            ("graph", "add_edge", {"key": "alice", "value": "Z"}),
            ("bfs", "run_bfs", {"value": "alice"}),
            ("dfs", "run_dfs", {"value": "alice"}),
            ("merge-sort", "sort", {"value": "5,2,9,1"}),
            ("quick-sort", "race", {"value": "5,2,9,1"}),
            ("binary-search", "search", {"value": "25"}),
            ("linear-search", "race_search", {"value": "25"}),
        ]
        for slug, op, body in cases:
            resp = self.client.post(f"/api/lab/{slug}/{op}/", json.dumps(body), content_type="application/json")
            self.assertEqual(resp.status_code, 200, f"Lab API failed for {slug}/{op}: {resp.content}")

    def test_run_maintenance_command(self):
        out = StringIO()
        call_command("run_maintenance", stdout=out)
        self.assertIn("Maintenance complete", out.getvalue())

    def test_404_custom_page(self):
        self.client.force_login(self.emp)
        resp = self.client.get("/this-route-does-not-exist/")
        self.assertEqual(resp.status_code, 404)
