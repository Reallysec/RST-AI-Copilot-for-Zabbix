# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Background loop for the license heartbeat and the daily update check.

The heartbeat itself is in ``ee/license_heartbeat.py``. The open source build has
no license to report, so there the loop runs nothing but the update check, which
throttles itself to once a day.

Cadence: every 24h on success, every 5min on failure (so a license-server
recovery is picked up promptly).
"""

import asyncio
import logging

from . import license_state as ls

logger = logging.getLogger("rst.heartbeat")

HEARTBEAT_INTERVAL_SECONDS = 24 * 3600
HEARTBEAT_RETRY_SECONDS = 5 * 60

_task: asyncio.Task | None = None


async def update_check_once() -> None:
    """Daily update + content-pack check. Rides this loop for every edition, as
    in the Elastic/QRadar builds (the update source is GitHub, not the license
    server). check_for_update throttles itself to once a day, skips offline-
    activated installs and is quiet when there is no outbound network; a
    failure here never touches the heartbeat."""
    from . import release_store
    try:
        await release_store.check_for_update(max_age_seconds=HEARTBEAT_INTERVAL_SECONDS)
    except Exception as e:  # noqa: BLE001
        logger.info("update_check_loop_error", extra={"error": f"{type(e).__name__}: {e}"})


async def _loop() -> None:
    while True:
        try:
            ok = await ls.perform_heartbeat()
            await update_check_once()
            # Offline/air-gapped installs never phone home — don't busy-retry.
            if ls.is_offline_activation():
                await asyncio.sleep(HEARTBEAT_INTERVAL_SECONDS)
                continue
            await asyncio.sleep(HEARTBEAT_INTERVAL_SECONDS if ok else HEARTBEAT_RETRY_SECONDS)
        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("heartbeat_loop_error")
            await asyncio.sleep(HEARTBEAT_RETRY_SECONDS)


def start() -> None:
    global _task
    if _task is None or _task.done():
        _task = asyncio.create_task(_loop())


async def stop() -> None:
    global _task
    if _task and not _task.done():
        _task.cancel()
        try:
            await _task
        except asyncio.CancelledError:
            pass
    _task = None
