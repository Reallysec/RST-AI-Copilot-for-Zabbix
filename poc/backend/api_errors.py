# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""错误码 + 参数：让英文界面也能把后端的失败原因说清楚。

前端整站走文案表之后，唯一还在往界面上漏中文的就是后端抛的 `detail`。
直接把 `detail` 改成英文不行 —— 中文用户要看中文；按 `Accept-Language`
在后端渲染也不行 —— 同一条错误会同时进审计日志和界面，日志的语言不该跟
着浏览器走。

所以走「码 + 参数」：

    raise ApiError("model_required")
    raise ApiError("connection_test_failed", reason=e)

响应体是

    {"detail": "测试连接失败：timeout", "code": "connection_test_failed",
     "params": {"reason": "timeout"}}

`detail` 一个字没变 —— 现有的 curl 调用者、测试、审计日志全部照旧，这是
故意的：这次改动不动 HTTP 契约，只是往里加了两个兄弟字段。中文文案的唯一
真源是下面这张表，前端只维护对应的英文表（`src/locales/errors.ts`），
中文直接用后端发来的 `detail`。

新增错误时：在 MESSAGES 里加一条，在前端英文表里加一条。
（Zabbix 版：表从 Elastic 版移植，ES 专属的码已删，文案按网络运维改写。）
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from fastapi import HTTPException

logger = logging.getLogger("rst.api_errors")

# 中文文案的唯一真源。占位符用具名的 `{}`，参数原样出现在响应的 params 里，
# 前端拿同样的参数去填英文模板。
MESSAGES: dict[str, str] = {
    # ── 认证 / 授权 ──────────────────────────────────────────────
    "sso_identity_required": "SSO 已启用但此请求缺少已验证身份，请通过 SSO 登录入口访问。",
    "login_required": "未登录或登录已过期，请重新登录。",
    "read_only": "只读角色不能执行写操作，请联系管理员。",
    "admin_role_required": "当前角色（{role}）没有管理权限，请联系管理员。",
    "admin_login_required": "管理操作需要登录，请先登录。",
    "permission_denied": "当前角色（{role}）没有权限：{permission}。",
    "admin_session_or_token_required": "管理操作需要有效会话或 RST_ADMIN_TOKEN：请重新登录，或在 X-RST-Admin-Token 请求头中提供令牌。",
    "setting_locked_by_env": "{key} 由部署环境变量 {env} 固定，界面不能修改；请在部署配置里改。",
    "license_terms_not_accepted": "激活前请先阅读并同意企业版商业许可协议（v{version}）。",
    "csrf_rejected": "跨站请求被拒绝（来源校验失败）。",
    # ── 飞书自建应用 / 扫码登录 / 私信 ──
    "feishu_login_not_enabled": "未启用飞书扫码登录。",
    "feishu_app_not_configured": "未配置飞书自建应用（App ID / App Secret）。",
    "feishu_domain_invalid": "飞书域名只能是 feishu 或 lark，收到 {value}。",
    "feishu_role_invalid": "自动建号的默认角色不合法：{value}。",
    "feishu_public_url_invalid": "对外访问地址必须以 http:// 或 https:// 开头。",
    "feishu_dm_recipients_required": "飞书私信至少要选一个收件账号。",
    "feishu_dm_user_unknown": "账号不存在：{value}。",
    # ── 一键在线更新（upgrade.py）──
    "update_check_disabled": "在线检查更新已关闭（RST_UPDATE_CHECK=0 或 RST_ZABBIX_UPDATE_URL 为空）。",
    "update_check_too_often": "检查过于频繁，请 30 秒后再试。",
    "upgrade_not_configured": "这台未启用一键更新：网关里没有挂载升级助手的共享目录。",
    "updater_not_running": "升级助手未安装或未运行。请在服务器的安装目录执行 sudo ./install-updater.sh（设置 → 版本更新里有完整命令）。",
    "upgrade_in_progress": "已有升级任务在进行中。",
    "upgrade_session_required": "发起升级需要用账号登录（运维令牌不能发起升级）。",
    "upgrade_no_online_version": "没有可在线升级的新版本，请先检查更新。",
    "upgrade_not_direct": "当前版本不能直接升级到该版本，请先升级到 {min} 或更高版本。",
    "upgrade_no_package": "请先上传离线发布包。",
    "upgrade_bad_source": "升级来源只能是 online 或 offline。",
    "upgrade_not_newer": "只能升级到比当前更新的版本。",
    "upgrade_package_bad_upload": "上传格式不对、中断或超过大小上限（8 GB）。",
    "upgrade_package_uploading": "已有发布包正在上传。",
    "upgrade_package_missing_parts": "需要同时上传发布包（.tar.gz）和签名文件（.tar.gz.sig）。",
    "upgrade_package_bad_signature": "发布包签名校验失败：文件不完整、被修改，或不是官方发布包。",
    "upgrade_package_invalid": "不是有效的 RST AI Copilot for Zabbix 发布包。",
    "zabbix_call_rejected": "Zabbix 拒绝了这个调用，自动修正未能给出可用的替代调用，可在上方手动编辑后重试。",
    "zabbix_call_rejected_repair_failed": "Zabbix 拒绝了这个调用，已自动尝试修正但仍然失败，可在上方手动编辑 API 调用后重试。",
    "egress_metadata_refused": "{value} 是云元数据地址，任何渠道都不允许推送到这里。",
    "egress_entry_invalid": "{value} 不是合法的主机名、IP 或网段。",
    "egress_too_many": "每个渠道最多 {limit} 条额外地址。",
    "rate_limited": "请求过于频繁，请约 {seconds} 秒后重试。",
    "body_too_large": "请求体过大（上限 {limit} 字节）。",
    # ── License / 额度 ───────────────────────────────────────────
    "feature_needs_enterprise": "{feature} 功能需要企业版许可。",
    "machine_id_unreadable": "无法读取本机硬件标识：{reason}（检查 /etc/machine-id 挂载）",
    "license_activate_failed": "License 激活失败：{reason}",
    "license_activate_error": "License 激活异常：{reason}",
    "license_deactivate_error": "License 撤销异常：{reason}",
    # ── 查询 / 解读 ──────────────────────────────────────────────
    "index_not_whitelisted": (
        "主机组 {index} 不在主机组白名单内（RST_INDEX_WHITELIST = {patterns}）。如确需访问，请联系网关管理员添加。"
    ),
    "nothing_to_explain": "没有可解读的结果（查询没有返回任何行）。",
    "invalid_time": "{what} 不是合法时间：{value}",
    # 模型调用失败：只给码和通用文案；provider 原话（状态行、request id、上游报文）只进服务端日志。
    "llm_timeout": "模型调用超时：模型当前可能负载较高。建议稍后重试，或在 /v2/ai-settings 调高 provider 的 timeout、增加备用 provider。",
    "llm_unavailable": "模型服务暂不可用：所有已启用的 provider 都未成功。请检查 /v2/ai-settings 的 provider 配置，或稍后重试。",
    "llm_unparseable": "模型返回的内容无法解析。通常稍后重试即可。",
    "llm_request_failed": "AI 请求失败，请稍后重试。详情已记录在服务端日志。",
    "llm_first_token_timeout": "模型思考超过 {limit_s} 秒仍未开始作答，已中止。换个问法或重试。",
    "llm_generation_failed": "模型生成失败：{reason}",
    # ── RST AI Fabric / OpenAI 兼容网关 ──
    # 网关回的错误码 → 这些码（映射表和换不换 provider 在 llm_router._GATEWAY_CODES）。
    # 网关原话只进服务端日志，request id 进日志和 AI 配置页的「最后一次错误」；
    # 只有内容拦截 / 格式错误 / 证书错误这几条把原因给界面（{reason}）。
    "llm_gw_key_invalid": "模型服务拒绝了 provider「{provider}」的 API Key（无效、已停用或已过期）。请到 /v2/ai-settings 检查 Key，或联系模型平台管理员重新签发。",
    "llm_gw_model_not_allowed": "provider「{provider}」的 Key 无权使用模型 {model}。请联系模型平台管理员授权，或改用这个 Key 有权限的模型。",
    "llm_gw_ip_not_allowed": "模型平台不允许本机 IP 调用 provider「{provider}」。请联系模型平台管理员把本机加入白名单。",
    "llm_gw_license_required": "模型平台未授权（license 缺失或失效），provider「{provider}」暂不可用。请联系模型平台管理员。",
    "llm_gw_forbidden": "模型服务拒绝访问 provider「{provider}」（403）。请联系模型平台管理员确认授权。",
    "llm_gw_model_not_found": "模型服务上找不到模型 {model}（provider「{provider}」）。请在 /v2/ai-settings 点「测试连接」获取可用模型后重新选择。",
    "llm_gw_not_found": "provider「{provider}」返回 404：接口地址或模型名不对。请检查 base_url（通常以 /v1 结尾）和模型 {model}。",
    "llm_gw_rate_limited": "模型服务限流或繁忙（provider「{provider}」）。请稍后重试，或增加备用 provider。",
    "llm_gw_quota_exhausted": "额度已用完，请联系管理员（provider「{provider}」）。",
    "llm_gw_insufficient_balance": "模型平台余额不足（provider「{provider}」），请联系管理员充值。",
    "llm_gw_content_blocked": "请求内容被模型平台的内容安全策略拦截，未发送给模型：{reason}",
    "llm_gw_pii_blocked": "请求里含有敏感个人信息，被模型平台拦截，未发送给模型：{reason}",
    "llm_gw_invalid_request": "模型平台拒绝了请求格式（provider「{provider}」）：{reason}。这通常是产品缺陷，请把服务端日志里的 request id 提供给技术支持。",
    "llm_gw_body_too_large": "请求超过模型平台的大小上限（provider「{provider}」）。请缩小查询范围或分批处理后重试。",
    "llm_gw_upstream_unavailable": "模型平台后端的推理服务暂不可用（provider「{provider}」）。请稍后重试，或增加备用 provider。",
    "llm_gw_tls_failed": "连接 provider「{provider}」的 TLS 证书校验失败：{reason}。自签名或私有 CA 证书请填写 CA 证书路径；仅内网排障时可临时关闭证书校验。",
    "llm_gw_key_missing": "请先填写 API Key 再测试连接。",
    "dsl_validation_failed": "Zabbix API 调用校验未通过：{reason}",
    "explain_log_failed": "问题/事件解读失败：{reason}",
    "explain_result_failed": "结果解读失败：{reason}",
    "suggest_angles_failed": "没想出新角度：{reason}",
    "investigation_failed": "故障调查失败：{reason}",
    "detection_rule_rejected": "触发器生成被拒绝：{reason}",
    "detection_rule_failed": "触发器生成失败：{reason}",
    "triage_failed": "批量分诊失败：{reason}",
    "incident_report_failed": "故障报告生成失败：{reason}",
    "alerts_aggregate_failed": "告警统计失败：{reason}",
    "platform_checkup_failed": "平台体检失败，详见服务端日志。",
    # ── Zabbix ──────────────────────────────────────────────────
    "zabbix_unreachable": "无法连接 Zabbix API。请检查 Zabbix 是否在线、ZABBIX_URL 配置是否正确。",
    "zabbix_not_configured": "还没有配置 Zabbix 连接。管理员请到「设置 → Zabbix 连接」填写地址和 API token。",
    "zabbix_auth_failed": "Zabbix API 认证失败。请检查 API token 或用户名 / 密码。",
    # {reason} 是 Zabbix 原话：只给管理员的「测试连接」用；其余路由走 zabbix_error()。
    "zabbix_request_failed": "Zabbix API 请求失败：{reason}",
    "maintenance_not_found": "维护 {id} 不存在或已被删除。",
    "maintenance_not_managed": "维护「{name}」不是本产品创建的，只能在 Zabbix 里删除。",
    "maintenance_out_of_scope": "维护「{name}」涉及主机组白名单之外的主机或主机组，不能在这里取消。",
    "zabbix_query_failed": "Zabbix 查询失败，详情已记录在服务端日志。",
    "hostid_not_numeric": "hostid 必须是数字",
    "too_many_hosts": "一次最多 {limit} 台主机",
    "hosts_not_whitelisted": "部分主机不在主机组白名单内",
    "host_group_not_found": "Zabbix 中找不到主机组 '{group}'",
    "hostid_or_group_required": "需要 hostid 或 group",
    "group_required_by_whitelist": "已启用主机组白名单，请选择主机组。",
    "host_not_in_topology": "主机 {hostid} 不在拓扑中",
    "host_not_found": "主机 {hostid} 不存在",
    "zabbix_version_unsupported": (
        "Zabbix {version} 不受支持：需要 {minimum} 或更高版本（已验证 6.0 / 6.4 / 7.0 / 7.2 / 7.4）。"
    ),
    "zabbix_url_invalid": "Zabbix API 地址不合法：只支持不带用户名密码的 http:// 或 https:// 地址。",
    "zabbix_not_api": "该地址不是 Zabbix API（应以 /api_jsonrpc.php 结尾）。",
    "diagnostics_script_scope_invalid": (
        "Zabbix 脚本「{script}」的适用范围必须是「手动主机操作」，才能对主机执行诊断。"
    ),
    # ── 知识库 / Embedding ──────────────────────────────────────
    "kb_dim_mismatch": (
        "知识库是用 {index_dims} 维的向量模型建的，当前模型是 {real_dims} 维。"
        "换回原来的 Embedding 模型，或删除知识库文档后重新上传。已拒绝保存以防检索失效。"
    ),
    "embedding_not_configured": "未配置向量模型：{reason}",
    "model_required": "model 必填",
    "connection_test_failed": "测试连接失败：{reason}",
    "secret_reentry_required": (
        "连接地址已改，请重新填写密码 / API key —— 已保存的凭据只发往原来的地址。"
    ),
    # ── 通用请求校验 ─────────────────────────────────────────────
    "body_not_json": "请求体不是合法 JSON",
    "body_not_object": "请求体必须是 JSON 对象",
    "body_empty": "请求体为空。",
    "doc_empty": "请求里没有问题/事件文档。",
    "dsl_empty": "请求里没有 Zabbix API 调用。",
    "alert_empty": "请求里没有告警。",
    "question_empty": "问题为空。",
    "index_required": "必须指定主机组。",
    "providers_empty": "模型服务商列表为空。",
    "invalid_request": "请求无效：{reason}",
    "save_failed": "保存失败：{reason}",
    "persist_failed": "写入失败：{reason}",
    "feedback_persist_failed": "反馈保存失败：{reason}",
    # ── 通知 / 推送 / 升级（notify、update_routes）──────────────────
    "cluster_empty": "请求里没有告警簇。",
    "content_pack_apply_failed": "内容包应用失败（服务端错误）：{reason}",
    "content_pack_rejected": "内容包被拒绝（验签/版本/兼容性）：{reason}",
    "content_token_required": "请求体里必须带签名内容包的 token。",
    "delivery_not_retryable": "这条投递不可重投（不存在，或正在队列/发送中）",
    "dingtalk_path_invalid": "钉钉 webhook 路径应为 /robot/send",
    "feishu_host_not_allowed": "webhook_url 主机不在白名单：{host}（仅允许 {allowed}）",
    "feishu_path_invalid": "webhook_url 不是飞书自定义机器人地址（缺 /open-apis/bot/v2/hook/）",
    "feishu_url_must_be_https": "webhook_url 必须是 https",
    "hour_not_int": "hour 必须是整数",
    "hour_out_of_range": "hour 必须在 0–23",
    "investigation_empty": "请求里没有调查结果。",
    "markdown_empty": "markdown 内容为空。",
    "name_required": "name 不能为空",
    "no_release_to_download": "当前没有可下载的新版本",
    "notify_target_not_found": "目标不存在",
    "periods_not_array": "periods 必须是数组",
    "push_failed": "推送失败：{reason}",
    "recipient_invalid": "收件人地址不合法：{value}",
    "recipients_required": "收件人不能为空",
    "release_download_failed": "下载/暂存失败：{reason}",
    "release_download_server_error": "下载失败（服务端错误）：{reason}",
    "rollback_failed": "回滚失败：{reason}",
    "rollback_server_error": "回滚失败（服务端错误）：{reason}",
    "severity_threshold_invalid": "alert_severity_threshold 非法：{value}",
    "slack_path_invalid": "Slack webhook 路径应为 /services/…",
    "smtp_from_invalid": "发件地址不合法：{value}",
    "smtp_host_required": "SMTP 服务器地址不能为空",
    "smtp_port_not_int": "SMTP 端口必须是整数",
    "smtp_port_out_of_range": "SMTP 端口必须在 1–65535",
    "smtp_security_invalid": "加密方式非法：{value}（可选 {choices}）",
    "unknown_channel": "未知渠道：{value}（可选 {choices}）",
    "unknown_period": "未知周期：{value}（可选 {choices}）",
    "webhook_host_invalid": "{channel} webhook 域名不合法：{host}（应为 {expected}）",
    "webhook_must_be_https": "{channel} webhook 必须是 https",
    "webhook_url_required": "webhook_url 不能为空",
    "wecom_key_missing": "企业微信 webhook 缺少 key 参数",
}


def _jsonable(v: Any) -> Any:
    """params 会原样进响应体，所以只留能 JSON 化的东西。

    最常见的是 `reason=e` —— 直接塞异常对象进去，序列化会在响应阶段炸，
    而那时候原始的错误已经被吞掉了。转成字符串跟模板里 `{reason}` 的渲染
    结果一致，文案一个字不变。
    """
    if isinstance(v, (str, int, float, bool, type(None))):
        return v
    if isinstance(v, (list, tuple)):
        return [_jsonable(x) for x in v]
    if isinstance(v, dict):
        return {str(k): _jsonable(x) for k, x in v.items()}
    return str(v)


class ApiError(HTTPException, ValueError):
    """带错误码的 HTTP 错误。

    同时是 ValueError，是为了让服务层（校验器、user_db、notify/*）能直接抛它，
    而路由里那些 `except ValueError as e: raise HTTPException(400, str(e))` 的
    桥接照旧接得住 —— 那些桥接前面加一句 `except ApiError: raise` 就能把码带出去，
    没加的地方也只是退回今天的行为，不会更糟。

    `str(self)` 是纯中文消息（不是 Starlette 默认的 "400: …"），所以走 str(e)
    的老路径拼出来的文案跟改造前一字不差。
    """

    def __init__(
        self,
        code: str,
        status_code: int = 400,
        *,
        headers: dict[str, str] | None = None,
        **params: Any,
    ) -> None:
        template = MESSAGES.get(code)
        if template is None:  # 打错码不该悄悄变成一句半截话
            raise KeyError(f"unknown api error code: {code}")
        params = {k: _jsonable(v) for k, v in params.items()}
        # `headers` 是关键字专属：401 要带 WWW-Authenticate 才是完整的 HTTP 语义，
        # 而它不是文案参数，不能混进 params 被 format 吃掉。
        super().__init__(
            status_code=status_code, detail=template.format(**params), headers=headers
        )
        self.code = code
        self.params = params

    def __str__(self) -> str:
        return str(self.detail)


def llm_error(e: BaseException, *, context: str = "llm") -> ApiError:
    """A model-call failure as a coded error the UI can show.

    The provider's raw text (HTTP status lines, request ids, upstream bodies) is
    logged here and never reaches the response: the UI gets the code plus a
    friendly sentence. One mapping for every AI endpoint: timeout 504, no
    provider worked 503, unparseable output 502, anything else 502."""
    if isinstance(e, ApiError):
        return e
    from .llm_router import AllProvidersFailed

    logger.warning("llm_call_failed context=%s %s: %s", context, type(e).__name__, str(e)[:500])
    low = str(e).lower()
    if isinstance(e, (TimeoutError, asyncio.TimeoutError)) or "timed out" in low or "timeout" in low:
        return ApiError("llm_timeout", 504)
    if isinstance(e, AllProvidersFailed):
        return ApiError("llm_unavailable", 503)
    if isinstance(e, ValueError) or "parse" in low or "json" in low:
        return ApiError("llm_unparseable", 502)
    return ApiError("llm_request_failed", 502)


def zabbix_error(e: BaseException, *, context: str = "zabbix") -> ApiError:
    """A Zabbix call failure as a coded 502. Zabbix's own error text (item keys,
    host names, SQL fragments) is logged here, never returned — only the admin
    connection test in zabbix_settings echoes it."""
    if isinstance(e, ApiError):
        return e
    import httpx

    from .zabbix_client import configured

    if not configured():  # fresh install: the connection is entered in the UI later
        return ApiError("zabbix_not_configured", 503)

    logger.warning("zabbix_call_failed context=%s %s: %s", context, type(e).__name__, str(e)[:500])
    if isinstance(e, (httpx.TransportError, TimeoutError, asyncio.TimeoutError)):
        return ApiError("zabbix_unreachable", 502)
    return ApiError("zabbix_query_failed", 502)


def llm_error_event(e: BaseException, *, context: str = "llm") -> dict[str, Any]:
    """The same, as an SSE error frame (the stream is already open)."""
    err = llm_error(e, context=context)
    return {"type": "error", "message": err.detail, "code": err.code, "params": err.params}


def error_body(exc: ApiError) -> dict[str, Any]:
    """响应体：detail 照旧，code / params 是新加的兄弟字段。"""
    return {"detail": exc.detail, "code": exc.code, "params": exc.params}


def error_payload(code: str, **params: Any) -> dict[str, Any]:
    """同样的响应体，给中间件用 —— 它们直接返 JSONResponse，没有异常可抛。"""
    return error_body(ApiError(code, **params))


def install(app: Any) -> None:
    """Register the handler that carries code + params into the response body.

    Without it FastAPI treats ApiError as a plain HTTPException and answers with
    `detail` only — the code is dropped and the UI is left with Chinese text.
    """
    from fastapi.responses import JSONResponse

    async def _handler(_request: Any, exc: ApiError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content=error_body(exc),
                            headers=exc.headers)

    app.add_exception_handler(ApiError, _handler)
