# AI-Novel PR Reviewer

AI-Novel 的 TAPD + 企业微信合入审核自动化脚本。

目标链路：

1. Coding Agent 完成一个可验收需求点。
2. 自动创建一个 TAPD 需求单。
3. 自动发送企业微信个人 `template_card` 给 reviewer / 合入负责人。
4. 同时在内部审核群发送结构化 markdown 通知并 @ 对应负责人。

## 当前规则

- 一个 PR = 一个 TAPD 需求单 = 一个可验收需求点。
- TAPD 工作项类型固定使用 `AINovel需求管理`，`workitem_type_id`：`1142984557001000013`。
- TAPD 新建需求的系统工作流状态为唯一状态来源，初始状态 `PR待审核`，API 值：`status_4`。
- 不再写入自定义字段 `合入状态`，避免它和 TAPD 系统 `状态` 不一致。
- 内部审核群固定为 `AINovelPRReview`。
- 群成员和通知对象只允许白名单：`LiuKun`、`RenLongYu`、`ChenMiao`、`Gpink`。
- 禁止 `@all`。
- 不开放前端入口。
- `.env` 和任何 Secret 不入库。
- 企业微信群通知使用 `markdown`。企业微信 `appchat/send` 目前不支持 `template_card` 群消息。
- 个人通知保留 `template_card`，用于打开 TAPD 需求和 PR。
- 合入负责人是技术架构负责人。模块 owner / 技术架构负责人映射完成前，由调用方显式传入 reviewer 和 merge owner。

## TAPD 配置

本仓库不依赖 TAPD 页面模板自动套用。OpenAPI 创建需求时，脚本会直接写入专项工作项类型、工作流状态、正文和必要字段。

专项工作项类型：

```text
AINovel需求管理 workitem_type_id = 1142984557001000013
```

工作流状态：

```text
PR待审核 = status_4
需修改 = status_5
已合入 = status_6
已关闭 = 待补充
```

创建需求时只依赖这些字段：

```text
标题
详细描述
PR链接
分支名
任务类型
主Reviewer
需求发起人
系统状态 = PR待审核
```

## 使用

先准备 `.env`：

```bash
cp .env.example .env
```

然后填入 TAPD 与企业微信应用凭证。

创建 TAPD 需求并发送个人 + 群通知：

```bash
python3 scripts/ai_novel_pr_review_flow.py \
  --title "【AI-Novel】自由行动：增加剧情质量评分追踪" \
  --module "自由行动" \
  --task-type "单域" \
  --branch-name "feat/free-action-quality-score" \
  --pr-url "https://github.com/your-org/your-repo/pull/123" \
  --requester-display-name "刘昆" \
  --reviewer-userid "RenLongYu" \
  --reviewer-display-name "任龙宇" \
  --merge-owner-userid "Gpink" \
  --merge-owner-display-name "郭列兵" \
  --goal "增加剧情质量评分追踪，支持后续自由行动效果评估。" \
  --change-summary "新增剧情质量评分追踪链路" \
  --scope-summary "后端评分记录、TAPD 需求正文、企业微信通知" \
  --impact-summary "影响自由行动质量评估、审核通知和 PR 合入跟踪" \
  --verification "读回 TAPD 字段，并发送企业微信个人卡片与群通知。" \
  --send-wecom
```

只创建 TAPD 需求、不发送企业微信：

```bash
python3 scripts/ai_novel_pr_review_flow.py \
  --title "【AI-Novel】联调验证：只创建 TAPD 需求" \
  --branch-name "feat/tapd-only-smoke" \
  --pr-url "https://example.com/pr" \
  --reviewer-userid "LiuKun" \
  --reviewer-display-name "刘昆"
```

## 验证

```bash
PYTHONPYCACHEPREFIX=/private/tmp/codex_pycache python3 -m py_compile scripts/ai_novel_pr_review_flow.py
```
