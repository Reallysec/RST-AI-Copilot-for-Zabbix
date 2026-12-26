// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.

//go:build unix

package upgrade

import (
	"os"
	"syscall"
)

// fileOwner returns the uid/gid of fi, so files the updater (root) rewrites
// keep the owner the operator gave them (their own `docker compose` must
// still read .env afterwards).
func fileOwner(fi os.FileInfo) (uid, gid int, ok bool) {
	if fi == nil {
		return 0, 0, false
	}
	st, ok := fi.Sys().(*syscall.Stat_t)
	if !ok {
		return 0, 0, false
	}
	return int(st.Uid), int(st.Gid), true
}
