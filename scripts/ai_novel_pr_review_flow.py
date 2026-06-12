#!/usr/bin/env python3
import argparse
import base64
import html
import json
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


TAPD_API = "https://api.tapd.cn"
WECOM_API = "https://qyapi.weixin.qq.com/cgi-bin"
WECOM_REVIEW_CHAT_ID = "AINovelPRReview"
WECOM_REVIEW_CHAT_NAME = "AI-Novel PR审核群"
WECOM_REVIEW_CHAT_OWNER = "LiuKun"
WECOM_ALLOWED_REVIEW_USERIDS = ("LiuKun", "RenLongYu", "ChenMiao", "Gpink")


def load_env(path):
    env = {}
    for raw_line in Path(path).read_text().splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        env[key] = value
    return env


def request_json(url, method="GET", payload=None, headers=None):
    body = None
    request_headers = dict(headers or {})
    if payload is not None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request_headers["Content-Type"] = "application/json"
    req = Request(url, data=body, headers=request_headers, method=method)
    try:
        with urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except HTTPError as exc:
        text = exc.read().decode("utf-8", "replace")
        raise RuntimeError(f"HTTP {exc.code}: {text[:500]}") from exc


def tapd_access_token(env):
    basic = base64.b64encode(
        f"{env['TAPD_APP_ID']}:{env['TAPD_APP_SECRET']}".encode("utf-8")
    ).decode("ascii")
    req = Request(
        f"{TAPD_API}/tokens/request_token",
        data=urlencode({"grant_type": "client_credentials"}).encode("utf-8"),
        headers={
            "Authorization": f"Basic {basic}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        method="POST",
    )
    with urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if data.get("status") != 1:
        raise RuntimeError(f"TAPD token failed: {data.get('info')}")
    return data["data"]["access_token"]


def wecom_access_token(env):
    data = request_json(
        f"{WECOM_API}/gettoken?"
        + urlencode(
            {
                "corpid": env["WECOM_CORP_ID"],
                "corpsecret": env["WECOM_APP_SECRET"],
            }
        )
    )
    if data.get("errcode") != 0:
        raise RuntimeError(f"WeCom token failed: {data.get('errmsg')}")
    return data["access_token"]


def task_type_value(label):
    values = {
        "单域": "单域",
        "跨域": "跨域",
        "公共契约": "公共契约",
        "基础设施": "基础设施",
    }
    if label not in values:
        raise ValueError(f"Unsupported task type: {label}")
    return values[label]


def merge_status_value(label):
    values = {
        "未创建PR": "未创建PR",
        "待审核": "待审核",
        "需修改": "需修改",
        "已合入": "已合入",
        "已关闭": "已关闭",
    }
    if label not in values:
        raise ValueError(f"Unsupported merge status: {label}")
    return values[label]


def initial_story_status(env):
    return env.get("TAPD_STORY_INITIAL_STATUS") or env.get(
        "TAPD_STORY_STATUS_PENDING_REVIEW", "status_4"
    )


def user_field_value(display_name):
    if not display_name:
        return ""
    return display_name if display_name.endswith(";") else f"{display_name};"


def split_wecom_userids(value):
    if not value:
        return []
    normalized = str(value).replace(",", "|")
    return [item.strip() for item in normalized.split("|") if item.strip()]


def validate_wecom_userids(userids):
    allowed = set(WECOM_ALLOWED_REVIEW_USERIDS)
    requested = split_wecom_userids("|".join(userids) if isinstance(userids, list) else userids)
    if any(userid == "@all" for userid in requested):
        raise ValueError("WeCom @all is disabled for AI-Novel review notifications.")
    blocked = [userid for userid in requested if userid not in allowed]
    if blocked:
        raise ValueError(
            "WeCom review notifications are restricted to: "
            + ", ".join(WECOM_ALLOWED_REVIEW_USERIDS)
            + ". Blocked: "
            + ", ".join(blocked)
        )
    return requested


def unique_userids(userids):
    seen = set()
    result = []
    for userid in userids:
        if userid not in seen:
            result.append(userid)
            seen.add(userid)
    return result


def review_notice_userids(args, include_merge_owner=True):
    userids = split_wecom_userids(args.reviewer_userid)
    if include_merge_owner:
        userids.extend(split_wecom_userids(getattr(args, "merge_owner_userid", "")))
    return validate_wecom_userids(unique_userids(userids))


def merge_owner_display(args):
    if getattr(args, "merge_owner_display_name", ""):
        return args.merge_owner_display_name
    if getattr(args, "merge_owner_userid", ""):
        return args.merge_owner_userid
    return ""


def review_chat_payload():
    return {
        "name": WECOM_REVIEW_CHAT_NAME,
        "owner": WECOM_REVIEW_CHAT_OWNER,
        "userlist": list(WECOM_ALLOWED_REVIEW_USERIDS),
        "chatid": WECOM_REVIEW_CHAT_ID,
    }


def build_task_card_html(args):
    def text(value):
        content = str(value).strip() if value else "-"
        return html.escape(content).replace("\n", "<br>")

    def red(value):
        return f'<span style="color:#d93025;"><strong>{text(value)}</strong></span>'

    def code(value):
        return (
            '<code style="background:#f3f4f6;border:1px solid #e5e7eb;'
            'border-radius:4px;padding:1px 5px;color:#111827;">'
            f"{text(value)}</code>"
        )

    def paragraph(value):
        return (
            '<p style="margin:6px 0 0 0;line-height:1.75;'
            'font-size:14px;color:#17233d;">'
            f"{text(value)}</p>"
        )

    def kv(label, value, *, important=False, as_code=False):
        rendered_value = code(value) if as_code else text(value)
        if important:
            rendered_value = red(value)
        return (
            '<li style="margin:3px 0;line-height:1.75;">'
            f'<strong style="color:#1f2937;">{html.escape(label)}：</strong>'
            f"{rendered_value}</li>"
        )

    def list_block(items):
        return (
            '<ul style="margin:6px 0 0 20px;padding:0;line-height:1.75;'
            'font-size:14px;color:#17233d;">'
            + "".join(items)
            + "</ul>"
        )

    def section(title, body, *, danger=False):
        accent = "#d93025" if danger else "#2563eb"
        return (
            '<div style="margin:16px 0 0 0;padding:0 0 12px 0;'
            'border-bottom:1px solid #e5e7eb;">'
            '<div style="margin:0 0 6px 0;line-height:1.5;font-size:18px;'
            'font-weight:700;color:#17233d;">'
            f'<span style="color:{accent};">|</span> {html.escape(title)}'
            "</div>"
            f"{body}</div>"
        )

    reviewer = args.reviewer_display_name or args.reviewer_userid
    pr_url = args.pr_url if args.pr_url and args.pr_url != "-" else ""
    pr_line = [kv("PR 链接", pr_url, as_code=True)] if pr_url else []

    header = (
        '<div style="font-size:14px;line-height:1.75;color:#17233d;">'
        '<div style="margin:0 0 14px 0;padding:12px 14px;'
        'border:1px solid #dbeafe;border-left:4px solid #2563eb;'
        'background:#f8fbff;border-radius:6px;">'
        '<div style="margin:0 0 8px 0;font-size:20px;line-height:1.45;'
        'font-weight:700;color:#17233d;">任务卡片 · Task Card</div>'
        '<div style="margin:3px 0;">'
        '<strong>来源：</strong>本需求由 '
        f"{red('Coding Agent')}"
        " 在创建 PR 前自动生成。</div>"
        '<div style="margin:3px 0;">'
        '<strong>规则：</strong>'
        f"{red('一个 PR = 一个 TAPD 需求单 = 一个可验收需求点')}"
        "</div>"
        "</div>"
    )

    task_meta = list_block(
        [
            kv("任务类型", args.task_type, important=True),
            kv("判断理由", args.task_type_reason),
            kv("分支名", args.branch_name, as_code=True),
            *pr_line,
        ]
    )
    scope = list_block(
        [
            kv("契约", args.scope_contract),
            kv("后端", args.scope_backend),
            kv("前端", args.scope_frontend),
            kv("generated 产物", args.scope_generated),
            kv("文档", args.scope_docs),
            kv("其他", args.scope_other),
        ]
    )
    verification = (
        paragraph(args.verification)
        + '<p style="margin:6px 0 0 0;line-height:1.75;font-size:14px;'
        'color:#17233d;">'
        '<strong style="color:#d93025;">注意：</strong>'
        "这里必须写真实命令、curl、用例与预期结果，避免只写“已测试”。"
        "</p>"
    )
    acceptance = list_block(
        [
            '<li style="margin:3px 0;line-height:1.75;">PR 已创建并关联本 TAPD 需求单</li>',
            '<li style="margin:3px 0;line-height:1.75;">任务卡字段完整，且与 PR 内容一致</li>',
            '<li style="margin:3px 0;line-height:1.75;">验证方式包含真实命令 / 用例 / 结果</li>',
            '<li style="margin:3px 0;line-height:1.75;">Reviewer 已确认，合入状态已同步</li>',
        ]
    )

    html_sections = [
        header,
        section("任务目标", paragraph(args.goal)),
        section("非目标", paragraph(args.non_goal), danger=True),
        section("任务类型 / 分支", task_meta),
        section("改动范围", scope),
        section("预期收益", paragraph(args.benefit)),
        section("预期影响与风险", paragraph(args.risk), danger=True),
        section("验证方式", verification),
        section("验收标准", acceptance),
        section("Reviewer", paragraph(reviewer)),
        "</div>",
    ]
    return "".join(html_sections)


def tapd_create_story(env, args):
    token = tapd_access_token(env)
    story = {
        "workspace_id": env["TAPD_WORKSPACE_ID"],
        "name": args.title,
        "status": initial_story_status(env),
        "description": build_task_card_html(args),
        env["TAPD_FIELD_PR_LINK"]: args.pr_url,
        env["TAPD_FIELD_BRANCH_NAME"]: args.branch_name,
        env["TAPD_FIELD_TASK_TYPE"]: task_type_value(args.task_type),
        env["TAPD_FIELD_MAIN_REVIEWER"]: user_field_value(args.reviewer_display_name),
        env["TAPD_FIELD_MERGE_STATUS"]: merge_status_value(args.merge_status),
        env["TAPD_FIELD_REQUESTER"]: user_field_value(args.requester_display_name),
    }
    category_id = env.get("TAPD_CATEGORY_ID")
    if category_id and not category_id.startswith("replace_with_"):
        story["category_id"] = category_id

    data = request_json(
        f"{TAPD_API}/stories",
        method="POST",
        payload=story,
        headers={"Authorization": f"Bearer {token}"},
    )
    if data.get("status") != 1:
        raise RuntimeError(f"TAPD create story failed: {data.get('info')}")
    created = data.get("data") or {}
    if isinstance(created, dict) and "Story" in created:
        return created["Story"]
    return created


def story_id_from_created(created):
    if isinstance(created, dict):
        return str(created.get("id") or created.get("story_id") or "")
    return ""


def story_url(env, story_id):
    if not story_id:
        return f"https://www.tapd.cn/tapd_fe/{env['TAPD_WORKSPACE_ID']}/story/list"
    return f"https://www.tapd.cn/{env['TAPD_WORKSPACE_ID']}/prong/stories/view/{story_id}"


def review_url(env, args, story_id):
    if args.card_url:
        return args.card_url
    if args.review_base_url:
        base = args.review_base_url.rstrip("?")
        return f"{base}?tapd_id={html.escape(story_id)}"
    return story_url(env, story_id)


def compact_text(value, limit):
    text_value = " ".join(str(value or "-").split())
    if len(text_value) <= limit:
        return text_value
    return text_value[: max(0, limit - 1)] + "…"


def is_filled(value):
    return bool(value and str(value).strip() and str(value).strip() != "-")


def scope_summary(args):
    explicit = getattr(args, "scope_summary", "")
    if is_filled(explicit):
        return explicit

    scopes = [
        ("契约", args.scope_contract),
        ("后端", args.scope_backend),
        ("前端", args.scope_frontend),
        ("产物", args.scope_generated),
        ("文档", args.scope_docs),
        ("其他", args.scope_other),
    ]
    filled = [f"{label}:{value}" for label, value in scopes if is_filled(value)]
    return "；".join(filled) if filled else "见 TAPD 需求详情"


def build_wecom_template_card(env, args, story_id):
    card_url = review_url(env, args, story_id)
    pr_url = args.pr_url if args.pr_url and args.pr_url.startswith(("http://", "https://")) else ""
    requester = args.requester_display_name or "-"
    reviewer = args.reviewer_display_name or args.reviewer_userid
    merge_owner = merge_owner_display(args)
    title = compact_text(args.title, 34)
    goal = compact_text(args.goal, 68)
    change = compact_text(getattr(args, "change_summary", "") or args.goal, 46)
    where = compact_text(scope_summary(args), 46)
    impact = compact_text(getattr(args, "impact_summary", "") or args.risk, 46)
    verification = compact_text(args.verification, 46)
    desc_parts = [f"{requester} 发起", args.task_type, f"Reviewer {reviewer}"]
    if merge_owner:
        desc_parts.append(f"合入负责人 {merge_owner}")

    horizontal_content = [
        {"keyname": "发起人", "value": requester},
        {"keyname": "Reviewer", "value": reviewer},
    ]
    if merge_owner:
        horizontal_content.append({"keyname": "合入负责人", "value": merge_owner})
    horizontal_content.extend([
        {"keyname": "改动摘要", "value": change},
        {"keyname": "改动范围", "value": where},
        {"keyname": "影响风险", "value": impact},
        {"keyname": "验证方式", "value": verification},
        {"keyname": "需求ID", "value": story_id or "-"},
    ])

    jump_list = [
        {
            "type": 1,
            "url": card_url,
            "title": "打开 TAPD 需求",
        }
    ]
    if pr_url:
        jump_list.append({"type": 1, "url": pr_url, "title": "查看 PR"})

    return {
        "card_type": "text_notice",
        "source": {
            "desc": f"AI-Novel 合入助手 · {requester} 发起",
            "desc_color": 1,
        },
        "main_title": {
            "title": f"PR 待审核：{title}",
            "desc": " · ".join(desc_parts),
        },
        "emphasis_content": {
            "title": args.merge_status,
            "desc": "合入状态",
        },
        "quote_area": {
            "type": 1,
            "url": card_url,
            "title": "任务目标",
            "quote_text": goal,
        },
        "sub_title_text": "一个 PR = 一个 TAPD 需求单 = 一个可验收需求点",
        "horizontal_content_list": horizontal_content,
        "jump_list": jump_list,
        "card_action": {
            "type": 1,
            "url": card_url,
        },
    }


def create_wecom_review_chat(env):
    validate_wecom_userids(list(WECOM_ALLOWED_REVIEW_USERIDS))
    if WECOM_REVIEW_CHAT_OWNER not in WECOM_ALLOWED_REVIEW_USERIDS:
        raise ValueError("Review chat owner must be in the fixed review whitelist.")
    token = wecom_access_token(env)
    data = request_json(
        f"{WECOM_API}/appchat/create?" + urlencode({"access_token": token}),
        method="POST",
        payload=review_chat_payload(),
    )
    if data.get("errcode") != 0:
        raise RuntimeError(f"WeCom create review chat failed: {data.get('errmsg')}")
    return data


def update_wecom_review_chat_members(env, add_userids=None, del_userids=None):
    add_userids = validate_wecom_userids(add_userids or [])
    del_userids = validate_wecom_userids(del_userids or [])
    if not add_userids and not del_userids:
        return {"errcode": 0, "errmsg": "no member change"}
    token = wecom_access_token(env)
    payload = {"chatid": WECOM_REVIEW_CHAT_ID}
    if add_userids:
        payload["add_user_list"] = add_userids
    if del_userids:
        payload["del_user_list"] = del_userids
    data = request_json(
        f"{WECOM_API}/appchat/update?" + urlencode({"access_token": token}),
        method="POST",
        payload=payload,
    )
    if data.get("errcode") != 0:
        raise RuntimeError(f"WeCom update review chat failed: {data.get('errmsg')}")
    return data


def build_wecom_appchat_textcard(env, args, story_id):
    card_url = review_url(env, args, story_id)
    requester = html.escape(args.requester_display_name or "-")
    reviewer = html.escape(args.reviewer_display_name or args.reviewer_userid)
    merge_owner = html.escape(merge_owner_display(args))
    title = html.escape(compact_text(args.title, 54))
    goal = html.escape(compact_text(args.goal, 92))
    change = html.escape(compact_text(getattr(args, "change_summary", "") or args.goal, 72))
    where = html.escape(compact_text(scope_summary(args), 72))
    impact = html.escape(compact_text(getattr(args, "impact_summary", "") or args.risk, 72))
    verification = html.escape(compact_text(args.verification, 72))
    story = html.escape(story_id or "-")
    merge_owner_row = f'<div class="gray">合入负责人　　{merge_owner}</div>' if merge_owner else ""
    description = (
        f'<div class="normal">AI-Novel 合入助手 · {requester} 发起</div>'
        '<div class="gray">--------------------------------</div>'
        f'<div class="normal">PR 待审核：{title}</div>'
        f'<div class="gray">{requester} 发起 · {html.escape(args.task_type)} · Reviewer {reviewer}</div>'
        '<div class="highlight">待审核</div>'
        '<div class="gray">合入状态</div>'
        '<div class="gray">任务目标</div>'
        f'<div class="normal">{goal}</div>'
        '<div class="normal">一个 PR = 一个 TAPD 需求单 = 一个可验收需求点</div>'
        f'<div class="gray">发起人　　　　{requester}</div>'
        f'<div class="gray">Reviewer　　　{reviewer}</div>'
        f"{merge_owner_row}"
        f'<div class="normal">改动摘要　　{change}</div>'
        f'<div class="normal">改动范围　　{where}</div>'
        f'<div class="normal">影响风险　　{impact}</div>'
        f'<div class="normal">验证方式　　{verification}</div>'
        f'<div class="gray">需求 ID　　　{story}</div>'
    )
    return {
        "title": "打开 TAPD 需求",
        "description": description,
        "url": card_url,
        "btntxt": "打开 TAPD 需求",
    }


def build_wecom_appchat_markdown(env, args, story_id):
    card_url = review_url(env, args, story_id)
    requester = args.requester_display_name or "-"
    reviewer = args.reviewer_display_name or args.reviewer_userid
    merge_owner = merge_owner_display(args)
    title = compact_text(args.title, 54)
    goal = compact_text(args.goal, 92)
    change = compact_text(getattr(args, "change_summary", "") or args.goal, 72)
    where = compact_text(scope_summary(args), 72)
    impact = compact_text(getattr(args, "impact_summary", "") or args.risk, 72)
    verification = compact_text(args.verification, 72)
    story = story_id or "-"
    assignment_line = (
        f">发起：<font color=\"comment\">{requester}</font> · "
        f"类型：<font color=\"info\">{args.task_type}</font> · "
        f"Reviewer：<font color=\"comment\">{reviewer}</font>"
    )
    if merge_owner:
        assignment_line += f" · 合入负责人：<font color=\"comment\">{merge_owner}</font>"
    merge_owner_row = (
        [f">合入负责人：<font color=\"warning\">{merge_owner}</font>"]
        if merge_owner
        else []
    )
    return "\n".join(
        [
            f"**AI-Novel 合入助手 · {requester} 发起**",
            ">**PR 待审核：**" + title,
            assignment_line,
            ">",
            f">合入状态：<font color=\"warning\">{args.merge_status}</font>",
            ">",
            ">**任务目标**",
            f">{goal}",
            ">",
            ">**一个 PR = 一个 TAPD 需求单 = 一个可验收需求点**",
            ">",
            f">发起人：{requester}",
            f">Reviewer：{reviewer}",
            *merge_owner_row,
            f">改动摘要：<font color=\"info\">{change}</font>",
            f">改动范围：{where}",
            f">影响风险：<font color=\"warning\">{impact}</font>",
            f">验证方式：{verification}",
            f">需求 ID：{story}",
            ">",
            f">[打开 TAPD 需求]({card_url})",
        ]
    )


def send_wecom_review_chat_card(env, args, story_id):
    reviewer_userids = review_notice_userids(args)
    token = wecom_access_token(env)
    mention_data = request_json(
        f"{WECOM_API}/appchat/send?" + urlencode({"access_token": token}),
        method="POST",
        payload={
            "chatid": WECOM_REVIEW_CHAT_ID,
            "msgtype": "text",
            "text": {
                "content": f"AI-Novel PR 待审核：{compact_text(args.title, 80)}",
                "mentioned_list": reviewer_userids,
            },
            "safe": 0,
        },
    )
    if mention_data.get("errcode") != 0:
        raise RuntimeError(f"WeCom send review chat mention failed: {mention_data.get('errmsg')}")

    summary_data = request_json(
        f"{WECOM_API}/appchat/send?" + urlencode({"access_token": token}),
        method="POST",
        payload={
            "chatid": WECOM_REVIEW_CHAT_ID,
            "msgtype": "markdown",
            "markdown": {"content": build_wecom_appchat_markdown(env, args, story_id)},
            "safe": 0,
        },
    )
    if summary_data.get("errcode") != 0:
        raise RuntimeError(
            f"WeCom send review chat markdown failed: {summary_data.get('errmsg')}"
        )
    return {"mention": mention_data, "summary": summary_data}


def send_wecom_review_card(env, args, story_id):
    target_userids = review_notice_userids(args)
    token = wecom_access_token(env)
    data = request_json(
        f"{WECOM_API}/message/send?" + urlencode({"access_token": token}),
        method="POST",
        payload={
            "touser": "|".join(target_userids),
            "msgtype": "template_card",
            "agentid": int(env["WECOM_AGENT_ID"]),
            "template_card": build_wecom_template_card(env, args, story_id),
            "safe": 0,
        },
    )
    if data.get("errcode") != 0:
        raise RuntimeError(f"WeCom send template card failed: {data.get('errmsg')}")
    return data


def parse_args():
    parser = argparse.ArgumentParser(
        description="Create an AI-Novel TAPD story and notify reviewer via WeCom app."
    )
    parser.add_argument("--env", default=".env")
    parser.add_argument("--title", required=True)
    parser.add_argument("--module", default="")
    parser.add_argument("--task-type", default="单域")
    parser.add_argument("--task-type-reason", default="本次改动范围集中在单一需求点。")
    parser.add_argument("--branch-name", required=True)
    parser.add_argument("--pr-url", required=True)
    parser.add_argument("--requester-display-name", default="刘昆")
    parser.add_argument("--reviewer-userid", required=True)
    parser.add_argument("--reviewer-display-name", required=True)
    parser.add_argument("--merge-owner-userid", default="")
    parser.add_argument("--merge-owner-display-name", default="")
    parser.add_argument("--merge-status", default="待审核")
    parser.add_argument("--goal", default="完成本次 PR 对应的可验收需求点。")
    parser.add_argument("--change-summary", default="")
    parser.add_argument("--scope-summary", default="")
    parser.add_argument("--impact-summary", default="")
    parser.add_argument("--non-goal", default="不扩大到本 PR 之外的功能或重构。")
    parser.add_argument("--scope-contract", default="-")
    parser.add_argument("--scope-backend", default="-")
    parser.add_argument("--scope-frontend", default="-")
    parser.add_argument("--scope-generated", default="-")
    parser.add_argument("--scope-docs", default="-")
    parser.add_argument("--scope-other", default="-")
    parser.add_argument("--benefit", default="提升需求交付、审核与合入链路的可追踪性。")
    parser.add_argument("--risk", default="需确认 TAPD 字段、PR 链接和 Reviewer 映射准确。")
    parser.add_argument("--verification", default="创建 TAPD 需求后读回字段，并发送企业微信应用卡片。")
    parser.add_argument(
        "--review-base-url",
        default="",
    )
    parser.add_argument("--card-url", default="")
    parser.add_argument("--send-wecom", action="store_true")
    return parser.parse_args()


def main():
    args = parse_args()
    env = load_env(args.env)
    created = tapd_create_story(env, args)
    story_id = story_id_from_created(created)
    print("tapd_story_created=yes")
    print(f"tapd_story_id={story_id}")
    print(f"tapd_story_url={story_url(env, story_id)}")

    if args.send_wecom:
        send_wecom_review_card(env, args, story_id)
        send_wecom_review_chat_card(env, args, story_id)
        print("wecom_review_card_sent=yes")
        print("wecom_review_chat_sent=yes")
        print(f"wecom_to={'|'.join(review_notice_userids(args))}")
    else:
        print("wecom_review_card_sent=no")
        print("wecom_review_chat_sent=no")


if __name__ == "__main__":
    main()
