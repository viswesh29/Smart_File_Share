from datetime import timedelta

from django.test import TestCase
from django.urls import reverse

from access_control.models import FilePermission, GroupMembership, UserGroup
from access_control.services import can, invalidate_permission_cache
from accounts.models import CustomUser, UserProfile, UserRole
from core.clock import advance_minutes, now, reset_clock
from core.services import check_rate_limit
from data_structures.registry import registry
from file_manager.models import File
from security_monitor.models import SecurityEvent


class AuthAndRBACTests(TestCase):
    def setUp(self):
        reset_clock()
        registry.rate_limit_map.clear()
        registry.security_window_map.clear()
        invalidate_permission_cache()
        self.admin = CustomUser.objects.create_user(
            username="admin_u", email="admin@test.local", password="StrongPass!123", role=UserRole.ADMIN
        )
        self.manager = CustomUser.objects.create_user(
            username="mgr_u", email="mgr@test.local", password="StrongPass!123", role=UserRole.MANAGER
        )
        self.emp1 = CustomUser.objects.create_user(
            username="emp1", email="emp1@test.local", password="StrongPass!123", role=UserRole.EMPLOYEE
        )
        self.emp2 = CustomUser.objects.create_user(
            username="emp2", email="emp2@test.local", password="StrongPass!123", role=UserRole.EMPLOYEE
        )
        self.guest = CustomUser.objects.create_user(
            username="guest1", email="guest@test.local", password="StrongPass!123", role=UserRole.GUEST
        )
        for u in (self.admin, self.manager, self.emp1, self.emp2, self.guest):
            UserProfile.objects.create(user=u)

        self.emp1_file = File.objects.create(
            original_name="alpha.txt",
            stored_name="uuid_alpha.txt",
            storage_path="private_storage/uploads/uuid_alpha.txt",
            extension="txt",
            mime_type="text/plain",
            size_bytes=128,
            sha256_hash="a" * 64,
            owner=self.emp1,
        )

    def tearDown(self):
        reset_clock()

    def test_registration_creates_employee_by_default(self):
        resp = self.client.post("/auth/register/", {
            "username": "new_emp",
            "email": "new@test.local",
            "first_name": "New",
            "last_name": "Employee",
            "password1": "ComplexPass!987",
            "password2": "ComplexPass!987",
        })
        self.assertEqual(resp.status_code, 302)
        u = CustomUser.objects.get(username="new_emp")
        self.assertEqual(u.role, UserRole.EMPLOYEE)
        self.assertEqual(u.status, CustomUser.STATUS_ACTIVE)

    def test_failed_login_5_times_flags_security_event_without_banning(self):
        for _ in range(5):
            self.client.post("/auth/login/", {"username": "emp1", "password": "WrongPassword!"})
        self.emp1.refresh_from_db()
        self.assertEqual(self.emp1.failed_login_count, 5)
        self.assertEqual(self.emp1.status, CustomUser.STATUS_ACTIVE)
        self.assertTrue(
            SecurityEvent.objects.filter(user=self.emp1, event_type="repeated_failed_login").exists()
        )
        # User can still sign in with the right password (no automatic ban)
        ok = self.client.login(username="emp1", password="StrongPass!123")
        self.assertTrue(ok)

    def test_suspended_user_blocked_from_login(self):
        self.emp2.status = CustomUser.STATUS_SUSPENDED
        self.emp2.save()
        resp = self.client.post("/auth/login/", {"username": "emp2", "password": "StrongPass!123"})
        self.assertEqual(resp.status_code, 403)

    def test_admin_user_management_rbac(self):
        self.client.force_login(self.emp1)
        resp = self.client.get("/admin-panel/users/")
        self.assertEqual(resp.status_code, 403)

        self.client.force_login(self.admin)
        resp = self.client.get("/admin-panel/users/")
        self.assertEqual(resp.status_code, 200)
        resp2 = self.client.post(f"/admin-panel/users/{self.emp2.id}/update/", {
            "role": UserRole.MANAGER,
            "status": CustomUser.STATUS_ACTIVE,
            "quota_mb": "750",
        })
        self.assertEqual(resp2.status_code, 302)
        self.emp2.refresh_from_db()
        self.assertEqual(self.emp2.role, UserRole.MANAGER)
        self.assertEqual(self.emp2.storage_quota_bytes, 750 * 1024 * 1024)

    def test_permission_resolver_and_temporary_group_grants(self):
        self.assertTrue(can(self.admin, self.emp1_file, FilePermission.DELETE))
        self.assertTrue(can(self.emp1, self.emp1_file, FilePermission.READ))
        # Employee owner cannot share unless explicitly granted Share
        self.assertFalse(can(self.emp1, self.emp1_file, FilePermission.SHARE))
        self.assertFalse(can(self.emp2, self.emp1_file, FilePermission.READ))
        self.assertFalse(can(self.guest, self.emp1_file, FilePermission.UPLOAD))

        # Group temporary grant
        grp = UserGroup.objects.create(name="Engineering", created_by=self.admin)
        GroupMembership.objects.create(group=grp, user=self.emp2)
        perm = FilePermission.objects.create(
            file=self.emp1_file,
            group=grp,
            permission=FilePermission.DOWNLOAD,
            granted_by=self.admin,
            expires_at=now() + timedelta(minutes=30),
        )
        invalidate_permission_cache()
        self.assertTrue(can(self.emp2, self.emp1_file, FilePermission.DOWNLOAD))
        self.assertTrue(can(self.emp2, self.emp1_file, FilePermission.READ))  # implied by download
        self.assertFalse(can(self.emp2, self.emp1_file, FilePermission.DELETE))

        # Advance simulated clock past grant expiry
        advance_minutes(35)
        invalidate_permission_cache()
        self.assertFalse(can(self.emp2, self.emp1_file, FilePermission.DOWNLOAD))

        # Revoke test
        reset_clock()
        perm.expires_at = None
        perm.save()
        invalidate_permission_cache()
        self.assertTrue(can(self.emp2, self.emp1_file, FilePermission.DOWNLOAD))
        perm.is_revoked = True
        perm.save()
        invalidate_permission_cache()
        self.assertFalse(can(self.emp2, self.emp1_file, FilePermission.DOWNLOAD))

    def test_sliding_window_rate_limiter(self):
        for _ in range(3):
            ok, _, _ = check_rate_limit("test_bucket", max_requests=3, window_seconds=60)
            self.assertTrue(ok)
        ok, rem, retry = check_rate_limit("test_bucket", max_requests=3, window_seconds=60)
        self.assertFalse(ok)
        self.assertEqual(rem, 0)
        self.assertGreaterEqual(retry, 1)
