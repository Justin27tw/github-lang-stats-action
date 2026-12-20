import html
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

TOKEN = os.environ.get("GH_TOKEN", "").strip()
INCLUDE_PRIVATE = os.environ.get("INCLUDE_PRIVATE", "true").lower() == "true"
INCLUDE_FORKS = os.environ.get("INCLUDE_FORKS", "false").lower() == "true"
INCLUDE_ARCHIVED = os.environ.get("INCLUDE_ARCHIVED", "true").lower() == "true"
INCLUDE_COLLABORATOR = os.environ.get("INCLUDE_COLLABORATOR", "false").lower() == "true"
SHOW_REPO_COUNT = os.environ.get("SHOW_REPO_COUNT", "true").lower() == "true"
UI_LANG = os.environ.get("UI_LANG", "zh-TW").strip()
EXCLUDE_REPOS = {
    r.strip().lower() for r in os.environ.get("EXCLUDE_REPOS", "").split(",") if r.strip()
}

ENABLE_TRAFFIC = os.environ.get("ENABLE_TRAFFIC", "false").lower() == "true"
TRAFFIC_TOKEN = os.environ.get("TRAFFIC_TOKEN", "").strip() or TOKEN
TRAFFIC_INCLUDE_PRIVATE = os.environ.get("TRAFFIC_INCLUDE_PRIVATE", "false").lower() == "true"
TRAFFIC_SHOW_CLONES = os.environ.get("TRAFFIC_SHOW_CLONES", "true").lower() == "true"
TRAFFIC_HISTORY_RAW = os.environ.get("TRAFFIC_HISTORY_PATH", "").strip()

try:
    TOP_LIMIT = max(1, min(int(os.environ.get("TOP_LIMIT", "9")), 20))
except ValueError:
    TOP_LIMIT = 9

try:
    TZ_OFFSET = max(-12.0, min(float(os.environ.get("TIMEZONE_OFFSET", "8")), 14.0))
except ValueError:
    TZ_OFFSET = 8.0

README_RAW = os.environ.get("README_PATH", "README.md").strip() or "README.md"
ASSETS_RAW = os.environ.get("ASSETS_DIR", "assets").strip() or "assets"

START_MARKER = "<!-- LANG_STATS:START -->"
END_MARKER = "<!-- LANG_STATS:END -->"
GRAPHQL_URL = "https://api.github.com/graphql"
REST_BASE = "https://api.github.com"
API_VERSION = "2026-03-10"
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

I18N = {
    "zh-TW": {
        "title": "{user} 開發語言總佔比",
        "subtitle_with_count": "共統計 {repos} 個儲存庫・總計 {total}（依 bytes 加總）",
        "subtitle_no_count": "總程式碼量 {total}（依 bytes 加總）",
        "other": "其他 ({n})",
        "empty": "尚無可統計的語言資料",
        "updated": "最後更新：{ts} ({tz})",
        "traffic_title": "{user} 儲存庫流量總覽",
        "traffic_subtitle": "自 {since} 起累積・僅加總次數（不含不重複訪客）",
        "traffic_v14": "近 14 天瀏覽",
        "traffic_vtotal": "累積總瀏覽",
        "traffic_c14": "近 14 天 Clone",
        "traffic_ctotal": "累積 Clone",
        "traffic_trend_views": "近 14 天瀏覽趨勢",
        "traffic_trend_clones": "近 14 天 Clone 趨勢",
        "traffic_peak": "峰值 {val}",
        "traffic_img_alt": "儲存庫流量總覽統計",
        "traffic_summary": "展開查看流量數據表與計算說明",
        "traffic_col_metric": "流量指標",
        "traffic_col_14d": "近 14 天",
        "traffic_col_total": "累積總計（自 {since} 起）",
        "traffic_row_views": "瀏覽次數 (Views)",
        "traffic_row_clones": "Git Clone 次數",
        "traffic_note": "流量僅加總次數，不直接相加各儲存庫或每日不重複訪客數（避免重複計算）；GitHub API 僅保留最近 14 天，累積值係透過每日排程保存匿名加總紀錄計算。",
        "summary_with_count": "展開查看完整語言明細（共 {langs} 種語言／{repos} 個儲存庫）",
        "summary_no_count": "展開查看完整語言明細（共 {langs} 種語言）",
        "col_rank": "排名",
        "col_lang": "語言",
        "col_size": "程式碼量",
        "col_pct": "佔比",
        "col_repos": "儲存庫數",
        "footnote": "總計：**{total}**（依 GitHub Linguist 辨識之位元組數加總；四捨五入後總和可能微幅誤差 0.01%）。更新時間：{ts} ({tz})",
        "img_alt": "開發語言總佔比統計",
    },
    "en": {
        "title": "{user} Language Breakdown",
        "subtitle_with_count": "{repos} repositories counted • Total {total} (by bytes)",
        "subtitle_no_count": "Total code size {total} (by bytes)",
        "other": "Others ({n})",
        "empty": "No language data available yet",
        "updated": "Last updated: {ts} ({tz})",
        "traffic_title": "{user} Repository Traffic",
        "traffic_subtitle": "Cumulative since {since} • Total counts only (no uniques)",
        "traffic_v14": "14d Views",
        "traffic_vtotal": "Total Views",
        "traffic_c14": "14d Clones",
        "traffic_ctotal": "Total Clones",
        "traffic_trend_views": "14-Day Views Trend",
        "traffic_trend_clones": "14-Day Clones Trend",
        "traffic_peak": "Peak {val}",
        "traffic_img_alt": "Repository traffic overview",
        "traffic_summary": "View traffic data table & methodology",
        "traffic_col_metric": "Traffic Metric",
        "traffic_col_14d": "Last 14 Days",
        "traffic_col_total": "Cumulative (since {since})",
        "traffic_row_views": "Views",
        "traffic_row_clones": "Git Clones",
        "traffic_note": "Only total counts are aggregated; unique visitors are intentionally omitted to avoid double-counting across repos or days. Since GitHub retains only 14 days, totals accumulate via anonymized daily snapshots.",
        "summary_with_count": "View full language breakdown ({langs} languages / {repos} repositories)",
        "summary_no_count": "View full language breakdown ({langs} languages)",
        "col_rank": "Rank",
        "col_lang": "Language",
        "col_size": "Size",
        "col_pct": "Share",
        "col_repos": "Repos",
        "footnote": "Total: **{total}** (aggregated from GitHub Linguist bytes; percentages may differ slightly from 100% due to rounding). Updated: {ts} ({tz})",
        "img_alt": "Total languages usage statistics",
    },
}

QUERY = """
query (
  $cursor: String
  $isFork: Boolean
  $privacy: RepositoryPrivacy
  $affiliations: [RepositoryAffiliation!]
) {
  viewer {
    login
    repositories(
      first: 100
      after: $cursor
      affiliations: $affiliations
      isFork: $isFork
      privacy: $privacy
      orderBy: { field: UPDATED_AT, direction: DESC }
    ) {
      pageInfo {
        hasNextPage
        endCursor
      }
      nodes {
        name
        nameWithOwner
        isPrivate
        isArchived
        languages(first: 100, orderBy: { field: SIZE, direction: DESC }) {
          edges {
            size
            node {
              name
              color
            }
          }
        }
      }
    }
  }
}
"""


def safe_workspace_path(raw_path: str) -> Path:
    root = Path.cwd().resolve()
    target = (root / raw_path).resolve()
    if target != root and root not in target.parents:
        raise ValueError("設定的輸出路徑必須位於儲存庫目錄內。")
    return target


def format_tz_label(offset: float) -> str:
    sign = "+" if offset >= 0 else "-"
    abs_val = abs(offset)
    if abs_val.is_integer():
        return f"UTC{sign}{int(abs_val)}"
    return f"UTC{sign}{abs_val:g}"


def format_count(n: int) -> str:
    return f"{max(0, int(n)):,}"


def kpi_font_size(val_str: str, wide: bool = False) -> int:
    n = len(val_str)
    if wide:
        return 24 if n <= 10 else 20
    if n <= 6:
        return 22
    if n <= 8:
        return 18
    return 15


def fetch_viewer_repos(token: str, include_private_repos: bool) -> tuple[str, list[dict]]:
    repos: list[dict] = []
    seen: set[str] = set()
    cursor = None
    viewer_login = ""

    affiliations = (
        ["OWNER", "COLLABORATOR", "ORGANIZATION_MEMBER"]
        if INCLUDE_COLLABORATOR
        else ["OWNER"]
    )
    is_fork_filter = None if INCLUDE_FORKS else False
    privacy_filter = None if include_private_repos else "PUBLIC"

    while True:
        payload = {
            "query": QUERY,
            "variables": {
                "cursor": cursor,
                "isFork": is_fork_filter,
                "privacy": privacy_filter,
                "affiliations": affiliations,
            },
        }
        req = urllib.request.Request(
            GRAPHQL_URL,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "User-Agent": "github-lang-stats-action/1.2",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                result = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raise RuntimeError(
                f"GitHub API 請求失敗 (HTTP {e.code})，請確認 Token 是否有效且未過期。"
            ) from None
        except urllib.error.URLError as e:
            raise RuntimeError(f"網路連線失敗：{e.reason}") from None

        if result.get("errors"):
            err_types = sorted({str(err.get("type", "ERROR")) for err in result["errors"]})
            raise RuntimeError(
                f"GraphQL 回傳錯誤 ({', '.join(err_types)})，請確認 Token 權限設定。"
            )

        viewer = (result.get("data") or {}).get("viewer")
        if not viewer:
            raise RuntimeError("無法取得 viewer 資料，請確認 Token 權限是否正確。")

        viewer_login = viewer.get("login") or viewer_login
        conn = viewer.get("repositories") or {}
        for node in conn.get("nodes") or []:
            if not node:
                continue
            key = (node.get("nameWithOwner") or node.get("name") or "").lower()
            if key and key in seen:
                continue
            if key:
                seen.add(key)
            repos.append(node)

        page_info = conn.get("pageInfo") or {}
        if not page_info.get("hasNextPage"):
            break
        cursor = page_info.get("endCursor")

    return viewer_login, repos


def rest_get(path: str, token: str) -> tuple[int, object | None, dict[str, str]]:
    req = urllib.request.Request(
        f"{REST_BASE}{path}",
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": API_VERSION,
            "User-Agent": "github-lang-stats-action/1.2",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            headers = {k.lower(): v for k, v in resp.headers.items()}
            raw = resp.read().decode("utf-8")
            return resp.status, (json.loads(raw) if raw.strip() else None), headers
    except urllib.error.HTTPError as e:
        headers = {k.lower(): v for k, v in (e.headers.items() if e.headers else [])}
        return e.code, None, headers
    except urllib.error.URLError:
        return 0, None, {}


def load_traffic_history(history_path: Path) -> dict:
    if not history_path.exists():
        return {}
    try:
        data = json.loads(history_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        print("::warning::既有的 traffic-history.json 無法解析，將重新建立紀錄。")
        return {}


def build_traffic_summary(history: dict) -> dict | None:
    daily_views_raw = history.get("daily_views")
    daily_clones_raw = history.get("daily_clones")
    if not isinstance(daily_views_raw, dict) and not isinstance(daily_clones_raw, dict):
        return None
    dv = (
        {str(k): max(0, int(v)) for k, v in daily_views_raw.items() if DATE_RE.match(str(k))}
        if isinstance(daily_views_raw, dict)
        else {}
    )
    dc = (
        {str(k): max(0, int(v)) for k, v in daily_clones_raw.items() if DATE_RE.match(str(k))}
        if isinstance(daily_clones_raw, dict)
        else {}
    )
    all_dates = sorted(set(dv.keys()) | set(dc.keys()))
    since = str(history.get("tracking_since") or (all_dates[0] if all_dates else ""))
    if not since:
        return None
    return {
        "tracking_since": since,
        "last_14d_views": max(0, int(history.get("last_14d_views") or 0)),
        "total_views": sum(dv.values()),
        "last_14d_clones": max(0, int(history.get("last_14d_clones") or 0)),
        "total_clones": sum(dc.values()),
        "show_clones": TRAFFIC_SHOW_CLONES,
        "daily_views": dv,
        "daily_clones": dc,
    }


def collect_traffic(
    repos: list[dict],
    traffic_token: str,
    history_path: Path,
    updated_at: str,
) -> dict | None:
    current_scope = (
        f"priv={int(TRAFFIC_INCLUDE_PRIVATE)}|fork={int(INCLUDE_FORKS)}"
        f"|arch={int(INCLUDE_ARCHIVED)}|collab={int(INCLUDE_COLLABORATOR)}"
    )
    today_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    raw_history = load_traffic_history(history_path)
    scope_changed = bool(raw_history) and raw_history.get("scope") != current_scope
    if scope_changed:
        print("::warning::Traffic 統計範圍設定已變更，將以新範圍重新累計歷史紀錄。")
        history: dict = {
            "version": 1,
            "scope": current_scope,
            "tracking_since": today_utc,
            "last_14d_views": 0,
            "last_14d_clones": 0,
            "daily_views": {},
            "daily_clones": {},
        }
    else:
        history = {
            "version": 1,
            "scope": current_scope,
            "tracking_since": str(raw_history.get("tracking_since") or ""),
            "last_14d_views": max(0, int(raw_history.get("last_14d_views") or 0)),
            "last_14d_clones": max(0, int(raw_history.get("last_14d_clones") or 0)),
            "daily_views": dict(raw_history.get("daily_views") or {}),
            "daily_clones": dict(raw_history.get("daily_clones") or {}),
        }

    fallback = None if scope_changed else build_traffic_summary(raw_history)

    eligible_repos: list[str] = []
    for repo in repos:
        if not TRAFFIC_INCLUDE_PRIVATE and repo.get("isPrivate"):
            continue
        if not INCLUDE_ARCHIVED and repo.get("isArchived"):
            continue
        short_name = (repo.get("name") or "").lower()
        full_name_raw = str(repo.get("nameWithOwner") or "")
        if not full_name_raw:
            continue
        if short_name in EXCLUDE_REPOS or full_name_raw.lower() in EXCLUDE_REPOS:
            continue
        eligible_repos.append(full_name_raw)

    if not eligible_repos:
        return fallback

    run_daily_views: dict[str, int] = defaultdict(int)
    run_daily_clones: dict[str, int] = defaultdict(int)
    run_last_14d_views = 0
    run_last_14d_clones = 0
    ok_views = 0
    ok_clones = 0
    denied_count = 0
    error_count = 0
    clones_incomplete = False
    aborted = False

    for full_name in eligible_repos:
        status_v, views_data, headers_v = rest_get(
            f"/repos/{full_name}/traffic/views", traffic_token
        )
        if status_v == 401:
            print("::warning::Traffic Token 驗證失敗 (HTTP 401)，已略過本次流量更新。")
            aborted = True
            break
        if status_v == 429 or (status_v == 403 and headers_v.get("x-ratelimit-remaining") == "0"):
            print("::warning::已觸發 GitHub REST API 速率限制，已略過本次流量更新以免覆蓋歷史資料。")
            aborted = True
            break
        if status_v == 403:
            denied_count += 1
            clones_incomplete = True
            time.sleep(0.05)
            continue
        if status_v == 200 and isinstance(views_data, dict):
            ok_views += 1
            run_last_14d_views += max(0, int(views_data.get("count") or 0))
            for item in views_data.get("views") or []:
                day = str(item.get("timestamp") or "")[:10]
                if DATE_RE.match(day):
                    cnt = max(0, int(item.get("count") or 0))
                    if cnt > 0:
                        run_daily_views[day] += cnt
        elif status_v not in (204, 404):
            error_count += 1
            clones_incomplete = True

        if TRAFFIC_SHOW_CLONES:
            status_c, clones_data, headers_c = rest_get(
                f"/repos/{full_name}/traffic/clones", traffic_token
            )
            if status_c == 401:
                print("::warning::Traffic Token 驗證失敗 (HTTP 401)，已略過本次流量更新。")
                aborted = True
                break
            if status_c == 429 or (status_c == 403 and headers_c.get("x-ratelimit-remaining") == "0"):
                print("::warning::已觸發 GitHub REST API 速率限制，已略過本次流量更新以免覆蓋歷史資料。")
                aborted = True
                break
            if status_c == 200 and isinstance(clones_data, dict):
                ok_clones += 1
                run_last_14d_clones += max(0, int(clones_data.get("count") or 0))
                for item in clones_data.get("clones") or []:
                    day = str(item.get("timestamp") or "")[:10]
                    if DATE_RE.match(day):
                        cnt = max(0, int(item.get("count") or 0))
                        if cnt > 0:
                            run_daily_clones[day] += cnt
            elif status_c == 403:
                clones_incomplete = True
            elif status_c not in (204, 404):
                clones_incomplete = True

        time.sleep(0.05)

    if aborted:
        return fallback

    if ok_views == 0 and denied_count > 0:
        print(
            "::warning::無法讀取任何儲存庫的 Traffic 資料（權限不足）。"
            "請確認用於 Traffic 的 Fine-grained PAT 已開啟 Administration: Read-only 權限。"
        )
        return fallback

    if ok_views == 0 and error_count > 0:
        print("::warning::Traffic API 請求暫時失敗，已保留既有歷史資料。")
        return fallback

    daily_views: dict[str, int] = {
        k: max(0, int(v)) for k, v in history["daily_views"].items() if DATE_RE.match(str(k))
    }
    daily_clones: dict[str, int] = {
        k: max(0, int(v)) for k, v in history["daily_clones"].items() if DATE_RE.match(str(k))
    }

    for day, cnt in run_daily_views.items():
        daily_views[day] = max(daily_views.get(day, 0), cnt)
    if TRAFFIC_SHOW_CLONES and ok_clones > 0:
        for day, cnt in run_daily_clones.items():
            daily_clones[day] = max(daily_clones.get(day, 0), cnt)

    daily_views = dict(sorted((k, v) for k, v in daily_views.items() if v > 0))
    daily_clones = dict(sorted((k, v) for k, v in daily_clones.items() if v > 0))

    all_dates = sorted(set(daily_views.keys()) | set(daily_clones.keys()))
    tracking_since = all_dates[0] if all_dates else (history["tracking_since"] or today_utc)

    views_complete = denied_count == 0 and error_count == 0
    last_14d_views = (
        run_last_14d_views
        if views_complete
        else max(history["last_14d_views"], run_last_14d_views)
    )
    if TRAFFIC_SHOW_CLONES and ok_clones > 0:
        last_14d_clones = (
            run_last_14d_clones
            if (views_complete and not clones_incomplete)
            else max(history["last_14d_clones"], run_last_14d_clones)
        )
    else:
        last_14d_clones = history["last_14d_clones"]

    new_history = {
        "version": 1,
        "scope": current_scope,
        "tracking_since": tracking_since,
        "updated_at": updated_at,
        "last_14d_views": last_14d_views,
        "last_14d_clones": last_14d_clones,
        "daily_views": daily_views,
        "daily_clones": daily_clones,
    }
    history_path.parent.mkdir(parents=True, exist_ok=True)
    history_path.write_text(
        json.dumps(new_history, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    if denied_count > 0 or error_count > 0:
        print(
            "::warning::部分儲存庫的 Traffic 資料因權限不足或連線錯誤而略過，"
            "請確認 Token 權限設定（已避免覆蓋既有歷史數值）。"
        )

    return build_traffic_summary(new_history)


def aggregate_languages(repos: list[dict]) -> tuple[list[dict], int, int]:
    lang_bytes: dict[str, int] = defaultdict(int)
    lang_repos: dict[str, int] = defaultdict(int)
    lang_colors: dict[str, str] = {}
    counted_repos = 0

    for repo in repos:
        if not INCLUDE_PRIVATE and repo.get("isPrivate"):
            continue
        if not INCLUDE_ARCHIVED and repo.get("isArchived"):
            continue

        short_name = (repo.get("name") or "").lower()
        full_name = (repo.get("nameWithOwner") or "").lower()
        if short_name in EXCLUDE_REPOS or full_name in EXCLUDE_REPOS:
            continue

        edges = (repo.get("languages") or {}).get("edges") or []
        if not edges:
            continue

        counted_repos += 1
        for edge in edges:
            size = int(edge.get("size") or 0)
            if size <= 0:
                continue
            node = edge.get("node") or {}
            name = str(node.get("name") or "Unknown")
            color = str(node.get("color") or "#8b949e")
            if not re.fullmatch(r"#[0-9a-fA-F]{3,8}", color):
                color = "#8b949e"
            lang_bytes[name] += size
            lang_repos[name] += 1
            lang_colors[name] = color

    total_bytes = sum(lang_bytes.values())
    stats = [
        {
            "name": name,
            "bytes": size,
            "pct": (size / total_bytes * 100.0) if total_bytes > 0 else 0.0,
            "repos": lang_repos[name],
            "color": lang_colors[name],
        }
        for name, size in sorted(lang_bytes.items(), key=lambda x: x[1], reverse=True)
    ]
    return stats, total_bytes, counted_repos


def format_bytes(size: int) -> str:
    if size >= 1024 * 1024:
        return f"{size / (1024 * 1024):.2f} MB"
    if size >= 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size} B"


def format_pct(pct: float) -> str:
    if 0 < pct < 0.01:
        return "<0.01%"
    return f"{pct:.2f}%"


def render_languages_svg(
    stats: list[dict],
    total_bytes: int,
    counted_repos: int,
    username: str,
    updated_at: str,
    tz_label: str,
    theme: str,
    t: dict[str, str],
) -> str:
    if theme == "dark":
        bg, border, title_c, sub_c, text_c, track_c = (
            "#0d1117", "#30363d", "#e6edf3", "#8b949e", "#c9d1d9", "#21262d"
        )
    else:
        bg, border, title_c, sub_c, text_c, track_c = (
            "#ffffff", "#d0d7de", "#1f2328", "#656d76", "#1f2328", "#eaeef2"
        )

    width = 560
    pad_x = 24
    bar_w = width - pad_x * 2
    bar_y = 68
    bar_h = 12
    font_family = "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'Noto Sans TC', 'Microsoft JhengHei', sans-serif"

    title_text = html.escape(t["title"].format(user=username), quote=True)
    if SHOW_REPO_COUNT:
        sub_text = html.escape(
            t["subtitle_with_count"].format(repos=counted_repos, total=format_bytes(total_bytes)),
            quote=True,
        )
    else:
        sub_text = html.escape(
            t["subtitle_no_count"].format(total=format_bytes(total_bytes)),
            quote=True,
        )

    card_items = list(stats[:TOP_LIMIT])
    if len(stats) > TOP_LIMIT:
        rest = stats[TOP_LIMIT:]
        rest_bytes = sum(x["bytes"] for x in rest)
        rest_pct = (rest_bytes / total_bytes * 100.0) if total_bytes > 0 else 0.0
        card_items.append({
            "name": t["other"].format(n=len(rest)),
            "bytes": rest_bytes,
            "pct": rest_pct,
            "color": "#8b949e",
        })

    bar_rects = []
    cur_x = float(pad_x)
    if total_bytes > 0:
        for idx, item in enumerate(card_items):
            seg_w = (item["bytes"] / total_bytes) * bar_w
            if idx == len(card_items) - 1:
                seg_w = (pad_x + bar_w) - cur_x
            if seg_w > 0:
                bar_rects.append(
                    f'<rect x="{cur_x:.2f}" y="{bar_y}" width="{seg_w:.2f}" '
                    f'height="{bar_h}" fill="{html.escape(item["color"], quote=True)}" />'
                )
                cur_x += seg_w

    cols = 2
    col_w = bar_w / cols
    legend_start_y = 108
    row_h = 26
    legend_els = []

    if not card_items:
        rows = 1
        legend_els.append(
            f'<text x="{pad_x}" y="{legend_start_y}" fill="{sub_c}" font-size="13">'
            f'{html.escape(t["empty"], quote=True)}</text>'
        )
    else:
        rows = math.ceil(len(card_items) / cols)
        for i, item in enumerate(card_items):
            col = i % cols
            row = i // cols
            x = pad_x + col * col_w
            y = legend_start_y + row * row_h
            safe_name = html.escape(item["name"], quote=True)
            safe_pct = html.escape(format_pct(item["pct"]), quote=True)
            safe_color = html.escape(item["color"], quote=True)
            legend_els.append(
                f'<circle cx="{x + 5:.1f}" cy="{y - 4:.1f}" r="5" fill="{safe_color}" />'
                f'<text x="{x + 17:.1f}" y="{y:.1f}" fill="{text_c}" font-size="13" font-weight="500">{safe_name}</text>'
                f'<text x="{x + col_w - 18:.1f}" y="{y:.1f}" fill="{sub_c}" font-size="13" text-anchor="end">{safe_pct}</text>'
            )

    footer_y = legend_start_y + rows * row_h + 12
    height = footer_y + 18
    footer_text = html.escape(t["updated"].format(ts=updated_at, tz=tz_label), quote=True)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="{title_text}">
  <defs>
    <clipPath id="bar-clip">
      <rect x="{pad_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="6" />
    </clipPath>
  </defs>
  <rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="12" fill="{bg}" stroke="{border}" />
  <text x="{pad_x}" y="32" fill="{title_c}" font-size="16" font-weight="700" font-family="{font_family}">{title_text}</text>
  <text x="{pad_x}" y="53" fill="{sub_c}" font-size="12" font-family="{font_family}">{sub_text}</text>
  <rect x="{pad_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="6" fill="{track_c}" />
  <g clip-path="url(#bar-clip)">
    {"".join(bar_rects)}
  </g>
  <g font-family="{font_family}">
    {"".join(legend_els)}
  </g>
  <text x="{pad_x}" y="{footer_y}" fill="{sub_c}" font-size="11" font-family="{font_family}">{footer_text}</text>
</svg>
"""


def render_mini_bar_chart(
    x: float,
    top_y: float,
    chart_w: float,
    chart_h: float,
    title: str,
    days: list[str],
    series: dict[str, int],
    accent: str,
    track_c: str,
    text_c: str,
    sub_c: str,
    border: str,
    peak_label: str,
) -> str:
    values = [max(0, int(series.get(d, 0))) for d in days]
    max_val = max(values) if values else 0
    n = max(1, len(days))
    slot_w = chart_w / n
    bar_inner_w = max(4.0, slot_w * 0.64)
    base_y = top_y + chart_h

    parts = [
        f'<circle cx="{x + 4:.1f}" cy="{top_y - 16:.1f}" r="3.5" fill="{accent}" />',
        f'<text x="{x + 12:.1f}" y="{top_y - 12:.1f}" fill="{text_c}" font-size="11.5" font-weight="600">{html.escape(title, quote=True)}</text>',
        f'<text x="{x + chart_w:.1f}" y="{top_y - 12:.1f}" fill="{sub_c}" font-size="10.5" text-anchor="end">{html.escape(peak_label.format(val=format_count(max_val)), quote=True)}</text>',
        f'<line x1="{x:.1f}" y1="{base_y:.1f}" x2="{x + chart_w:.1f}" y2="{base_y:.1f}" stroke="{border}" stroke-width="1" />',
    ]

    for i, (day, val) in enumerate(zip(days, values)):
        bx = x + i * slot_w + (slot_w - bar_inner_w) / 2
        if max_val > 0 and val > 0:
            bh = max(4.0, (val / max_val) * (chart_h - 4))
            fill = accent
            opacity = f"{0.45 + 0.55 * (val / max_val):.2f}"
        else:
            bh = 2.0
            fill = track_c
            opacity = "1"
        by = base_y - bh
        tooltip = html.escape(f"{day}: {format_count(val)}", quote=True)
        parts.append(
            f'<rect x="{bx:.2f}" y="{by:.2f}" width="{bar_inner_w:.2f}" height="{bh:.2f}" '
            f'rx="2" fill="{fill}" fill-opacity="{opacity}"><title>{tooltip}</title></rect>'
        )

    if days:
        start_lbl = f"{days[0][5:7]}/{days[0][8:10]}"
        end_lbl = f"{days[-1][5:7]}/{days[-1][8:10]}"
        parts.append(
            f'<text x="{x:.1f}" y="{base_y + 15:.1f}" fill="{sub_c}" font-size="10">{start_lbl}</text>'
            f'<text x="{x + chart_w:.1f}" y="{base_y + 15:.1f}" fill="{sub_c}" font-size="10" text-anchor="end">{end_lbl}</text>'
        )
    return "".join(parts)


def render_traffic_svg(
    traffic: dict,
    username: str,
    updated_at: str,
    tz_label: str,
    theme: str,
    t: dict[str, str],
) -> str:
    if theme == "dark":
        bg, border, title_c, sub_c, text_c, track_c, box_bg, views_c, clones_c = (
            "#0d1117", "#30363d", "#e6edf3", "#8b949e", "#c9d1d9",
            "#21262d", "#161b22", "#58a6ff", "#3fb950",
        )
    else:
        bg, border, title_c, sub_c, text_c, track_c, box_bg, views_c, clones_c = (
            "#ffffff", "#d0d7de", "#1f2328", "#656d76", "#1f2328",
            "#eaeef2", "#f6f8fa", "#0969da", "#1a7f37",
        )

    width = 560
    height = 272
    pad_x = 24
    inner_w = width - pad_x * 2
    font_family = "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'Noto Sans TC', 'Microsoft JhengHei', sans-serif"

    title_text = html.escape(t["traffic_title"].format(user=username), quote=True)
    sub_text = html.escape(t["traffic_subtitle"].format(since=traffic["tracking_since"]), quote=True)

    # KPI 方塊（藍：瀏覽量／綠：Clone）
    metrics = [
        (t["traffic_v14"], format_count(traffic["last_14d_views"]), views_c),
        (t["traffic_vtotal"], format_count(traffic["total_views"]), views_c),
    ]
    if traffic["show_clones"]:
        metrics.extend([
            (t["traffic_c14"], format_count(traffic["last_14d_clones"]), clones_c),
            (t["traffic_ctotal"], format_count(traffic["total_clones"]), clones_c),
        ])

    wide = not traffic["show_clones"]
    gap = 10
    box_w = (inner_w - gap * (len(metrics) - 1)) / len(metrics)
    box_y = 68
    box_h = 68
    kpi_els = []
    for idx, (label, val, accent) in enumerate(metrics):
        bx = pad_x + idx * (box_w + gap)
        cx = bx + box_w / 2
        fsize = kpi_font_size(val, wide=wide)
        kpi_els.append(
            f'<rect x="{bx:.1f}" y="{box_y}" width="{box_w:.1f}" height="{box_h}" rx="8" fill="{box_bg}" stroke="{border}" stroke-width="1" />'
            f'<rect x="{bx + 14:.1f}" y="{box_y}" width="{box_w - 28:.1f}" height="3" rx="1.5" fill="{accent}" />'
            f'<text x="{cx:.1f}" y="{box_y + 25}" fill="{sub_c}" font-size="11.5" font-weight="500" text-anchor="middle">{html.escape(label, quote=True)}</text>'
            f'<text x="{cx:.1f}" y="{box_y + 54}" fill="{accent}" font-size="{fsize}" font-weight="700" text-anchor="middle">{html.escape(val, quote=True)}</text>'
        )

    # 近 14 天每日趨勢長條圖（以資料中最新日期往回推 14 天）
    dv = traffic.get("daily_views") or {}
    dc = traffic.get("daily_clones") or {}
    all_days = sorted(d for d in (set(dv.keys()) | set(dc.keys())) if DATE_RE.match(str(d)))
    end_dt = (
        datetime.strptime(all_days[-1], "%Y-%m-%d").date()
        if all_days
        else datetime.now(timezone.utc).date()
    )
    recent_days = [(end_dt - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(13, -1, -1)]

    chart_top_y = 172
    chart_h = 46
    if traffic["show_clones"]:
        chart_gap = 18
        cw = (inner_w - chart_gap) / 2
        charts_svg = (
            render_mini_bar_chart(
                pad_x, chart_top_y, cw, chart_h,
                t["traffic_trend_views"], recent_days, dv,
                views_c, track_c, text_c, sub_c, border, t["traffic_peak"],
            )
            + render_mini_bar_chart(
                pad_x + cw + chart_gap, chart_top_y, cw, chart_h,
                t["traffic_trend_clones"], recent_days, dc,
                clones_c, track_c, text_c, sub_c, border, t["traffic_peak"],
            )
        )
    else:
        charts_svg = render_mini_bar_chart(
            pad_x, chart_top_y, inner_w, chart_h,
            t["traffic_trend_views"], recent_days, dv,
            views_c, track_c, text_c, sub_c, border, t["traffic_peak"],
        )

    footer_y = 254
    footer_text = html.escape(t["updated"].format(ts=updated_at, tz=tz_label), quote=True)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="{title_text}">
  <rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="12" fill="{bg}" stroke="{border}" />
  <g>
    <rect x="{pad_x}" y="25" width="4" height="8" rx="1" fill="{views_c}" />
    <rect x="{pad_x + 6}" y="19" width="4" height="14" rx="1" fill="{clones_c}" />
    <rect x="{pad_x + 12}" y="22" width="4" height="11" rx="1" fill="{views_c}" fill-opacity="0.7" />
  </g>
  <text x="{pad_x + 24}" y="32" fill="{title_c}" font-size="16" font-weight="700" font-family="{font_family}">{title_text}</text>
  <text x="{pad_x}" y="52" fill="{sub_c}" font-size="12" font-family="{font_family}">{sub_text}</text>
  <g font-family="{font_family}">
    {"".join(kpi_els)}
  </g>
  <g font-family="{font_family}">
    {charts_svg}
  </g>
  <text x="{pad_x}" y="{footer_y}" fill="{sub_c}" font-size="11" font-family="{font_family}">{footer_text}</text>
</svg>
"""


def build_markdown_section(
    stats: list[dict],
    total_bytes: int,
    counted_repos: int,
    updated_at: str,
    tz_label: str,
    assets_rel: str,
    t: dict[str, str],
    traffic: dict | None,
) -> str:
    prefix = assets_rel.strip("/")
    lang_dark_src = f"./{prefix}/languages-dark.svg" if prefix else "./languages-dark.svg"
    lang_light_src = f"./{prefix}/languages-light.svg" if prefix else "./languages-light.svg"

    lines = [
        START_MARKER,
        "<picture>",
        f'  <source media="(prefers-color-scheme: dark)" srcset="{lang_dark_src}" />',
        f'  <img alt="{t["img_alt"]}" src="{lang_light_src}" />',
        "</picture>",
    ]

    if traffic:
        traf_dark_src = f"./{prefix}/traffic-dark.svg" if prefix else "./traffic-dark.svg"
        traf_light_src = f"./{prefix}/traffic-light.svg" if prefix else "./traffic-light.svg"
        lines.extend([
            "",
            "<picture>",
            f'  <source media="(prefers-color-scheme: dark)" srcset="{traf_dark_src}" />',
            f'  <img alt="{t["traffic_img_alt"]}" src="{traf_light_src}" />',
            "</picture>",
        ])

    summary_text = (
        t["summary_with_count"].format(langs=len(stats), repos=counted_repos)
        if SHOW_REPO_COUNT
        else t["summary_no_count"].format(langs=len(stats))
    )

    lines.extend([
        "",
        "<details>",
        f"<summary>{summary_text}</summary>",
        "",
    ])

    if SHOW_REPO_COUNT:
        lines.extend([
            f"| {t['col_rank']} | {t['col_lang']} | {t['col_size']} | {t['col_pct']} | {t['col_repos']} |",
            "| :---: | :--- | ---: | ---: | ---: |",
        ])
    else:
        lines.extend([
            f"| {t['col_rank']} | {t['col_lang']} | {t['col_size']} | {t['col_pct']} |",
            "| :---: | :--- | ---: | ---: |",
        ])

    for i, item in enumerate(stats, start=1):
        safe_lang = item["name"].replace("|", "\\|")
        if SHOW_REPO_COUNT:
            lines.append(
                f"| {i} | {safe_lang} | {format_bytes(item['bytes'])} | {format_pct(item['pct'])} | {item['repos']} |"
            )
        else:
            lines.append(
                f"| {i} | {safe_lang} | {format_bytes(item['bytes'])} | {format_pct(item['pct'])} |"
            )

    lines.extend([
        "",
        f"> {t['footnote'].format(total=format_bytes(total_bytes), ts=updated_at, tz=tz_label)}",
        "</details>",
    ])

    if traffic:
        lines.extend([
            "",
            "<details>",
            f"<summary>{t['traffic_summary']}</summary>",
            "",
            f"| {t['traffic_col_metric']} | {t['traffic_col_14d']} | {t['traffic_col_total'].format(since=traffic['tracking_since'])} |",
            "| :--- | ---: | ---: |",
            f"| {t['traffic_row_views']} | {format_count(traffic['last_14d_views'])} | {format_count(traffic['total_views'])} |",
        ])
        if traffic["show_clones"]:
            lines.append(
                f"| {t['traffic_row_clones']} | {format_count(traffic['last_14d_clones'])} | {format_count(traffic['total_clones'])} |"
            )
        lines.extend([
            "",
            f"> {t['traffic_note']}",
            "</details>",
        ])

    lines.append(END_MARKER)
    return "\n".join(lines)


def update_readme(readme_path: Path, section: str) -> None:
    if not readme_path.exists():
        readme_path.parent.mkdir(parents=True, exist_ok=True)
        readme_path.write_text(section + "\n", encoding="utf-8")
        return

    content = readme_path.read_text(encoding="utf-8")
    pattern = re.compile(
        re.escape(START_MARKER) + r".*?" + re.escape(END_MARKER),
        flags=re.DOTALL,
    )
    if pattern.search(content):
        new_content = pattern.sub(lambda _: section, content, count=1)
    else:
        new_content = content.rstrip() + "\n\n" + section + "\n"
    readme_path.write_text(new_content, encoding="utf-8")


def main() -> None:
    if not TOKEN:
        print("錯誤：缺少 gh_token（請確認已設定 STATS_TOKEN Secret）。", file=sys.stderr)
        sys.exit(1)

    t = I18N.get(UI_LANG, I18N["zh-TW"])
    readme_path = safe_workspace_path(README_RAW)
    assets_dir = safe_workspace_path(ASSETS_RAW)
    assets_rel = assets_dir.relative_to(Path.cwd().resolve()).as_posix()
    traffic_history_path = (
        safe_workspace_path(TRAFFIC_HISTORY_RAW)
        if TRAFFIC_HISTORY_RAW
        else (assets_dir / "traffic-history.json")
    )

    tz = timezone(timedelta(hours=TZ_OFFSET))
    updated_at = datetime.now(tz).strftime("%Y-%m-%d %H:%M")
    tz_label = format_tz_label(TZ_OFFSET)

    viewer_login, repos = fetch_viewer_repos(TOKEN, include_private_repos=INCLUDE_PRIVATE)
    stats, total_bytes, counted_repos = aggregate_languages(repos)

    traffic_summary: dict | None = None
    if ENABLE_TRAFFIC:
        can_reuse = (TRAFFIC_TOKEN == TOKEN) and (INCLUDE_PRIVATE or not TRAFFIC_INCLUDE_PRIVATE)
        if can_reuse:
            traffic_repos = repos
        else:
            try:
                _, traffic_repos = fetch_viewer_repos(
                    TRAFFIC_TOKEN, include_private_repos=TRAFFIC_INCLUDE_PRIVATE
                )
            except RuntimeError as e:
                print(f"::warning::Traffic 儲存庫清單取得失敗：{e}")
                traffic_repos = []

        if traffic_repos:
            traffic_summary = collect_traffic(
                traffic_repos, TRAFFIC_TOKEN, traffic_history_path, updated_at
            )
        else:
            traffic_summary = build_traffic_summary(load_traffic_history(traffic_history_path))

    assets_dir.mkdir(parents=True, exist_ok=True)
    for theme in ("light", "dark"):
        lang_svg = render_languages_svg(
            stats, total_bytes, counted_repos, viewer_login, updated_at, tz_label, theme, t
        )
        (assets_dir / f"languages-{theme}.svg").write_text(lang_svg, encoding="utf-8")

        if traffic_summary:
            traf_svg = render_traffic_svg(
                traffic_summary, viewer_login, updated_at, tz_label, theme, t
            )
            (assets_dir / f"traffic-{theme}.svg").write_text(traf_svg, encoding="utf-8")

    section = build_markdown_section(
        stats, total_bytes, counted_repos, updated_at, tz_label, assets_rel, t, traffic_summary
    )
    update_readme(readme_path, section)

    # 刻意不輸出任何 repo 名稱或 private 數量，保護公開日誌隱私
    msg = f"完成：已更新語言統計（共 {len(stats)} 種語言，總計 {format_bytes(total_bytes)}）。"
    if traffic_summary:
        msg += f" 流量：近 14 天瀏覽 {format_count(traffic_summary['last_14d_views'])}／累積 {format_count(traffic_summary['total_views'])}。"
    print(msg)


if __name__ == "__main__":
    main()