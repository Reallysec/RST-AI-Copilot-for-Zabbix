// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.

//go:build !unix

package upgrade

import "os"

// fileOwner is unknown off Unix (the updater only runs on Linux hosts).
func fileOwner(os.FileInfo) (uid, gid int, ok bool) { return 0, 0, false }
