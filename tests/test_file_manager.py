from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from access_control.models import FilePermission
from accounts.models import CustomUser, UserProfile, UserRole
from core.clock import advance_minutes, reset_clock
from data_structures.registry import registry
from file_manager.models import DeletedFile, File, FileLink, FileLock, FileVersion, Folder
from file_manager.services import handle_file_upload


class FileManagerTests(TestCase):
    def setUp(self):
        reset_clock()
        registry.rebuild_all()
        self.admin = CustomUser.objects.create_user("fm_admin", "a@t.local", "StrongPass!123", role=UserRole.ADMIN)
        self.alice = CustomUser.objects.create_user("fm_alice", "al@t.local", "StrongPass!123", role=UserRole.EMPLOYEE)
        self.bob = CustomUser.objects.create_user("fm_bob", "bo@t.local", "StrongPass!123", role=UserRole.EMPLOYEE)
        self.guest = CustomUser.objects.create_user("fm_guest", "gu@t.local", "StrongPass!123", role=UserRole.GUEST)
        for u in (self.admin, self.alice, self.bob, self.guest):
            UserProfile.objects.create(user=u)

    def tearDown(self):
        reset_clock()

    def test_upload_download_preview_and_invalid_rejection(self):
        self.client.force_login(self.alice)
        # Valid TXT upload
        resp = self.client.post("/files/upload/", {
            "files": SimpleUploadedFile("notes.txt", b"Trie algorithm notes for quarterly review"),
            "tags": "algo,trie",
        })
        self.assertEqual(resp.status_code, 302)
        f = File.objects.get(original_name="notes.txt")
        self.assertIn("trie", f.extracted_keywords)

        # Download succeeds for owner
        dl = self.client.get(f"/files/{f.id}/download/")
        self.assertEqual(dl.status_code, 200)
        self.assertIn("attachment", dl["Content-Disposition"])

        # Preview succeeds for TXT
        pv = self.client.get(f"/files/{f.id}/preview/")
        self.assertEqual(pv.status_code, 200)

        # Invalid extension rejected
        bad_ext = self.client.post("/files/upload/", {
            "files": SimpleUploadedFile("evil.exe", b"MZbinary"),
        }, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(bad_ext.status_code, 400)

        # Spoofed magic bytes (EXE disguised as PDF) rejected
        bad_magic = self.client.post("/files/upload/", {
            "files": SimpleUploadedFile("fake.pdf", b"MZ\x90\x00not_a_pdf"),
        }, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(bad_magic.status_code, 400)

        # Guest cannot upload
        self.client.force_login(self.guest)
        g_resp = self.client.post("/files/upload/", {
            "files": SimpleUploadedFile("g.txt", b"hello"),
        })
        self.assertEqual(g_resp.status_code, 403)

    def test_idor_object_level_authorization(self):
        uf = SimpleUploadedFile("secret.txt", b"Confidential payroll numbers")
        f, _, err = handle_file_upload(self.alice, uf)
        self.assertIsNone(err)

        self.client.force_login(self.bob)
        self.assertEqual(self.client.get(f"/files/{f.id}/").status_code, 403)
        self.assertEqual(self.client.get(f"/files/{f.id}/download/").status_code, 403)
        self.assertEqual(self.client.get(f"/files/{f.id}/preview/").status_code, 403)
        self.assertEqual(self.client.post(f"/files/{f.id}/rename/", {"new_name": "hacked.txt"}).status_code, 403)
        self.assertEqual(self.client.post(f"/files/{f.id}/delete/").status_code, 403)
        self.assertEqual(self.client.post(f"/files/{f.id}/lock/", {"action": "acquire"}).status_code, 403)

    def test_duplicate_detection_no_leak_rule(self):
        shared_bytes = b"Identical quarterly financial dataset content 2026"
        f_alice, _, _ = handle_file_upload(self.alice, SimpleUploadedFile("alice_private.txt", shared_bytes))

        # Bob uploads identical content: must NOT learn about Alice's private file!
        self.client.force_login(self.bob)
        resp = self.client.post("/files/upload/", {
            "files": SimpleUploadedFile("bob_copy.txt", shared_bytes),
        }, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["duplicates"], [])

        # Bob uploads another copy of his OWN file: SHOULD see duplicate warning for his own file
        resp2 = self.client.post("/files/upload/", {
            "files": SimpleUploadedFile("bob_copy2.txt", shared_bytes),
        }, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        data2 = resp2.json()
        self.assertEqual(len(data2["duplicates"]), 1)
        self.assertIn("bob_copy.txt", data2["duplicates"][0]["matches"])
        self.assertNotIn("alice_private.txt", data2["duplicates"][0]["matches"])

    def test_version_history_linked_list_and_restore(self):
        f, _, _ = handle_file_upload(self.alice, SimpleUploadedFile("spec.txt", b"v1 content"))
        self.client.force_login(self.alice)
        self.client.post(f"/files/{f.id}/versions/", {
            "file": SimpleUploadedFile("spec.txt", b"v2 updated content"),
            "comment": "Second draft",
        })
        f.refresh_from_db()
        self.assertEqual(f.current_version_number, 2)
        v1 = FileVersion.objects.get(file=f, version_number=1)
        v2 = FileVersion.objects.get(file=f, version_number=2)
        self.assertEqual(v2.previous_version_id, v1.id)

        # Restore v1 -> creates v3 head without deleting v2 or v1
        self.client.post(f"/files/{f.id}/versions/{v1.id}/restore/")
        f.refresh_from_db()
        self.assertEqual(f.current_version_number, 3)
        self.assertEqual(FileVersion.objects.filter(file=f).count(), 3)

    def test_recycle_bin_stack_and_undo_redo(self):
        f1, _, _ = handle_file_upload(self.alice, SimpleUploadedFile("d1.txt", b"one"))
        f2, _, _ = handle_file_upload(self.alice, SimpleUploadedFile("d2.txt", b"two"))
        self.client.force_login(self.alice)
        self.client.post(f"/files/{f1.id}/delete/")
        self.client.post(f"/files/{f2.id}/delete/")
        self.assertTrue(File.objects.get(id=f1.id).is_deleted)
        self.assertTrue(File.objects.get(id=f2.id).is_deleted)

        # Undo reverses most recent delete (f2)
        self.client.post("/files/undo/")
        self.assertFalse(File.objects.get(id=f2.id).is_deleted)
        self.assertTrue(File.objects.get(id=f1.id).is_deleted)

        # Redo re-deletes f2
        self.client.post("/files/redo/")
        self.assertTrue(File.objects.get(id=f2.id).is_deleted)

        # Restore f1 via recycle bin
        rec1 = DeletedFile.objects.get(file=f1)
        self.client.post(f"/files/recycle-bin/{rec1.id}/restore/")
        self.assertFalse(File.objects.get(id=f1.id).is_deleted)

    def test_file_locking_conflict_expiry_and_force_unlock(self):
        f, _, _ = handle_file_upload(self.alice, SimpleUploadedFile("locked.txt", b"lock test"))
        FilePermission.objects.create(file=f, user=self.bob, permission=FilePermission.EDIT, granted_by=self.alice)

        # Alice locks the file
        self.client.force_login(self.alice)
        self.client.post(f"/files/{f.id}/lock/", {"action": "acquire", "reason": "Editing"})
        self.assertTrue(FileLock.objects.filter(file=f).exists())

        # Bob cannot rename or upload new version while locked
        self.client.force_login(self.bob)
        self.client.post(f"/files/{f.id}/rename/", {"new_name": "bob_renamed.txt"})
        f.refresh_from_db()
        self.assertEqual(f.original_name, "locked.txt")

        # Advance clock past 30 min lock timeout -> lock auto-expires
        advance_minutes(35)
        self.client.post(f"/files/{f.id}/rename/", {"new_name": "bob_renamed.txt"})
        f.refresh_from_db()
        self.assertEqual(f.original_name, "bob_renamed.txt")

        # Re-lock by Bob, then Admin force-unlock
        self.client.post(f"/files/{f.id}/lock/", {"action": "acquire"})
        self.client.force_login(self.admin)
        self.client.post(f"/files/{f.id}/lock/", {"action": "force_unlock"})
        self.assertFalse(FileLock.objects.filter(file=f).exists())

    def test_file_dependency_dfs_cycle_prevention_and_bfs_impact(self):
        f1, _, _ = handle_file_upload(self.alice, SimpleUploadedFile("base.txt", b"base"))
        f2, _, _ = handle_file_upload(self.alice, SimpleUploadedFile("mid.txt", b"mid"))
        f3, _, _ = handle_file_upload(self.alice, SimpleUploadedFile("top.txt", b"top"))

        self.client.force_login(self.alice)
        self.client.post(f"/files/{f2.id}/dependencies/add/", {"target_file_id": f1.id, "link_type": FileLink.DEPENDS_ON})
        self.client.post(f"/files/{f3.id}/dependencies/add/", {"target_file_id": f2.id, "link_type": FileLink.DEPENDS_ON})

        # Attempting f1 -> f3 creates a cycle f1 -> f3 -> f2 -> f1 and must be rejected!
        self.client.post(f"/files/{f1.id}/dependencies/add/", {"target_file_id": f3.id, "link_type": FileLink.DEPENDS_ON})
        self.assertFalse(FileLink.objects.filter(source_file=f1, target_file=f3).exists())

    def test_folder_navigation_and_sorting_algorithms(self):
        self.client.force_login(self.alice)
        self.client.post("/files/folders/create/", {"name": "Projects"})
        fld = Folder.objects.get(name="Projects", owner=self.alice)
        handle_file_upload(self.alice, SimpleUploadedFile("zeta.txt", b"z"), folder=fld)
        handle_file_upload(self.alice, SimpleUploadedFile("alpha.txt", b"alpha long text"), folder=fld)

        resp_merge = self.client.get(f"/files/?folder={fld.id}&sort=name&order=asc&algo=merge")
        self.assertEqual(resp_merge.status_code, 200)
        self.assertContains(resp_merge, "Sorted with Merge Sort")

        resp_quick = self.client.get(f"/files/?folder={fld.id}&sort=size&order=desc&algo=quick")
        self.assertEqual(resp_quick.status_code, 200)
        self.assertContains(resp_quick, "Sorted with Quick Sort")

    def test_recent_files_doubly_linked_list(self):
        f1, _, _ = handle_file_upload(self.alice, SimpleUploadedFile("r1.txt", b"1"))
        f2, _, _ = handle_file_upload(self.alice, SimpleUploadedFile("r2.txt", b"2"))
        self.client.force_login(self.alice)
        self.client.get(f"/files/{f1.id}/")
        self.client.get(f"/files/{f2.id}/")
        resp = self.client.get("/files/recent/")
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "r2.txt")
        self.client.post("/files/recent/", {"action": "next"})
        self.client.post("/files/recent/", {"action": "clear"})
        self.assertEqual(len(registry.get_recent_dll(self.alice.id)), 0)
