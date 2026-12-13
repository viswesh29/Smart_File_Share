import hashlib
import io
import random
import uuid
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management.base import BaseCommand
from django.utils.text import slugify
from PIL import Image, ImageDraw

from access_control.models import AccessRequest, FilePermission, GroupMembership, UserGroup
from accounts.models import CustomUser, UserProfile, UserRole
from accounts.views import ensure_default_roles
from analytics.models import ActivityLog, StorageSnapshot
from core.clock import now, reset_clock
from core.models import SystemSetting
from data_structures.registry import registry
from file_manager.models import DeletedFile, File, FileCategory, FileComment, FileLink, FileTag, Folder
from file_manager.services import ensure_default_categories, handle_file_upload, soft_delete_file, upload_new_version
from notifications.models import Notification
from security_monitor.models import SecurityEvent
from sharing.models import SharingLink
from sharing.services import create_sharing_link


def _make_valid_pdf_bytes(title: str, body: str) -> bytes:
    """Create a minimal valid single-page PDF byte stream."""
    safe_text = f"{title} - {body}".replace("(", "[").replace(")", "]")
    content = f"BT /F1 12 Tf 50 750 Td ({safe_text}) Tj ET".encode("latin-1", errors="ignore")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(content)} >> stream\n".encode("ascii") + content + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for o in objs:
        offsets.append(len(out))
        out.extend(o)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii"))
    return bytes(out)


def _make_valid_png_bytes(label: str, color: tuple) -> bytes:
    img = Image.new("RGB", (320, 180), color=color)
    draw = ImageDraw.Draw(img)
    draw.text((20, 80), label[:32], fill=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class Command(BaseCommand):
    help = "Seed comprehensive demo dataset (idempotent; pass --reset to wipe and re-seed)."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Delete existing demo data before seeding.")

    def handle(self, *args, **options):
        reset_clock()
        if options.get("reset"):
            self.stdout.write("Resetting existing data...")
            ActivityLog.objects.all().delete()
            StorageSnapshot.objects.all().delete()
            SecurityEvent.objects.all().delete()
            Notification.objects.all().delete()
            SharingLink.objects.all().delete()
            AccessRequest.objects.all().delete()
            FilePermission.objects.all().delete()
            GroupMembership.objects.all().delete()
            UserGroup.objects.all().delete()
            FileLink.objects.all().delete()
            FileComment.objects.all().delete()
            DeletedFile.objects.all().delete()
            File.objects.all().delete()
            Folder.objects.all().delete()
            CustomUser.objects.filter(is_superuser=False).delete()
            CustomUser.objects.filter(username="admin").delete()
            for d in (settings.PRIVATE_UPLOADS_DIR, settings.PRIVATE_VERSIONS_DIR, settings.PRIVATE_ARCHIVE_DIR):
                for p in Path(d).glob("*"):
                    if p.is_file():
                        p.unlink(missing_ok=True)

        if CustomUser.objects.filter(username="admin").exists() and File.objects.count() >= 30 and not options.get("reset"):
            self.stdout.write(self.style.WARNING("Demo data already exists. Pass --reset to re-seed cleanly."))
            self._print_credentials()
            return

        roles = ensure_default_roles()
        ensure_default_categories()

        # 1. Create 10 demo users: 1 Admin, 2 Managers, 5 Employees, 2 Guests
        demo_users_spec = [
            ("admin", "admin@smartvault.local", "Admin@123", UserRole.ADMIN, "IT Security", "System Administrator"),
            ("manager_maya", "maya@smartvault.local", "Manager@123", UserRole.MANAGER, "Engineering", "Engineering Manager"),
            ("manager_raj", "raj@smartvault.local", "Manager@123", UserRole.MANAGER, "Finance", "Finance Lead"),
            ("emp_alice", "alice@smartvault.local", "Employee@123", UserRole.EMPLOYEE, "Engineering", "Backend Engineer"),
            ("emp_bob", "bob@smartvault.local", "Employee@123", UserRole.EMPLOYEE, "Engineering", "Data Analyst"),
            ("emp_carol", "carol@smartvault.local", "Employee@123", UserRole.EMPLOYEE, "Finance", "Financial Analyst"),
            ("emp_david", "david@smartvault.local", "Employee@123", UserRole.EMPLOYEE, "Operations", "Ops Coordinator"),
            ("emp_eve", "eve@smartvault.local", "Employee@123", UserRole.EMPLOYEE, "Operations", "Compliance Officer"),
            ("guest_1", "guest1@partner.local", "Guest@123", UserRole.GUEST, "External", "External Auditor"),
            ("guest_2", "guest2@partner.local", "Guest@123", UserRole.GUEST, "External", "Vendor Reviewer"),
        ]
        users = {}
        for uname, email, pwd, role_code, dept, title in demo_users_spec:
            user, created = CustomUser.objects.get_or_create(
                username=uname,
                defaults={
                    "email": email,
                    "role": role_code,
                    "role_ref": roles[role_code],
                    "status": CustomUser.STATUS_ACTIVE,
                    "storage_quota_bytes": 50 * 1024 * 1024,
                    "is_staff": role_code == UserRole.ADMIN,
                    "is_superuser": role_code == UserRole.ADMIN,
                },
            )
            if created:
                user.set_password(pwd)
                user.save()
            UserProfile.objects.get_or_create(user=user, defaults={"department": dept, "job_title": title})
            users[uname] = user

        # 2. Groups (3)
        eng_grp, _ = UserGroup.objects.get_or_create(name="Engineering", defaults={"description": "Core Engineering & Architecture", "created_by": users["manager_maya"]})
        fin_grp, _ = UserGroup.objects.get_or_create(name="Finance", defaults={"description": "Quarterly Budgets & Audits", "created_by": users["manager_raj"]})
        ops_grp, _ = UserGroup.objects.get_or_create(name="Operations", defaults={"description": "Ops & Incident Runbooks", "created_by": users["admin"]})

        for u_name in ("manager_maya", "emp_alice", "emp_bob"):
            GroupMembership.objects.get_or_create(group=eng_grp, user=users[u_name])
        for u_name in ("manager_raj", "emp_carol"):
            GroupMembership.objects.get_or_create(group=fin_grp, user=users[u_name])
        for u_name in ("admin", "emp_david", "emp_eve"):
            GroupMembership.objects.get_or_create(group=ops_grp, user=users[u_name])

        # 3. Nested Folders
        f_eng, _ = Folder.objects.get_or_create(name="Engineering Docs", owner=users["manager_maya"], parent=None)
        f_eng_arch, _ = Folder.objects.get_or_create(name="Architecture Specs", owner=users["manager_maya"], parent=f_eng)
        f_fin, _ = Folder.objects.get_or_create(name="Quarterly Reports", owner=users["manager_raj"], parent=None)
        f_ops, _ = Folder.objects.get_or_create(name="Runbooks", owner=users["emp_david"], parent=None)

        # 4. Programmatically generate ~40 mixed files
        rng = random.Random(2026)
        specs = [
            ("report_q3.pdf", "pdf", users["manager_raj"], f_fin, "finance,quarterly,audit", "Q3 revenue growth operating margin financial summary"),
            ("report_q4_draft.pdf", "pdf", users["emp_carol"], f_fin, "finance,q4,forecast", "Q4 forecast budget projection capital allocation"),
            ("architecture_blueprint.pdf", "pdf", users["manager_maya"], f_eng_arch, "architecture,system,ds", "Microservice trie heap graph data structure architecture"),
            ("security_policy_2026.pdf", "pdf", users["admin"], None, "security,policy,compliance", "Access control RBAC encryption audit retention policy"),
            ("onboarding_handbook.pdf", "pdf", users["emp_eve"], f_ops, "hr,onboarding,guide", "Employee onboarding security badge VPN handbook"),
            ("api_contract_v2.txt", "txt", users["emp_alice"], f_eng_arch, "api,backend,spec", "REST endpoint schema authentication rate limit token"),
            ("incident_runbook.txt", "txt", users["emp_david"], f_ops, "ops,incident,runbook", "Database failover latency triage recovery checklist"),
            ("release_notes_v2.txt", "txt", users["emp_alice"], f_eng, "release,changelog", "Release notes Trie autocomplete MinHeap expiry scheduler"),
            ("viva_prep_notes.txt", "txt", users["emp_bob"], f_eng, "algorithms,viva,notes", "MergeSort QuickSort BinarySearch Trie HashMap complexity"),
            ("audit_checklist.txt", "txt", users["emp_eve"], f_ops, "audit,compliance", "SOC2 access review permission expiration log verification"),
            ("monthly_expenses.csv", "csv", users["emp_carol"], f_fin, "finance,expenses,csv", "Department,Category,Amount\nEngineering,Cloud,4200\nFinance,Audit,1800\nOps,Infra,2300"),
            ("user_metrics_sample.csv", "csv", users["emp_bob"], f_eng, "analytics,metrics,csv", "Month,ActiveUsers,Uploads\n2026-07,120,45\n2026-08,145,62\n2026-09,180,88"),
            ("latency_benchmark.csv", "csv", users["emp_alice"], f_eng, "benchmark,performance", "N,MergeMs,QuickMs\n100,0.4,0.3\n1000,5.2,4.1\n10000,64.0,51.2"),
            ("network_diagram.png", "png", users["manager_maya"], f_eng_arch, "diagram,network", "Network Topology"),
            ("system_architecture.png", "png", users["admin"], None, "architecture,diagram", "SmartVault DS Engine"),
            ("dashboard_mockup.png", "png", users["emp_bob"], f_eng, "ui,design", "Enterprise UI Mockup"),
        ]

        # Expand to ~40 files across owners/types
        extra_topics = [
            ("sprint_retrospective", "txt", "emp_alice", f_eng, "agile,sprint"),
            ("vendor_sla", "pdf", "emp_eve", f_ops, "vendor,legal"),
            ("tax_summary", "csv", "emp_carol", f_fin, "finance,tax"),
            ("backup_manifest", "txt", "admin", None, "backup,ops"),
            ("schema_diagram", "png", "emp_bob", f_eng_arch, "database,schema"),
            ("budget_allocation", "csv", "manager_raj", f_fin, "budget,finance"),
            ("penetration_test", "pdf", "admin", None, "security,pentest"),
            ("disaster_recovery", "pdf", "emp_david", f_ops, "recovery,ops"),
            ("cache_tuning", "txt", "emp_alice", f_eng, "lru,performance"),
            ("data_retention", "txt", "emp_eve", f_ops, "compliance,archive"),
            ("q1_payroll", "csv", "emp_carol", f_fin, "payroll,finance"),
            ("q2_payroll", "csv", "emp_carol", f_fin, "payroll,finance"),
            ("ml_dataset_clean", "csv", "emp_bob", f_eng, "data,statistics"),
            ("access_matrix", "csv", "admin", None, "rbac,permissions"),
            ("logo_brand", "png", "manager_maya", f_eng, "brand,media"),
            ("release_poster", "png", "emp_david", f_ops, "release,media"),
            ("firewall_rules", "txt", "admin", None, "security,firewall"),
            ("storage_forecast", "txt", "manager_raj", f_fin, "storage,prediction"),
            ("deployment_guide", "pdf", "emp_david", f_ops, "deployment,ops"),
            ("code_review_std", "pdf", "manager_maya", f_eng, "standards,engineering"),
            ("customer_feedback", "csv", "emp_bob", None, "feedback,product"),
            ("compliance_q3", "pdf", "emp_eve", f_ops, "compliance,audit"),
        ]
        for base, ext, owner_key, fld, tgs in extra_topics:
            specs.append((f"{base}.{ext}", ext, users[owner_key], fld, tgs, f"{base} enterprise record {tgs} smartvault"))

        created_files = []
        current_time = now()
        for idx, (fname, ext, owner_obj, fld, tgs, body) in enumerate(specs):
            if ext == "pdf":
                content = _make_valid_pdf_bytes(fname, body)
            elif ext == "png":
                content = _make_valid_png_bytes(fname, (37 + (idx * 15) % 150, 99, 200))
            elif ext == "csv":
                content = (body if "\n" in body else f"Item,Note\n{fname},{body}").encode("utf-8")
            else:
                content = f"{fname}\n{'=' * 40}\n{body}\nGenerated for SmartVault DS demo.\n".encode("utf-8")

            uf = SimpleUploadedFile(fname, content)
            f_obj, _, err = handle_file_upload(owner_obj, uf, folder=fld, raw_tags=tgs, link_existing=False)
            if f_obj:
                # Spread timestamps over last 90 days for realistic storage prediction & archive suggestions
                age_days = rng.randint(1, 85)
                f_obj.created_at = current_time - timedelta(days=age_days)
                f_obj.last_accessed_at = current_time - timedelta(days=rng.randint(0, age_days))
                f_obj.download_count = rng.randint(0, 28)
                f_obj.open_count = rng.randint(1, 45)
                f_obj.save()
                created_files.append(f_obj)

        # Duplicate files (same SHA-256)
        if created_files:
            dup_src = created_files[0]
            dup_bytes = Path(dup_src.storage_path).read_bytes()
            dup_uf = SimpleUploadedFile("report_q3_copy.pdf", dup_bytes)
            handle_file_upload(users["manager_raj"], dup_uf, folder=f_fin, raw_tags="finance,duplicate", link_existing=True)

            dup_txt = created_files[5]
            dup_txt_bytes = Path(dup_txt.storage_path).read_bytes()
            handle_file_upload(users["emp_alice"], SimpleUploadedFile("api_contract_backup.txt", dup_txt_bytes), folder=f_eng, raw_tags="api,backup", link_existing=True)

        # Multiple versions on 3 files
        for f_target in created_files[:3]:
            v2_bytes = _make_valid_pdf_bytes(f_target.original_name, "Updated v2 revision with audit signoff")
            upload_new_version(f_target, f_target.owner, SimpleUploadedFile(f_target.original_name, v2_bytes), comment="v2 quarterly revision")
            v3_bytes = _make_valid_pdf_bytes(f_target.original_name, "Final v3 approved release")
            upload_new_version(f_target, f_target.owner, SimpleUploadedFile(f_target.original_name, v3_bytes), comment="v3 final signoff")

        # Soft-delete 2 files into Recycle Bin Stack
        if len(created_files) > 10:
            soft_delete_file(created_files[-1], created_files[-1].owner)
            soft_delete_file(created_files[-2], created_files[-2].owner)

        # File Dependencies (non-cyclic)
        if len(created_files) >= 6:
            FileLink.objects.get_or_create(source_file=created_files[1], target_file=created_files[0], link_type=FileLink.DEPENDS_ON, defaults={"created_by": users["manager_raj"]})
            FileLink.objects.get_or_create(source_file=created_files[2], target_file=created_files[5], link_type=FileLink.RELATED_TO, defaults={"created_by": users["manager_maya"]})
            FileComment.objects.create(file=created_files[0], author=users["admin"], content="Verified Q3 report checksums and access permissions.")
            FileComment.objects.create(file=created_files[0], author=users["manager_raj"], content="Ready for external auditor review via temporary link.")

        # Shared permissions (User, Group, Role)
        if len(created_files) >= 6:
            FilePermission.objects.get_or_create(file=created_files[0], group=fin_grp, permission=FilePermission.DOWNLOAD, granted_by=users["manager_raj"])
            FilePermission.objects.get_or_create(file=created_files[2], group=eng_grp, permission=FilePermission.EDIT, granted_by=users["manager_maya"])
            FilePermission.objects.get_or_create(file=created_files[3], role_name=UserRole.EMPLOYEE, permission=FilePermission.READ, granted_by=users["admin"])
            FilePermission.objects.get_or_create(file=created_files[5], user=users["emp_alice"], permission=FilePermission.SHARE, granted_by=users["manager_maya"])

        # Sharing Links (Active, Expiring soon, Expired, Revoked)
        if len(created_files) >= 5:
            create_sharing_link(created_files[0], users["manager_raj"], mode=SharingLink.MODE_DOWNLOAD, hours=48, max_uses=10)
            create_sharing_link(created_files[3], users["admin"], mode=SharingLink.MODE_VIEW, hours=12, password="DemoLink!1")
            exp_link = create_sharing_link(created_files[4], users["emp_eve"], mode=SharingLink.MODE_VIEW, hours=1)
            exp_link.expires_at = current_time - timedelta(hours=3)
            exp_link.is_expired_marked = True
            exp_link.save()
            rev_link = create_sharing_link(created_files[2], users["manager_maya"], mode=SharingLink.MODE_DOWNLOAD, hours=72)
            rev_link.is_revoked = True
            rev_link.save()

        # Access Requests across all 4 priorities
        req_specs = [
            (created_files[0], users["emp_bob"], FilePermission.DOWNLOAD, AccessRequest.PRIORITY_LOW, "Need Q3 figures for capacity chart."),
            (created_files[3], users["emp_david"], FilePermission.EDIT, AccessRequest.PRIORITY_CRITICAL, "Urgent compliance update required for security audit."),
            (created_files[2], users["emp_carol"], FilePermission.READ, AccessRequest.PRIORITY_MEDIUM, "Cross-team architecture review."),
            (created_files[10], users["emp_alice"], FilePermission.DOWNLOAD, AccessRequest.PRIORITY_HIGH, "Comparing cloud spend metrics for sprint."),
        ]
        for f_obj, req_u, perm, prio, just in req_specs:
            AccessRequest.objects.get_or_create(
                file=f_obj,
                requester=req_u,
                status=AccessRequest.STATUS_PENDING,
                defaults={
                    "requested_permission": perm,
                    "priority": prio,
                    "justification": just,
                    "is_emergency_flagged": prio == AccessRequest.PRIORITY_CRITICAL,
                },
            )

        # ~500 ActivityLog rows spread across 90 days and all hours (for Heatmap + Prediction)
        actions_pool = ["open", "download", "upload", "open", "download", "search", "link_created", "comment_added"]
        user_pool = [users["admin"], users["manager_maya"], users["manager_raj"], users["emp_alice"], users["emp_bob"], users["emp_carol"], users["emp_david"], users["emp_eve"]]
        bulk_logs = []
        for _ in range(500):
            d_off = rng.randint(0, 89)
            h_off = rng.randint(0, 23)
            m_off = rng.randint(0, 59)
            dt = current_time - timedelta(days=d_off, hours=h_off, minutes=m_off)
            act_user = rng.choice(user_pool)
            act_file = rng.choice(created_files)
            act_name = rng.choice(actions_pool)
            bulk_logs.append(ActivityLog(
                user=act_user,
                action=act_name,
                target_type="file",
                target_id=act_file.id,
                file=act_file,
                ip_address=f"10.0.1.{rng.randint(10, 99)}",
                success=True,
                created_at=dt,
            ))
        ActivityLog.objects.bulk_create(bulk_logs)

        # StorageSnapshots over 6 months for Least-Squares Prediction
        base_month = current_time.date().replace(day=1)
        for m_back in range(5, -1, -1):
            m_date = (base_month - timedelta(days=m_back * 30)).replace(day=1)
            StorageSnapshot.objects.update_or_create(
                month_date=m_date,
                defaults={
                    "total_bytes": (5 - m_back + 1) * 14 * 1024 * 1024 + rng.randint(100000, 900000),
                    "file_count": 8 + (5 - m_back) * 6,
                },
            )

        # Security Events
        SecurityEvent.objects.get_or_create(
            event_type="repeated_failed_login",
            user=users["emp_bob"],
            defaults={
                "severity": SecurityEvent.SEVERITY_HIGH,
                "description": "5 failed login attempts detected within 15 minutes (demo alert for Admin review).",
                "ip_address": "10.0.1.44",
                "status": SecurityEvent.STATUS_OPEN,
            },
        )
        SecurityEvent.objects.get_or_create(
            event_type="abnormal_download_burst",
            user=users["emp_david"],
            defaults={
                "severity": SecurityEvent.SEVERITY_MEDIUM,
                "description": "16 file downloads recorded in a 2-minute sliding window.",
                "ip_address": "10.0.1.78",
                "status": SecurityEvent.STATUS_OPEN,
            },
        )

        # Notifications
        Notification.objects.get_or_create(
            user=users["admin"],
            title="Welcome to SmartVault Demo",
            defaults={
                "notif_type": Notification.TYPE_SECURITY,
                "message": "2 open security alerts and 4 priority access requests are awaiting review.",
                "link_url": "/security/",
            },
        )
        Notification.objects.get_or_create(
            user=users["emp_alice"],
            title="Share Permission Granted",
            defaults={
                "notif_type": Notification.TYPE_PERMISSION,
                "message": "manager_maya granted you Share access on api_contract_v2.txt.",
                "link_url": f"/files/{created_files[5].id}/" if len(created_files) > 5 else "/files/",
            },
        )

        SystemSetting.objects.get_or_create(key="archive_inactive_days", defaults={"value": "30", "value_type": "int"})
        registry.rebuild_all()
        self.stdout.write(self.style.SUCCESS(f"Seeded {len(created_files)} primary files + duplicates, 10 users, 3 groups, and 500 activity logs."))
        self._print_credentials()

    def _print_credentials(self):
        self.stdout.write("\nDemo Credentials:")
        self.stdout.write("+----------------+---------------+----------+")
        self.stdout.write("| Username       | Password      | Role     |")
        self.stdout.write("+----------------+---------------+----------+")
        rows = [
            ("admin", "Admin@123", "Admin"),
            ("manager_maya", "Manager@123", "Manager"),
            ("manager_raj", "Manager@123", "Manager"),
            ("emp_alice", "Employee@123", "Employee"),
            ("emp_bob", "Employee@123", "Employee"),
            ("emp_carol", "Employee@123", "Employee"),
            ("emp_david", "Employee@123", "Employee"),
            ("emp_eve", "Employee@123", "Employee"),
            ("guest_1", "Guest@123", "Guest"),
            ("guest_2", "Guest@123", "Guest"),
        ]
        for u, p, r in rows:
            self.stdout.write(f"| {u:<14} | {p:<13} | {r:<8} |")
        self.stdout.write("+----------------+---------------+----------+\n")
