from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from access_control.services import get_accessible_files
from core.services import build_ds_inspector
from recommendations.services import compute_popularity_ranking, get_recommendations_for_user, get_trending_files


@login_required
def recommendations_view(request):
    w_dl = float(request.GET.get("w_dl", 3.0) or 3.0)
    w_open = float(request.GET.get("w_open", 1.0) or 1.0)
    w_share = float(request.GET.get("w_share", 2.0) or 2.0)
    decay_days = float(request.GET.get("decay_days", 30.0) or 30.0)

    accessible = get_accessible_files(request.user).select_related("owner", "category")
    rec_data = get_recommendations_for_user(request.user, limit=8)
    pop_data = compute_popularity_ranking(
        accessible, w_dl=w_dl, w_open=w_open, w_share=w_share, decay_days=decay_days, top_k=5
    )
    trending = get_trending_files(request.user, days=7, limit=6)
    most_downloaded = sorted(list(accessible), key=lambda f: f.download_count, reverse=True)[:5]

    ds_inspector = build_ds_inspector(
        structure="HashMap (Activity Profile) + Min-Heap (Top-K) + Merge Sort",
        feature="Classical Jaccard Recommendations & Weighted Popularity Ranking",
        time_complexity="O(N log K) Top-K Heap | O(N log N) Merge Sort | O(1) Profile HashMap",
        space_complexity="O(N) scores + O(K) heap",
        last_operation=f"Ranked {len(pop_data['full_ranking'])} files via Merge Sort ({pop_data['sort_stats']['comparisons']} comparisons)",
        state_obj={
            "user_profile": rec_data["profile_snapshot"],
            "weights": {"download": w_dl, "open": w_open, "share": w_share, "decay_days": decay_days},
            "top_k_count": len(pop_data["top_k"]),
        },
        lab_url="/lab/min-heap/",
    )
    return render(request, "recommendations/index.html", {
        "recommendations": rec_data["recommendations"],
        "trending": trending,
        "top_k": pop_data["top_k"],
        "full_ranking": pop_data["full_ranking"][:15],
        "least_accessed": pop_data["least_accessed"],
        "most_downloaded": most_downloaded,
        "w_dl": w_dl,
        "w_open": w_open,
        "w_share": w_share,
        "decay_days": decay_days,
        "ds_inspector": ds_inspector,
    })
