# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""飞书私信：用自建应用的机器人把告警 / 报告卡片直接发给个人。

群机器人 webhook（feishu.py）只能发群；值班的人往往更需要「发给我」。这个渠道的
收件人是**本产品的账号**（不是飞书 open_id），发送时才查绑定：账号换绑了飞书、
解绑了，下一条消息自然跟着变，配置里不用存任何飞书侧的 ID。

卡片沿用 feishu.render —— 群里和私信里看到的是同一张卡。

前提：设置页配好飞书自建应用、应用开启「机器人」能力并有 im:message:send_as_bot
权限，收件人在应用的可用范围内且已在「我的账户」里绑定飞书。
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from .. import output_lang
from . import feishu
from .errors import ChannelError
from .payload import Payload

logger = logging.getLogger("rst.notify.feishu_dm")

#: 飞书业务码里重试也没用的那些：凭据错、没权限、机器人不可用、用户不在可用范围。
_PERMANENT_CODES = {10003, 10014, 99991663, 99991664, 99991672, 230001, 230002, 230006,
                    230013, 230017, 230027}


def render(payload: Payload) -> dict[str, Any]:
    return feishu.render(payload)


def validate_usernames(raw: Any) -> list[str]:
    """收件人 = 本产品账号名。允许字符串（逗号 / 空白分隔）或列表；必须是已有账号。"""
    from .. import user_db
    from ..api_errors import ApiError

    if isinstance(raw, str):
        raw = [x for x in raw.replace(";", ",").replace("\n", ",").split(",") if x.strip()]
    if not isinstance(raw, list) or not raw:
        raise ApiError("feishu_dm_recipients_required")
    out: list[str] = []
    for name in raw:
        name = str(name).strip()
        if user_db.get(name) is None:
            raise ApiError("feishu_dm_user_unknown", value=name)
        if name not in out:
            out.append(name)
    return out


async def send(usernames: list[str], body: dict[str, Any]) -> None:
    """逐个私信。全部失败才算失败（部分成功时重试会给已收到的人再发一遍，不值得）。"""
    from .. import feishu_app, user_db

    if not feishu_app.credentials():
        raise ChannelError(output_lang.t("未配置飞书自建应用", "Feishu app not configured"),
                           retryable=False)
    card = body.get("card") or body
    links = user_db.feishu_links()
    sent, errors, retryable = 0, [], False
    unbound = [u for u in usernames if u not in links]
    for name in usernames:
        link = links.get(name)
        if not link:
            continue
        try:
            await feishu_app.send_card_to_user(link["open_id"], card)
            sent += 1
        except feishu_app.FeishuApiError as e:
            errors.append(f"{name}: {e}")
            retryable = retryable or e.code not in _PERMANENT_CODES
        except httpx.HTTPError as e:
            errors.append(f"{name}: {type(e).__name__}")
            retryable = True
    if unbound:
        logger.info("feishu_dm_unbound", extra={"users": ",".join(unbound)})
    if sent:
        if errors:
            logger.warning("feishu_dm_partial", extra={"errors": "; ".join(errors)[:500]})
        return
    if not errors:  # 没有一个收件人绑定了飞书
        raise ChannelError(output_lang.t(
            f"收件人都没有绑定飞书：{', '.join(unbound)}",
            f"None of the recipients has linked Feishu: {', '.join(unbound)}"), retryable=False)
    raise ChannelError(output_lang.t(f"飞书私信失败：{'; '.join(errors)[:300]}",
                                     f"Feishu DM failed: {'; '.join(errors)[:300]}"),
                       retryable=retryable)
