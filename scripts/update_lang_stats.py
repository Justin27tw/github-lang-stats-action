import html
import json
import math
import os
import re
import sys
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

I18N = {
    "zh-TW": {
        "title": "{user} 開發語言總佔比",
        "subtitle_with_count": "共統計 {repos} 個儲存庫・總計 {total}（依 bytes 加總）",
        "subtitle_no_count": "總程式碼量 {total}（依 bytes 加總）",
        "other": "其他 ({n})",
        "empty": "尚無可統計的語言資料",
        "updated": "最後更新：{ts} ({tz})",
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


def fetch_viewer_repos(token: str) -> tuple[str, list[dict]]:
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
    privacy_filter = None if INCLUDE_PRIVATE else "PUBLIC"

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
                "User-Agent": "github-lang-stats-action/1.0",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                result = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            # 避免將敏感回應內容直接印出至公開 Actions 日誌
            raise RuntimeError(
                f"GitHub API 請求失敗 (HTTP {e.code})，請確認 STATS_TOKEN 是否有效且未過期。"
            ) from None
        except urllib.error.URLError as e:
            raise RuntimeError(f"網路連線失敗：{e.reason}") from None

        if result.get("errors"):
            err_types = sorted({str(err.get("type", "ERROR")) for err in result["errors"]})
            raise RuntimeError(
                f"GraphQL 回傳錯誤 ({', '.join(err_types)})，請確認 Token 權限設定（Metadata Read-only 或 Contents Read-only）。"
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


def render_svg(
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


def build_markdown_section(
    stats: list[dict],
    total_bytes: int,
    counted_repos: int,
    updated_at: str,
    tz_label: str,
    assets_rel: str,
    t: dict[str, str],
) -> str:
    prefix = assets_rel.strip("/")
    dark_src = f"./{prefix}/languages-dark.svg" if prefix else "./languages-dark.svg"
    light_src = f"./{prefix}/languages-light.svg" if prefix else "./languages-light.svg"

    summary_text = (
        t["summary_with_count"].format(langs=len(stats), repos=counted_repos)
        if SHOW_REPO_COUNT
        else t["summary_no_count"].format(langs=len(stats))
    )

    lines = [
        START_MARKER,
        "<picture>",
        f'  <source media="(prefers-color-scheme: dark)" srcset="{dark_src}" />',
        f'  <img alt="{t["img_alt"]}" src="{light_src}" />',
        "</picture>",
        "",
        "<details>",
        f"<summary>{summary_text}</summary>",
        "",
    ]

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
        END_MARKER,
    ])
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

    tz = timezone(timedelta(hours=TZ_OFFSET))
    updated_at = datetime.now(tz).strftime("%Y-%m-%d %H:%M")
    tz_label = format_tz_label(TZ_OFFSET)

    viewer_login, repos = fetch_viewer_repos(TOKEN)
    stats, total_bytes, counted_repos = aggregate_languages(repos)

    assets_dir.mkdir(parents=True, exist_ok=True)
    for theme in ("light", "dark"):
        svg = render_svg(
            stats, total_bytes, counted_repos, viewer_login, updated_at, tz_label, theme, t
        )
        (assets_dir / f"languages-{theme}.svg").write_text(svg, encoding="utf-8")

    section = build_markdown_section(
        stats, total_bytes, counted_repos, updated_at, tz_label, assets_rel, t
    )
    update_readme(readme_path, section)

    # 刻意不輸出任何 repo 名稱或 private 數量，保護公開日誌隱私
    print(f"完成：已更新語言統計（共 {len(stats)} 種語言，總計 {format_bytes(total_bytes)}）。")


if __name__ == "__main__":
    main()