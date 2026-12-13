from datetime import timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from access_control.models import AccessRequest, FilePermission
from accounts.models import CustomUser, UserProfile, UserRole
from core.clock import advance_minutes, now, reset_clock
from data_structures.registry import registry
from file_manager.services import handle_file_upload
from sharing.models import SharingLink
from sharing.services import create_sharing_link, expire_due_links


class AccessAndSharingTests(TestCase):
    def setUp(self):
        reset_clock()
        registry.rebuild_all()
        self.admin = CustomUser.objects.create_user("as_admin", "a@t.local", "StrongPass!123", role=UserRole.ADMIN)
        self.mgr = CustomUser.objects.create_user("as_mgr", "m@t.local", "StrongPass!123", role=UserRole.MANAGER)
        self.emp = CustomUser.objects.create_user("as_emp", "e@t.local", "StrongPass!123", role=UserRole.EMPLOYEE)
        self.guest = CustomUser.objects.create_user("as_guest", "g@t.local", "StrongPass!123", role=UserRole.GUEST)
        for u in (self.admin, self.mgr, self.emp, self.guest):
            UserProfile.objects.create(user=u)
        self.mgr_file, _, _ = handle_file_upload(self.mgr, SimpleUploadedFile("roadmap.txt", b"Q3 roadmap"))

    def tearDown(self):
        reset_clock()

    def test_access_request_priority_queue_ordering_and_approval(self):
        self.client.force_login(self.emp)
        # Submit Low, Critical, Medium in that order
        self.client.post("/access/requests/", {
            "file_id": self.mgr_file.id, "requested_permission": "read", "priority": 4, "justification": "Low need"
        })
        self.client.post("/access/requests/", {
            "file_id": self.mgr_file.id, "requested_permission": "download", "priority": 1, "justification": "Urgent incident"
        })
        self.client.post("/access/requests/", {
            "file_id": self.mgr_file.id, "requested_permission": "read", "priority": 3, "justification": "Medium review"
        })

        # Manager sees Critical request first at heap root!
        self.client.force_login(self.mgr)
        resp = self.client.get("/access/requests/")
        self.assertEqual(resp.status_code, 200)
        next_req = resp.context["next_request"]
        self.assertEqual(next_req.priority, AccessRequest.PRIORITY_CRITICAL)
        self.assertTrue(next_req.is_emergency_flagged)

        # Approve Critical request -> next in queue becomes Medium (3)
        self.client.post(f"/access/requests/{next_req.id}/decide/", {
            "decision": "approve",
            "review_comment": "Approved for incident",
            "expires_hours": "12",
        })
        resp2 = self.client.get("/access/requests/")
        self.assertEqual(resp2.context["next_request"].priority, AccessRequest.PRIORITY_MEDIUM)

        # Employee now has download permission
        self.assertTrue(
            FilePermission.objects.filter(file=self.mgr_file, user=self.emp, permission="download", is_revoked=False).exists()
        )

    def test_guest_cannot_request_access_or_create_links(self):
        self.client.force_login(self.guest)
        self.assertEqual(
            self.client.post("/access/requests/", {"file_id": self.mgr_file.id, "priority": 3, "justification": "test"}).status_code,
            403,
        )
        self.assertEqual(
            self.client.post("/sharing/", {"file_id": self.mgr_file.id, "mode": "view", "hours": 10}).status_code,
            403,
        )

    def test_sharing_link_password_max_uses_revoke_and_min_heap_expiry(self):
        link = create_sharing_link(
            self.mgr_file,
            self.mgr,
            mode=SharingLink.MODE_DOWNLOAD,
            hours=2,
            max_uses=2,
            password="SecretLink!1",
        )

        # Anonymous / Guest opens link -> prompted for password
        self.client.logout()
        r1 = self.client.get(f"/s/{link.token}/")
        self.assertEqual(r1.status_code, 200)
        self.assertContains(r1, "Password Required")

        # Wrong password -> 403
        r_bad = self.client.post(f"/s/{link.token}/", {"password": "wrong"})
        self.assertEqual(r_bad.status_code, 403)

        # Right password -> 200
        r_ok = self.client.post(f"/s/{link.token}/", {"password": "SecretLink!1"})
        self.assertEqual(r_ok.status_code, 200)

        # Download twice (hits max_uses=2)
        self.assertEqual(self.client.get(f"/s/{link.token}/?action=download").status_code, 200)
        self.assertEqual(self.client.get(f"/s/{link.token}/?action=download").status_code, 200)
        # 3rd use -> exhausted (410)
        self.assertEqual(self.client.get(f"/s/{link.token}/").status_code, 410)

        # Test Min-Heap Expiry with Time Machine
        link2 = create_sharing_link(self.mgr_file, self.mgr, mode=SharingLink.MODE_VIEW, hours=1)
        self.assertEqual(expire_due_links(), 0)
        advance_minutes(65)
        self.assertGreaterEqual(expire_due_links(), 1)
        link2.refresh_from_db()
        self.assertTrue(link2.is_expired_marked)
        self.assertEqual(self.client.get(f"/s/{link2.token}/").status_code, 410)

        # Test QR code authorization (Employee without Manage cannot fetch Manager's QR)
        link3 = create_sharing_link(self.mgr_file, self.mgr, mode=SharingLink.MODE_VIEW, hours=10)
        self.client.force_login(self.emp)
        self.assertEqual(self.client.get(f"/s/{link3.token}/qr/").status_code, 403)
        self.client.force_login(self.mgr)
        qr_resp = self.client.get(f"/s/{link3.token}/qr/")
        self.assertEqual(qr_resp.status_code, 200)
        self.assertEqual(qr_resp["Content-Type"], "image/png")

        # Revoke test
        self.client.post(f"/sharing/{link3.id}/revoke/")
        link3.refresh_from_db()
        self.assertTrue(link3.is_revoked)
        self.assertEqual(self.client.get(f"/s/{link3.token}/").status_code, 410)
