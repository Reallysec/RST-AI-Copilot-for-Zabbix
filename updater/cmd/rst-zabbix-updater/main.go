// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.

// Command rst-zabbix-updater performs console-triggered upgrades of RST AI
// Copilot for Zabbix. It runs as a root systemd service on the gateway host
// (deploy/rst-zabbix-updater.service), watches <install>/updater for
// requests written by the gateway and drives docker compose in <install>.
// See internal/upgrade and PROTOCOL.md for the protocol and the steps.
package main

import (
	"context"
	"flag"
	"log/slog"
	"os"
	"os/signal"
	"path/filepath"
	"runtime"
	"syscall"
	"time"

	"rstzabbix/updater/internal/release"
	"rstzabbix/updater/internal/upgrade"
)

// Version is set at build time (-X main.Version=...).
var Version = "dev"

// flagSet reports whether the named flag was given on the command line.
func flagSet(name string) bool {
	set := false
	flag.Visit(func(f *flag.Flag) { set = set || f.Name == name })
	return set
}

func main() {
	composeDefault := os.Getenv("RST_ZABBIX_COMPOSE_FILE")
	if composeDefault == "" {
		composeDefault = upgrade.DefaultComposeFile
	}
	dir := flag.String("dir", "", "install directory (holds .env and the compose file)")
	compose := flag.String("compose", composeDefault, "compose file(s), ':'-separated, relative to -dir (default $RST_ZABBIX_COMPOSE_FILE, else "+
		upgrade.DefaultComposeFile+" if present, else "+upgrade.SSOComposeFile+")")
	spoolUID := flag.Int("spool-uid", -1, "uid/gid of the gateway container user, owner of updater/spool (-1: do not chown; the gateway runs as root)")
	poll := flag.Duration("poll", 2*time.Second, "how often to look for a request")
	healthTimeout := flag.Duration("health-timeout", 5*time.Minute, "how long the new version may take to become healthy")
	showVersion := flag.Bool("version", false, "print the version and exit")
	flag.Parse()
	if *showVersion {
		os.Stdout.WriteString(Version + "\n")
		return
	}
	slog.SetDefault(slog.New(slog.NewTextHandler(os.Stderr, nil)))

	if *dir == "" {
		slog.Error("-dir is required")
		os.Exit(2)
	}
	abs, err := filepath.Abs(*dir)
	if err != nil {
		slog.Error("bad -dir", "err", err)
		os.Exit(2)
	}
	if os.Getenv("RST_ZABBIX_COMPOSE_FILE") == "" && !flagSet("compose") {
		*compose = upgrade.DetectComposeFile(abs)
	}
	if _, err := os.Stat(filepath.Join(abs, ".env")); err != nil {
		slog.Error("install directory has no .env", "dir", abs, "err", err)
		os.Exit(2)
	}
	if !release.DefaultVerifier().HasKeys() {
		slog.Warn("no release public key embedded; every upgrade will fail signature checks")
	}
	exe, err := os.Executable()
	if err == nil {
		exe, err = filepath.EvalSymlinks(exe)
	}
	if err != nil {
		slog.Warn("cannot locate own binary; self-update disabled", "err", err)
		exe = ""
	}

	r := &upgrade.Runner{
		InstallDir:    abs,
		ComposeFile:   *compose,
		Arch:          runtime.GOARCH,
		Version:       Version,
		HTTP:          release.NewHTTPClient(0), // per-request timeouts; proxy from environment
		HealthTimeout: *healthTimeout,
		ExePath:       exe,
	}
	if err := r.Prepare(*spoolUID); err != nil {
		slog.Error("prepare directories", "err", err)
		os.Exit(1)
	}
	r.Load()
	slog.Info("updater started", "version", Version, "dir", abs, "compose", *compose, "arch", runtime.GOARCH)

	ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGINT, syscall.SIGTERM)
	defer stop()
	go func() {
		t := time.NewTicker(upgrade.HeartbeatInterval)
		defer t.Stop()
		for {
			select {
			case <-ctx.Done():
				return
			case <-t.C:
				r.Heartbeat()
			}
		}
	}()

	shared := r.Shared()
	t := time.NewTicker(*poll)
	defer t.Stop()
	for {
		select {
		case <-ctx.Done():
			slog.Info("updater stopping")
			return
		case <-t.C:
		}
		req, err := shared.TakeRequest()
		if err != nil {
			slog.Warn("ignored invalid upgrade request", "err", err)
			continue
		}
		if req == nil {
			continue
		}
		// A started upgrade runs to the end (or its rollback) even when the
		// service is asked to stop: a half-switched gateway is worse than a
		// slow shutdown (the unit allows TimeoutStopSec for it).
		r.Execute(context.Background(), req)
		if r.Restart {
			return // systemd (Restart=always) starts the new binary
		}
	}
}
