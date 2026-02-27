#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
月度OKR自动创建脚本

依赖: pip3 install requests pyyaml

OKR 模板编辑: 修改同目录下的 okr_config.yaml
Cookie 更新: 修改下方 COOKIE 变量

用法示例:
  python3 create_monthly_okr.py --year 2026 --month 3 --dry-run
  python3 create_monthly_okr.py --year 2026 --month 3
  python3 create_monthly_okr.py --year 2026 --month 3 --config my_config.yaml

API 均通过真实 curl 对齐（2026-02-27）。
"""

import argparse
import json
import calendar
import sys
import uuid as uuid_lib
from pathlib import Path
import requests
try:
    import yaml
except ImportError:
    print("❌ 缺少依赖，请先运行: pip3 install pyyaml")
    import sys; sys.exit(1)

# ─────────────────────────────────────────────────
# 基础配置（无硬编码账号信息，均由登录后动态获取）
# ─────────────────────────────────────────────────
TITA_HOST = "https://www.tita.com"

HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Content-Type": "application/json;charset=UTF-8",
    "DNT": "1",
    "Origin": TITA_HOST,
    "Priority": "u=1, i",
    "Referer": "",          # 登录后用 user_id 动态填入
    "Sec-Fetch-Dest": "empty",
    "Sec-Fetch-Mode": "cors",
    "Sec-Fetch-Site": "same-origin",
    "Sec-GPC": "1",
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.5 Safari/605.1.15"
    ),
}

DEFAULT_CONFIG = Path(__file__).parent / "okr_config.yaml"


# ─────────────────────────────────────────────────
# 登录模块：明文凭据经 crypto.py 加密后登录，并从 Home 页动态获取用户信息
# ─────────────────────────────────────────────────
def login_and_fetch_user(account: dict) -> dict:
    """
    明文账号密码经 crypto.py 加密后登录 Tita，
    登录后请求 Home 页面提取内嵌的 loginUserInfo。
    返回包含 session 和完整用户信息的字典。
    登录流程：
      1. POST /Account/Account/LogInTita  → 识别登录是否成功
      2. GET  /u/{user_id}/Home           → 从页面 HTML 提取 loginUserInfo JSON
    """
    import re as re_mod
    from crypto import encrypt as tita_encrypt

    login_cfg = account.get("login", {})
    username = login_cfg.get("username", "")
    password = login_cfg.get("password", "")
    if not username or not password:
        print("❌ account.login 节缺少 username / password")
        sys.exit(1)

    enc_user = tita_encrypt(username)
    enc_pass = tita_encrypt(password)

    session = requests.Session()
    session.headers.update({
        "User-Agent": HEADERS["User-Agent"],
        "Accept": "application/json, text/plain, */*",
        "Referer": f"{TITA_HOST}/login",
        "Origin": TITA_HOST,
    })

    # ── Step 1: 登录 ──
    print("🔐 正在登录 Tita...")
    try:
        login_resp = session.post(
            f"{TITA_HOST}/Account/Account/LogInTita",
            data={
                "LoginType": "0",
                "UserName": enc_user,
                "Password": enc_pass,
                "Remember": "false",
                "ValCode": "",
                "IsShowValCode": "false",
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=15,
            allow_redirects=True,
        )
        login_resp.raise_for_status()
        login_data = login_resp.json()
    except Exception as e:
        print(f"❌ 登录失败: {e}")
        sys.exit(1)

    if login_data.get("Code") != 1:
        msg = login_data.get("Msg") or login_data.get("Message") or str(login_data)[:200]
        print(f"❌ 登录失败: {msg}")
        print("🔧 请检查 okr_config.yaml 中的加密凭据是否过期")
        sys.exit(1)

    # 从登录响应提取 user_id，例如 "//www.tita.com/u/600316954/Home"
    redirect_url = login_data.get("Url", "")
    uid_m = re_mod.search(r"/u/(\d+)/", redirect_url)
    if not uid_m:
        print(f"❌ 无法从登录响应中提取 user_id，响应 Url: {redirect_url!r}")
        sys.exit(1)
    user_id = int(uid_m.group(1))

    # ── Step 2: 请求 Home 页面提取 loginUserInfo ──
    home_url = f"{TITA_HOST}/u/{user_id}/Home"
    try:
        home_resp = session.get(
            home_url,
            headers={
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Referer": f"{TITA_HOST}/login/",
                "Sec-Fetch-Dest": "document",
                "Sec-Fetch-Mode": "navigate",
                "Upgrade-Insecure-Requests": "1",
            },
            timeout=15,
        )
    except Exception as e:
        print(f"❌ 获取 Home 页面失败: {e}")
        sys.exit(1)

    # 正则提取 loginUserInfo JSON 对象
    # 它在 HTML 中的格式： loginUserInfo":{...}
    m = re_mod.search(r'loginUserInfo"\s*:\s*(\{[^}]+\})', home_resp.text)
    if not m:
        print("❌ 未能从 Home 页面提取 loginUserInfo，尝试 fallback...")
        return {
            "session": session,
            "user_id": user_id,
            "org_id": account.get("org_id", 0),
            "name": "未知用户",
            "user_avatar": _default_avatar(),
            "create_id": 0,
        }

    try:
        # loginUserInfo 的 JSON 可能被截断，我们用更完整的方式提取
        # 找到 loginUserInfo 的起始位置，然后手动匹配括号
        start = home_resp.text.find('loginUserInfo":')
        brace_start = home_resp.text.find('{', start)
        depth, end = 0, brace_start
        for ch in home_resp.text[brace_start:]:
            if ch == '{': depth += 1
            elif ch == '}': depth -= 1
            if depth == 0:
                break
            end += 1
        raw_json = home_resp.text[brace_start:end + 1]
        info = json.loads(raw_json)
    except Exception as e:
        print(f"❌ loginUserInfo JSON 解析失败: {e}")
        sys.exit(1)

    name = info.get("Name") or info.get("name") or "未知用户"
    # UserAvatar 如果存在就直接用，少做一次请求
    user_avatar = info.get("UserAvatar") or _default_avatar(info.get("Avatar"))
    # create_id 使用 Role 字段
    create_id = info.get("Role", 0)

    # 从 tenantInfo 提取 org_id
    org_id = 0
    try:
        ti_start = home_resp.text.find('tenantInfo":')
        ti_brace = home_resp.text.find('{', ti_start)
        ti_depth, ti_end = 0, ti_brace
        for ch in home_resp.text[ti_brace:]:
            if ch == '{': ti_depth += 1
            elif ch == '}': ti_depth -= 1
            if ti_depth == 0:
                break
            ti_end += 1
        tenant = json.loads(home_resp.text[ti_brace:ti_end + 1])
        org_id = tenant.get("Id") or tenant.get("id") or 0
    except Exception:
        pass

    if not org_id:
        print("❌ 未能从 Home 页面提取 org_id（tenantInfo.Id）")
        sys.exit(1)

    print(f"✅ 登录成功! 欢迎回来，{name} (user_id={user_id}, org_id={org_id}, 部门: {info.get('Department', '-')})")
    return {
        "session": session,
        "user_id": user_id,
        "org_id": org_id,
        "name": name,
        "user_avatar": user_avatar,
        "create_id": create_id,
    }


def _default_avatar(small_url: str = None) -> dict:
    """fallback 头像对象，当 loginUserInfo 中缺少 UserAvatar 时使用"""
    base = "//xfile6.tita.com/titacn/tita/common/images/default_man"
    return {
        "Original": f"{base}.jpg", "original": f"{base}.jpg",
        "Small": small_url or f"{base}_small.jpg",
        "small": small_url or f"{base}_small.jpg",
        "Medium": f"{base}_middle.jpg", "medium": f"{base}_middle.jpg",
        "Big": "", "Large": "", "Normal": "",
        "HasAvatar": False, "hasAvatar": False,
        "Color": "#c4a1ee", "color": "#c4a1ee",
    }


def build_user_info(user_id: int, name: str, user_avatar: dict) -> dict:
    """构建 OKR payload 所需的用户信息字典"""
    return {
        "name": name,
        "id": user_id,
        "avatar": user_avatar,
    }


# ─────────────────────────────────────────────────
# 配置加载与验证
# ─────────────────────────────────────────────────
def load_config(config_path: Path) -> tuple:
    """加载并验证 OKR 配置文件，返回 (objectives, account) 元组"""
    if not config_path.exists():
        print(f"❌ 配置文件不存在: {config_path}")
        sys.exit(1)

    with open(config_path, encoding="utf-8") as f:
        config = yaml.safe_load(f)

    # 解析 account 节
    account = config.get("account")
    if not account:
        print("❌ 配置文件缺少 account 节")
        sys.exit(1)
    if "login" not in account:
        print("❌ account 节缺少 login 子节（username / password）")
        sys.exit(1)

    objectives = config.get("objectives", [])
    if not objectives:
        print("❌ 配置文件中 objectives 为空")
        sys.exit(1)

    errors = []
    for i, obj in enumerate(objectives, 1):
        obj_name = obj.get("name", f"目标{i}")
        if "weight" not in obj:
            errors.append(f"目标{i}「{obj_name}」缺少 weight 字段")
        kr_weight_sum = sum(kr.get("weight", 0) for kr in obj.get("krs", []))
        if kr_weight_sum != 100:
            errors.append(f"目标{i}「{obj_name}」KR权重之和={kr_weight_sum}，必须为100")

    if errors:
        print("❌ 配置文件验证失败：")
        for e in errors:
            print(f"   - {e}")
        sys.exit(1)

    return objectives, account


# ─────────────────────────────────────────────────
# Payload 构建
# ─────────────────────────────────────────────────
def make_rich_text(text: str) -> str:
    """构造与真实 curl 一致的 ProseMirror 富文本 JSON 字符串"""
    pos = len(text) + 1
    return json.dumps({
        "doc": {
            "type": "doc",
            "content": [{
                "type": "paragraph",
                "attrs": {"textAlign": "left"},
                "content": [{"type": "text", "text": text}],
            }],
        },
        "selection": {"type": "text", "anchor": pos, "head": pos},
    }, ensure_ascii=False)


def get_month_date_range(year: int, month: int):
    last_day = calendar.monthrange(year, month)[1]
    return f"{year}/{month:02d}/01", f"{year}/{month:02d}/{last_day:02d}"


def build_objective_payload(obj: dict, year: int, month: int,
                            user_info: dict, create_id: int,
                            create_url: str) -> dict:
    """构造单个目标的完整 payload，对齐真实 curl"""
    start_date, end_date = get_month_date_range(year, month)

    kr_infos = []
    for kr in obj["krs"]:
        kr_infos.append({
            "uuid": str(uuid_lib.uuid1()),
            "principalId": user_info["id"],
            "principalName": user_info["name"],
            "userAvatar": user_info["avatar"],
            "krWeight": kr["weight"],
            "mileStoneName": kr["name"],
            "mileStoneNameRichText": make_rich_text(kr["name"]),
            "aiteUsers": [],
            "confidenceIndex": kr.get("confidenceIndex", 8),
            "quantifyValues": [
                {"quantifyFieldCode": "startValue",   "quantifyFieldNameCode": "OP_DM_pro_Startvalue", "quantifyFieldName": "初始值", "value": 0,   "oldValue": 0, "valueId": 0},
                {"quantifyFieldCode": "targetValue",  "quantifyFieldNameCode": "Ob_Cp_for_Objvalue",   "quantifyFieldName": "目标值", "value": 100, "oldValue": 0, "valueId": 0},
                {"quantifyFieldCode": "achieveValue", "quantifyFieldNameCode": "Ob_Cp_for_Comva",      "quantifyFieldName": "完成值", "value": 0,   "oldValue": 0, "valueId": 0},
            ],
            "unitId": 1370,
            "unitName": "%",
            "showAiSuggestion": True,
            "mileStoneDescription": "",
            "startDate": start_date,
            "endDate": end_date,
        })

    return {
        "krInfos": kr_infos,
        "workRoles": [{"roleType": 1, "models": [{"name": user_info["name"], "id": user_info["id"], "avatar": user_info["avatar"]}]}],
        "workName": obj["name"],
        "workNameRichText": make_rich_text(obj["name"]),
        "workType": 6,
        "okrType": 1,                          # 固定为 1（个人 OKR）
        "okrWeight": obj.get("weight", 0),
        "okrClassify": obj.get("okrClassify", 1),  # 1=承诺型 2=愿景型
        "CreateFromAssess": False,
        "user": user_info,
        "createId": create_id,
        "showAiSuggestion": True,
        "visibility": 1,
        "lableId": "",
        "visibilityArea": None,
        "startDate": start_date,
        "endDate": end_date,
        "annualNum": str(year),
        "cycleType": "3",
        "yqmNum": str(month),
        "aiteUsers": [],
    }


def create_single_okr(payload: dict, create_url: str, dry_run: bool = False) -> bool:
    """向 Tita 提交一个 OKR 目标"""
    name = payload.get("workName", "未知目标")

    if dry_run:
        summary = {
            "workName": payload["workName"],
            "okrType": payload["okrType"],
            "okrWeight": payload["okrWeight"],
            "cycleType": payload["cycleType"],
            "yqmNum": payload["yqmNum"],
            "krs": [{"name": k["mileStoneName"], "weight": k["krWeight"], "confidenceIndex": k["confidenceIndex"]} for k in payload["krInfos"]],
        }
        print(f"\n  [DRY-RUN] 将提交: {name}")
        print(f"  [DRY-RUN] 摘要:\n{json.dumps(summary, indent=2, ensure_ascii=False)}")
        return True

    try:
        resp = requests.post(create_url, headers=HEADERS, json=payload, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        if data.get("Code") == 1:
            print(f"  ✅ 创建成功: {name}")
            return True
        else:
            print(f"  ❌ 创建失败: {name} → {json.dumps(data, ensure_ascii=False)}")
            return False
    except requests.exceptions.HTTPError as e:
        status = e.response.status_code if e.response is not None else "?"
        if status in (401, 403):
            print(f"  ❌ 认证失败 (HTTP {status}): Cookie 已过期，请更新脚本顶部的 COOKIE 变量")
        else:
            print(f"  ❌ HTTP {status}: {e}")
        return False
    except Exception as e:
        print(f"  ❌ 请求异常: {e}")
        return False


# ─────────────────────────────────────────────────
# 主逻辑
# ─────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(
        description="自动向 Tita 提交月度 OKR",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python3 create_monthly_okr.py --year 2026 --month 4 --dry-run
  python3 create_monthly_okr.py --year 2026 --month 4
  python3 create_monthly_okr.py --year 2026 --month 4 --config custom_okr.json
        """,
    )
    parser.add_argument("--year",    type=int, required=True, help="年份，如 2026")
    parser.add_argument("--month",   type=int, required=True, choices=range(1, 13), metavar="1-12")
    parser.add_argument("--dry-run", action="store_true", help="预览模式，不实际提交")
    parser.add_argument("--config",  type=str, default=str(DEFAULT_CONFIG),
                        help=f"OKR 配置文件路径（默认: okr_config.yaml）")

    args = parser.parse_args()
    year, month = args.year, args.month

    # 加载配置（objectives + account）
    objectives, account = load_config(Path(args.config))

    # 登录并从 Home 页动态获取用户信息
    user_info_raw = login_and_fetch_user(account)
    login_session = user_info_raw["session"]
    user_id       = user_info_raw["user_id"]
    org_id        = user_info_raw["org_id"]
    name          = user_info_raw["name"]
    create_id     = user_info_raw["create_id"]
    user_info = build_user_info(user_id, name, user_info_raw["user_avatar"])
    create_url = f"{TITA_HOST}/api/v1/{org_id}/{user_id}/okr/createWithKr"

    # 登录后动态更新 HEADERS（Cookie + Referer 均使用真实身份）
    cookie_str = "; ".join(f"{k}={v}" for k, v in login_session.cookies.items())
    if cookie_str:
        HEADERS["Cookie"] = cookie_str
    HEADERS["Referer"] = f"{TITA_HOST}/u/{user_id}/Home"

    # ── 打印计划 ──
    okr_type_names = {1: "承诺型", 2: "愿景型"}
    mode_label = "[DRY-RUN]" if args.dry_run else "[LIVE]"
    print(f"\n{'='*60}")
    print(f"🚀 月度OKR制定 {mode_label}")
    print(f"   周期: {year}年{month}月  |  配置: {Path(args.config).name}")
    print(f"{'='*60}")
    print(f"   账号: {name} (user_id={user_id}, org_id={org_id})")
    okr_classify_names = {1: "承诺型", 2: "愿景型"}
    print("\n📋 将制定以下目标：")
    for i, obj in enumerate(objectives, 1):
        type_name = okr_classify_names.get(obj.get("okrClassify", 1), "?")
        print(f"\n  目标{i}（{type_name}，整体权重 {obj.get('weight', '?')}%）: {obj['name']}")
        for j, kr in enumerate(obj["krs"], 1):
            print(f"    KR{j} [权重{kr['weight']}% | 信心{kr.get('confidenceIndex', 8)}]: {kr['name']}")

    # ── 确认 ──
    if not args.dry_run:
        print(f"\n{'─'*60}")
        print("⚠️  即将向 Tita 实际提交，按 Ctrl+C 取消...")
        try:
            input("   按 Enter 继续...\n")
        except KeyboardInterrupt:
            print("\n已取消。")
            sys.exit(0)

    # ── 逐个提交 ──
    print(f"\n{'─'*60}")
    print("📤 开始提交...")
    results = []
    for i, obj in enumerate(objectives, 1):
        print(f"\n[{i}/{len(objectives)}] 处理目标: {obj['name']}")
        payload = build_objective_payload(obj, year, month, user_info, create_id, create_url)
        results.append(create_single_okr(payload, create_url, dry_run=args.dry_run))

    # ── 汇总 ──
    ok, total = sum(results), len(results)
    print(f"\n{'='*60}")
    if args.dry_run:
        print(f"✅ DRY-RUN 完成，共预览 {total} 个目标")
        print("   去掉 --dry-run 即可实际提交")
    elif ok == total:
        print(f"🎉 全部成功！已为 {year}年{month}月 创建 {total} 个 OKR 目标")
        print(f"   查看: {TITA_HOST}/u/{user_id}/Home#/okr/manage?relation=1")
    else:
        print(f"⚠️  完成（{ok}/{total} 成功，{total-ok} 失败）")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    main()
