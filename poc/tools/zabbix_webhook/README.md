# Zabbix → RST Copilot 故障推送（Webhook 媒介）

网关侧：设置 `RST_ALERT_WEBHOOK_SECRET`（未设置时 `/api/alerts/ingest` 返回 403）。

Zabbix 7.0 侧：

1. 告警 → 媒介 → 导入 `media_type_rst_copilot.yaml`。
2. 编辑媒介「RST Copilot」：`URL` 填 `https://<网关>/api/alerts/ingest`，`Token` 填上面的 secret；
   网关设置了 `RST_GATEWAY_SHARED_SECRET` 时把它填进 `GatewayToken`，否则清空。
3. 给一个用户（建议专用的 `rst-copilot` 用户）添加该媒介，「收件人」随便填。
4. 建一个触发器动作：操作和恢复操作都「发送消息」给该用户，媒介选「RST Copilot」。

问题消息入库并推到 `/api/alerts/stream`；恢复消息（`event_value=0`）把同一事件标为已恢复。
同一事件被轮询（`event.get`）和 webhook 各收到一次时，按 eventid 去重。

webhook 不带事件时间戳（Zabbix 没有对应的 epoch 宏），入库时间按网关收到的时间记；
轮询路径用的是 Zabbix 事件的 `clock`。
