from collections import Counter, defaultdict
from datetime import timedelta
from typing import Dict, List

from django.db.models import Count, Q

from access_control.services import get_accessible_files
from analytics.models import ActivityLog
from core.clock import now
from data_structures.hashmap import HashMap
from data_structures.heap import MinHeap
from data_structures.sorting import merge_sort
from file_manager.models import File


def _jaccard(set_a: set, set_b: set) -> float:
    if not set_a and not set_b:
        return 0.0
    union = set_a | set_b
    return len(set_a & set_b) / len(union) if union else 0.0


def build_user_activity_profile(user) -> HashMap:
    """Build a HashMap user activity profile from ActivityLog rows."""
    profile = HashMap(initial_capacity=16)
    logs = ActivityLog.objects.filter(
        user=user, success=True, file__isnull=False
    ).select_related("file__category").prefetch_related("file__tags").order_by("-created_at")[:100]

    opened_ids = []
    tag_counts = Counter()
    cat_counts = Counter()
    for log in logs:
        if log.file_id not in opened_ids:
            opened_ids.append(log.file_id)
        if log.file and log.file.category_id:
            cat_counts[log.file.category_id] += 1
        if log.file:
            for t in log.file.tags.all():
                tag_counts[t.id] += 1

    profile.put("opened_file_ids", opened_ids)
    profile.put("top_tags", dict(tag_counts.most_common(10)))
    profile.put("top_categories", dict(cat_counts.most_common(5)))
    return profile


def get_related_files_for_file(user, target_file: File, limit: int = 4) -> List[dict]:
    """Classical Jaccard tag/category + co-access recommendations."""
    accessible = list(
        get_accessible_files(user).exclude(id=target_file.id).select_related("category").prefetch_related("tags")
    )
    target_tags = set(target_file.tags.values_list("id", flat=True))

    # Co-access: users who opened target_file also opened these files
    co_users = list(
        ActivityLog.objects.filter(file=target_file, success=True, user__isnull=False)
        .values_list("user_id", flat=True)
        .distinct()[:50]
    )
    co_counts = Counter(
        ActivityLog.objects.filter(user_id__in=co_users, file__isnull=False, success=True)
        .exclude(file=target_file)
        .values_list("file_id", flat=True)
    )

    scored = []
    for f in accessible:
        f_tags = set(f.tags.values_list("id", flat=True))
        jacc = _jaccard(target_tags, f_tags)
        cat_bonus = 0.35 if (f.category_id and f.category_id == target_file.category_id) else 0.0
        co_bonus = min(0.6, co_counts.get(f.id, 0) * 0.15)
        score = jacc + cat_bonus + co_bonus
        if score > 0:
            if co_counts.get(f.id, 0) > 0:
                reason = f"Users who opened {target_file.original_name} also opened this"
            elif jacc > 0:
                reason = f"Shares tags with {target_file.original_name} (Jaccard={jacc:.2f})"
            else:
                reason = f"Same category ({f.category.name})"
            scored.append({"file": f, "score": round(score, 3), "reason": reason})

    scored.sort(key=lambda x: (-x["score"], -x["file"].download_count))
    return scored[:limit]


def get_recommendations_for_user(user, limit: int = 8) -> dict:
    """Return personalized classical recommendations + HashMap profile snapshot."""
    profile_map = build_user_activity_profile(user)
    opened_ids = profile_map.get("opened_file_ids") or []
    top_tags = set((profile_map.get("top_tags") or {}).keys())
    top_cats = set((profile_map.get("top_categories") or {}).keys())

    accessible = list(
        get_accessible_files(user).select_related("category", "owner").prefetch_related("tags")
    )
    recs = []
    anchor_name = None
    if opened_ids:
        anchor = File.objects.filter(id=opened_ids[0]).first()
        anchor_name = anchor.original_name if anchor else None

    for f in accessible:
        f_tags = set(f.tags.values_list("id", flat=True))
        jacc = _jaccard(top_tags, f_tags)
        cat_match = 0.3 if f.category_id in top_cats else 0.0
        freq_score = min(0.5, (f.download_count + f.open_count) * 0.03)
        total = jacc + cat_match + freq_score
        if total > 0:
            if jacc > 0 and anchor_name:
                reason = f"Because you opened {anchor_name} (shared tags)"
            elif cat_match > 0 and f.category:
                reason = f"Matches your frequent category: {f.category.name}"
            else:
                reason = f"Frequently accessed ({f.open_count + f.download_count} interactions)"
            recs.append({"file": f, "score": round(total, 3), "reason": reason})

    recs.sort(key=lambda x: (-x["score"], -x["file"].updated_at.timestamp()))
    return {
        "recommendations": recs[:limit],
        "profile_snapshot": profile_map.snapshot(),
    }


def compute_popularity_ranking(
    files_qs,
    w_dl: float = 3.0,
    w_open: float = 1.0,
    w_share: float = 2.0,
    decay_days: float = 30.0,
    top_k: int = 5,
) -> dict:
    """Compute popularity scores using HashMap + Top-K MinHeap + Merge Sort."""
    current = now()
    score_map = HashMap(initial_capacity=32)
    scored_items = []
    top_heap = MinHeap(key=lambda item: item[0])

    files = list(files_qs.annotate(link_count=Count("sharing_links")))
    for f in files:
        age_days = max(0.0, (current - f.updated_at).total_seconds() / 86400.0)
        decay = 1.0 / (1.0 + (age_days / max(1.0, decay_days)))
        raw_score = (w_dl * f.download_count) + (w_open * f.open_count) + (w_share * f.link_count)
        final_score = round(raw_score * decay, 3)
        score_map.put(f.id, final_score)
        entry = {"file": f, "score": final_score, "shares": f.link_count}
        scored_items.append(entry)

        # Keep Top-K in MinHeap of size K
        if len(top_heap) < top_k:
            top_heap.push((final_score, f.id, entry))
        elif final_score > top_heap.peek()[0]:
            top_heap.extract_min()
            top_heap.push((final_score, f.id, entry))

    ranked, sort_stats = merge_sort(scored_items, key=lambda x: x["score"], reverse=True, record_trace=False)
    top_items = [x[2] for x in reversed(top_heap.to_sorted_list())]
    least_accessed = list(reversed(ranked))[:top_k]

    return {
        "top_k": top_items,
        "full_ranking": ranked,
        "least_accessed": least_accessed,
        "sort_stats": sort_stats,
        "score_map_snapshot": score_map.snapshot(),
    }


def get_trending_files(user, days: int = 7, limit: int = 6) -> List[dict]:
    """Files with highest activity growth in the last `days` compared to prior window."""
    current = now()
    recent_start = current - timedelta(days=days)
    prev_start = current - timedelta(days=days * 2)

    accessible_ids = set(get_accessible_files(user).values_list("id", flat=True))
    recent_counts = Counter(
        ActivityLog.objects.filter(file_id__in=accessible_ids, created_at__gte=recent_start)
        .values_list("file_id", flat=True)
    )
    prev_counts = Counter(
        ActivityLog.objects.filter(file_id__in=accessible_ids, created_at__gte=prev_start, created_at__lt=recent_start)
        .values_list("file_id", flat=True)
    )

    files_by_id = {f.id: f for f in File.objects.filter(id__in=recent_counts.keys()).select_related("owner", "category")}
    trending = []
    for fid, rec_cnt in recent_counts.items():
        if fid not in files_by_id:
            continue
        prev_cnt = prev_counts.get(fid, 0)
        growth = rec_cnt - prev_cnt
        trending.append({
            "file": files_by_id[fid],
            "recent_hits": rec_cnt,
            "previous_hits": prev_cnt,
            "growth": growth,
        })
    trending.sort(key=lambda x: (-x["growth"], -x["recent_hits"]))
    return trending[:limit]
