// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.

package upgrade

import (
	"encoding/json"
	"log/slog"
	"os"
	"path/filepath"
	"time"
)

// Update history: one JSON object per line and per finished update, oldest
// first. rst-update.sh and deploy.sh append to the same file. HostStateDir is
// writable on the host only; the gateway gets HistoryDir as a read-only mount.
const (
	HostStateDir = ".rst-update"
	HistoryDir   = HostStateDir + "/public"
	HistoryFile  = "history.jsonl"
)

// historyRecord is one line of HistoryFile.
type historyRecord struct {
	ID         string `json:"id"`
	Source     string `json:"source"`
	From       string `json:"from"`
	To         string `json:"to"`
	State      string `json:"state"`
	By         string `json:"by"`
	StartedAt  string `json:"started_at"`
	FinishedAt string `json:"finished_at"`
	Error      string `json:"error,omitempty"`
	// Running is the version in service afterwards; empty when unknown.
	Running string `json:"running"`
}

// jobFile is the running job, kept where the gateway cannot write: after an
// interruption the history entry comes from here, not from status.json.
const jobFile = HostStateDir + "/job.json"

func (r *Runner) saveRunningJob() {
	b, err := json.Marshal(r.Status().Job)
	if err == nil {
		err = WriteFileAtomic(filepath.Join(r.InstallDir, jobFile), b, 0o600)
	}
	if err != nil {
		slog.Warn("save the running job", "err", err)
	}
}

// recordInterrupted records the job a previous process left unfinished.
func (r *Runner) recordInterrupted(now time.Time) {
	p := filepath.Join(r.InstallDir, jobFile)
	b, err := readLimited(p, MaxStatusSize)
	if err != nil {
		return
	}
	os.Remove(p)
	var j Job
	if json.Unmarshal(b, &j) != nil {
		return
	}
	j.State, j.FinishedAt, j.Error = StateInterrupted, &now, interruptedMsg
	r.recordHistory(j)
}

// recordHistory appends a finished job. The update itself is over by then, so
// a failure is only logged.
func (r *Runner) recordHistory(j Job) {
	rec := historyRecord{ID: j.ID, Source: j.Source, From: j.From, To: j.To, State: j.State,
		By: j.RequestedBy, Error: j.Error, StartedAt: j.StartedAt.UTC().Format(time.RFC3339)}
	if j.FinishedAt != nil {
		rec.FinishedAt = j.FinishedAt.UTC().Format(time.RFC3339)
	}
	switch j.State {
	case StateSucceeded:
		rec.Running = j.To
	case StateFailed, StateRolledBack:
		rec.Running = j.From
	}
	b, err := json.Marshal(rec)
	if err != nil {
		slog.Warn("update history", "err", err)
		return
	}
	f, err := os.OpenFile(filepath.Join(r.InstallDir, HistoryDir, HistoryFile), os.O_WRONLY|os.O_APPEND|os.O_CREATE, 0o644)
	if err == nil {
		_, err = f.Write(append(b, '\n'))
		if cerr := f.Close(); err == nil {
			err = cerr
		}
	}
	if err != nil {
		slog.Warn("write update history", "err", err)
	}
}
