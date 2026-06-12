# AGENTS.md

本仓库承载 AI-Novel PR 审核自动化规则。后续修改 TAPD / 企业微信合入通知规则，优先改这个仓库。

## 安全边界

- 不提交 `.env`、真实 Secret、Token、Webhook、Cookie、截图水印或本地调试输出。
- 企业微信内部审核群固定为 `AINovelPRReview`。
- 成员和通知对象必须经过白名单校验：`LiuKun`、`RenLongYu`、`ChenMiao`、`Gpink`。
- 禁止支持 `@all`。
- 不开放前端入口。
- 不把企业微信应用 Secret 暴露到客户端、文档截图或日志里。

## 通知规则

- `--send-wecom` 必须同时发送：
  - 个人 `template_card`：发给 reviewer 和合入负责人。
  - 内部审核群 `markdown`：发到固定群，并 @ reviewer 和合入负责人。
- 个人 `template_card.horizontal_content_list` 不要超过 6 条，企业微信接口会拒绝超长卡片。
- 企业微信 `appchat/send` 群消息不要改成 `template_card`。该接口已验证会返回 `invalid message type`。
- 群通知应保持简洁：发起人、任务类型、Reviewer、合入负责人、任务目标、改动摘要、改动范围、影响风险、验证方式、TAPD 需求链接。

## TAPD 规则

- 工作项类型固定使用 `AINovel需求管理`：`workitem_type_id=1142984557001000013`。
- 创建需求时显式写入系统工作流初始状态 `PR待审核=status_4`。
- TAPD 系统 `状态` 是唯一状态来源，不再写入自定义字段 `合入状态`。
- 当前已知状态值：`需修改=status_5`，`已合入=status_6`。
- `已关闭` 的 origin_name 尚未确认；未确认前不要实现 PR closed 未合入自动关单。
- OpenAPI 不依赖 TAPD 创建页模板自动套用，脚本必须直接写入必要字段。
- 创建需求只需要标题、详细描述、PR 链接、分支名、任务类型、主 Reviewer、需求发起人和系统状态。

## Owner 分配

- 模块 owner / 技术架构负责人映射未固化前，不要自动猜负责人。
- 调用方必须显式传入 `--reviewer-userid` 和可选 `--merge-owner-userid`。
- 后续新增 owner 映射时，未知模块必须 fail closed，不允许默认发给全员。
- 技术架构负责人是合入负责人，负责最终合入主干。

## 完成前检查

至少运行：

```bash
PYTHONPYCACHEPREFIX=/private/tmp/codex_pycache python3 -m py_compile scripts/ai_novel_pr_review_flow.py
```

如执行真实 API 测试，只汇报 `errcode` / `errmsg` 和业务 ID，不打印 Secret。
