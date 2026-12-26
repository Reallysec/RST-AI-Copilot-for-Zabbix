// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
// Times the model writes into reports follow the viewer's zone (backend/viewer_tz.py).
export const TZ_HEADERS = { 'X-RST-Timezone': Intl.DateTimeFormat().resolvedOptions().timeZone }
