// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.

package upgrade

import (
	"bytes"
	"context"
	"errors"
	"fmt"
	"io"
	"log/slog"
	"net/http"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"sync"
	"time"

	"rstzabbix/updater/internal/release"
)

// Names fixed by docker-compose.prod.yml / docker-compose.sso.yml and the
// Dockerfile.
const (
	GatewayImage   = "rst-ai-copilot-for-zabbix-gateway"
	GatewayService = "gateway"
	ProxyService   = "caddy"
	// TagEnv is the .env key holding the gateway image tag (= the installed
	// version); compose falls back to its ${GATEWAY_IMAGE_TAG:-X} default.
	TagEnv = "GATEWAY_IMAGE_TAG"
	// AppVersionEnv overrides the version the gateway reports; when .env
	// assigns it, the switch moves it along with TagEnv.
	AppVersionEnv = "APP_VERSION"
	// DefaultComposeFile is used when RST_ZABBIX_COMPOSE_FILE is not set;
	// SSOComposeFile when only the SSO stack is installed (see DetectComposeFile).
	DefaultComposeFile = "docker-compose.prod.yml"
	SSOComposeFile     = "docker-compose.sso.yml"
	// DeployDirInImage holds the compose files, Caddyfiles and the updater
	// binary of that release (see Dockerfile).
	DeployDirInImage = "/usr/local/share/rst-zabbix/deploy"
	UpdaterBinary    = "rst-zabbix-updater"
	// StateParent/StateName: the gateway_state volume is mounted at /app/state.
	StateParent = "/app"
	StateName   = "state"
	// HealthURL is probed from inside the gateway container (no host port).
	HealthURL    = "http://127.0.0.1:8000/healthz"
	backupPrefix = "upgrade-"
	backupSuffix = ".tar.gz"
)

// VendorFiles are the deploy files a release may replace: each is replaced
// only when it already exists in the install directory (the original is kept
// as <file>.bak and restored on rollback).
var VendorFiles = []string{"docker-compose.prod.yml", "docker-compose.sso.yml", "Caddyfile", "Caddyfile.sso"}

// healthScript runs in the gateway container: GET HealthURL (no proxy) and
// print "<status> <version header>".
var healthScript = `import urllib.request as u, urllib.error as e
try:
    r = u.build_opener(u.ProxyHandler({})).open("` + HealthURL + `", timeout=5)
except e.HTTPError as x:
    r = x
print(r.getcode(), r.headers.get("` + VersionHeader + `") or "")`

// Commander runs external commands (docker). Tests substitute a fake.
type Commander interface {
	Run(ctx context.Context, dir string, stdin io.Reader, stdout io.Writer, name string, args ...string) error
}

// ExecCommander runs commands with os/exec; a failure includes the tail of
// stderr.
type ExecCommander struct{}

func (ExecCommander) Run(ctx context.Context, dir string, stdin io.Reader, stdout io.Writer, name string, args ...string) error {
	cmd := exec.CommandContext(ctx, name, args...)
	cmd.Dir, cmd.Stdin, cmd.Stdout = dir, stdin, stdout
	var stderr tailBuffer
	cmd.Stderr = &stderr
	if err := cmd.Run(); err != nil {
		msg := strings.TrimSpace(stderr.String())
		if msg == "" {
			return fmt.Errorf("%s %s: %w", name, shortArgs(args), err)
		}
		return fmt.Errorf("%s %s: %w: %s", name, shortArgs(args), err, msg)
	}
	return nil
}

// shortArgs joins args for error messages, eliding long ones (the health script).
func shortArgs(args []string) string {
	out := make([]string, len(args))
	for i, a := range args {
		if len(a) > 80 || strings.Contains(a, "\n") {
			a = "<…>"
		}
		out[i] = a
	}
	return strings.Join(out, " ")
}

// tailBuffer keeps the last 2 KB written.
type tailBuffer struct{ b []byte }

func (t *tailBuffer) Write(p []byte) (int, error) {
	t.b = append(t.b, p...)
	if len(t.b) > 2048 {
		t.b = t.b[len(t.b)-2048:]
	}
	return len(p), nil
}
func (t *tailBuffer) String() string { return string(t.b) }

// Runner executes upgrade jobs on the gateway host.
type Runner struct {
	InstallDir string // holds .env and the compose file(s)
	// ComposeFile is the compose file, or several joined with ':' (docker's
	// COMPOSE_FILE convention), relative to InstallDir; "" = DefaultComposeFile.
	ComposeFile string
	Arch        string // linux architecture of this host (runtime.GOARCH)
	Version     string // updater version, reported in status.json
	Verifier    *release.Verifier
	HTTP        *http.Client
	Cmd         Commander
	// Health probes the gateway; nil runs healthScript in the container.
	Health        func(ctx context.Context) (status int, version string, err error)
	HealthTimeout time.Duration // default 5 minutes
	KeepBackups   int           // upgrade backups kept (default 3)
	// ExePath is the running updater binary, replaced by the release's
	// updater after a successful upgrade ("" disables self-update).
	ExePath string
	Now     func() time.Time
	// Poll is the health probe interval (default 2s).
	Poll time.Duration

	mu     sync.Mutex
	status Status
	// Restart is set when the updater binary was replaced and should exit
	// so systemd starts the new one.
	Restart bool
}

// Shared is the directory shared with the gateway.
func (r *Runner) Shared() Dir { return Dir(filepath.Join(r.InstallDir, "updater")) }

func (r *Runner) workDir() string   { return filepath.Join(r.InstallDir, ".upgrade") }
func (r *Runner) backupDir() string { return filepath.Join(r.InstallDir, "backups") }
func (r *Runner) envPath() string   { return filepath.Join(r.InstallDir, ".env") }

// DetectComposeFile picks the stack installed in dir: docker-compose.prod.yml
// if present, else docker-compose.sso.yml if present, else the default.
func DetectComposeFile(dir string) string {
	for _, f := range []string{DefaultComposeFile, SSOComposeFile} {
		if fi, err := os.Stat(filepath.Join(dir, f)); err == nil && fi.Mode().IsRegular() {
			return f
		}
	}
	return DefaultComposeFile
}

// composeFiles returns the compose file names (as given, relative to InstallDir).
func (r *Runner) composeFiles() []string {
	cf := r.ComposeFile
	if cf == "" {
		cf = DefaultComposeFile
	}
	var out []string
	for _, f := range strings.Split(cf, ":") {
		if f = strings.TrimSpace(f); f != "" {
			out = append(out, f)
		}
	}
	return out
}

func (r *Runner) inInstall(name string) string {
	if filepath.IsAbs(name) {
		return name
	}
	return filepath.Join(r.InstallDir, name)
}

func (r *Runner) now() time.Time {
	if r.Now != nil {
		return r.Now()
	}
	return time.Now()
}

func (r *Runner) cmd() Commander {
	if r.Cmd == nil {
		return ExecCommander{}
	}
	return r.Cmd
}

func (r *Runner) verifier() *release.Verifier {
	if r.Verifier == nil {
		return release.DefaultVerifier()
	}
	return r.Verifier
}

// Prepare creates the shared layout. spoolOwner (uid/gid of the gateway
// container user) gets the spool; -1 skips chown (the gateway runs as root).
func (r *Runner) Prepare(spoolOwner int) error {
	d := r.Shared()
	if err := os.MkdirAll(string(d), 0o755); err != nil {
		return err
	}
	for _, p := range []string{d.Path(SpoolDir), d.Path(InboxDir)} {
		if err := os.MkdirAll(p, 0o700); err != nil {
			return err
		}
		if spoolOwner >= 0 {
			if err := os.Chown(p, spoolOwner, spoolOwner); err != nil {
				return err
			}
		}
	}
	if err := os.MkdirAll(filepath.Join(r.InstallDir, HistoryDir), 0o755); err != nil {
		return err
	}
	for _, p := range []string{r.workDir(), r.backupDir()} {
		if err := os.MkdirAll(p, 0o700); err != nil {
			return err
		}
	}
	return nil
}

const interruptedMsg = "升级助手在升级过程中被中断（主机重启或服务被停止）。请检查安装目录 .env 中的 " + TagEnv +
	"、网关是否正常；升级前的 .env 和部署文件保存在 .upgrade/rollback/，网关数据备份在 backups/ 下（文件名见本次任务）"

// Load reads status.json and marks a job left running by a previous
// process as interrupted.
func (r *Runner) Load() {
	st, err := r.Shared().ReadStatus()
	if err != nil {
		slog.Warn("status.json unreadable; starting fresh", "err", err)
	}
	r.mu.Lock()
	if st != nil {
		r.status = *st
	}
	if j := r.status.Job; j != nil && j.State == StateRunning {
		now := r.now()
		j.State, j.FinishedAt = StateInterrupted, &now
		j.Error = interruptedMsg
		for i := range j.Steps {
			if j.Steps[i].State == StepActive {
				j.Steps[i].State = StepFailed
			}
		}
	}
	r.mu.Unlock()
	r.recordInterrupted(r.now())
	r.Heartbeat()
}

// Heartbeat rewrites status.json with a fresh timestamp.
func (r *Runner) Heartbeat() { r.update(func(*Status) {}) }

// Status returns a copy of the current status.
func (r *Runner) Status() Status {
	r.mu.Lock()
	defer r.mu.Unlock()
	st := r.status
	if st.Job != nil {
		j := *st.Job
		j.Steps = append([]Step(nil), j.Steps...)
		st.Job = &j
	}
	return st
}

func (r *Runner) update(fn func(*Status)) {
	r.mu.Lock()
	fn(&r.status)
	r.status.UpdaterVersion = r.Version
	r.status.HeartbeatAt = r.now().UTC()
	st := r.status
	err := r.Shared().WriteStatus(&st)
	r.mu.Unlock()
	if err != nil {
		slog.Warn("write status.json", "err", err)
	}
}

// failure is an error with a user-facing message (shown in the console).
type failure struct {
	msg string
	err error
}

func (f *failure) Error() string {
	if f.err == nil {
		return f.msg
	}
	return f.msg + ": " + f.err.Error()
}
func (f *failure) Unwrap() error { return f.err }

func fail(err error, format string, args ...any) error {
	return &failure{msg: fmt.Sprintf(format, args...), err: err}
}

// snapshot is a file as found before the switch.
type snapshot struct {
	data []byte
	fi   os.FileInfo
}

func readSnapshot(path string) (*snapshot, error) {
	fi, err := os.Stat(path)
	if err != nil {
		return nil, err
	}
	if !fi.Mode().IsRegular() {
		return nil, fmt.Errorf("%s is not a regular file", path)
	}
	b, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	return &snapshot{data: b, fi: fi}, nil
}

// writeAs atomically writes data to path with the mode and owner of like.
func writeAs(path string, data []byte, like os.FileInfo) error {
	perm := os.FileMode(0o644)
	uid, gid := -1, -1
	if like != nil {
		perm = like.Mode().Perm()
		if u, g, ok := fileOwner(like); ok {
			uid, gid = u, g
		}
	}
	return writeFileAtomic(path, data, perm, uid, gid)
}

// job holds per-run state.
type job struct {
	req      *Request
	env      *snapshot            // .env as found
	vendor   map[string]*snapshot // VendorFiles present in the install dir
	changed  []string             // vendor files the switch replaced
	proxy    bool                 // a Caddyfile changed: recreate caddy
	from     string
	work     string
	manifest *release.Manifest
	base     *url.URL
	fetch    []release.Artifact
	images   []string          // tarballs to docker load
	expectID map[string]string // image ref -> image identity (see release.RootFSDigest)
	deploy   string            // deploy files extracted from the new image
	backup   string            // backup path
	stopped  bool              // the backup step stopped the gateway
	switched bool
}

// Execute runs one upgrade request to completion and returns the final job.
func (r *Runner) Execute(ctx context.Context, req *Request) Job {
	start := r.now().UTC()
	steps := []Step{}
	for _, k := range []string{StepVerify, StepDownload, StepLoad, StepBackup, StepSwitch, StepHealth} {
		steps = append(steps, Step{Key: k, State: StepPending})
	}
	r.update(func(st *Status) {
		st.Job = &Job{
			ID: req.ID, Source: req.Source, To: req.Version, RequestedBy: req.RequestedBy,
			State: StateRunning, Steps: steps, StartedAt: start,
		}
	})
	slog.Info("upgrade started", "id", req.ID, "source", req.Source, "to", req.Version, "by", req.RequestedBy)

	j := &job{req: req, work: r.workDir()}
	err := r.run(ctx, j)
	state := StateSucceeded
	if err != nil {
		state = StateFailed
		slog.Error("upgrade failed", "id", req.ID, "err", err)
		switch {
		case j.switched:
			r.update(func(st *Status) {
				st.Job.Steps = append(st.Job.Steps, Step{Key: StepRollback, State: StepPending})
			})
			if rerr := r.rollback(context.WithoutCancel(ctx), j); rerr != nil {
				slog.Error("rollback failed", "id", req.ID, "err", rerr)
				state = StateRollbackFailed
				err = fmt.Errorf("%w；自动回滚也失败了：%v", err, rerr)
			} else {
				state = StateRolledBack
			}
		case j.stopped:
			// Failed between stopping the gateway for the backup and the
			// switch: nothing changed, start the current version again.
			if serr := r.compose(context.WithoutCancel(ctx), nil, io.Discard, "up", "-d", GatewayService); serr != nil {
				err = fmt.Errorf("%w；重新启动当前版本也失败了：%v", err, serr)
			}
		}
	}
	if state == StateSucceeded {
		r.selfUpdate(j)
		os.Remove(r.Shared().Path(PackageFile))
		os.Remove(r.Shared().Path(SigFile))
		os.Remove(r.Shared().Path(UploadInfo))
	}
	if state == StateSucceeded || state == StateFailed || state == StateRolledBack {
		clearDir(j.work)
	}
	end := r.now().UTC()
	r.update(func(st *Status) {
		st.Job.State, st.Job.FinishedAt = state, &end
		if err != nil {
			st.Job.Error = err.Error()
		}
		for i := range st.Job.Steps {
			if st.Job.Steps[i].State == StepPending {
				st.Job.Steps[i].State = StepSkipped
			}
		}
	})
	slog.Info("upgrade finished", "id", req.ID, "state", state)
	done := *r.Status().Job
	r.recordHistory(done)
	os.Remove(filepath.Join(r.InstallDir, jobFile))
	return done
}

// step runs fn as step key, recording progress in status.json.
func (r *Runner) step(key string, fn func(detail func(string)) error) error {
	t := r.now().UTC()
	r.setStep(key, func(s *Step) { s.State, s.StartedAt, s.Detail = StepActive, &t, "" })
	err := fn(func(d string) { r.setStep(key, func(s *Step) { s.Detail = d }) })
	e := r.now().UTC()
	r.setStep(key, func(s *Step) {
		s.FinishedAt = &e
		s.State = StepDone
		if err != nil {
			s.State = StepFailed
		}
	})
	return err
}

func (r *Runner) setStep(key string, fn func(*Step)) {
	r.update(func(st *Status) {
		if st.Job == nil {
			return
		}
		for i := range st.Job.Steps {
			if st.Job.Steps[i].Key == key {
				fn(&st.Job.Steps[i])
			}
		}
	})
}

// installedVersion is GATEWAY_IMAGE_TAG from .env, else the compose default.
func (r *Runner) installedVersion(env []byte) string {
	if v := strings.TrimSpace(EnvValue(env, TagEnv)); v != "" {
		return v
	}
	for _, f := range r.composeFiles() {
		if b, err := os.ReadFile(r.inInstall(f)); err == nil {
			if v := ComposeDefaultTag(b); v != "" {
				return v
			}
		}
	}
	return ""
}

func (r *Runner) run(ctx context.Context, j *job) error {
	var err error
	if j.env, err = readSnapshot(r.envPath()); err != nil {
		return fail(err, "读取安装目录的 .env 失败")
	}
	for _, f := range r.composeFiles() {
		if _, err := os.Stat(r.inInstall(f)); err != nil {
			return fail(err, "读取 compose 文件 %s 失败", f)
		}
	}
	j.vendor = map[string]*snapshot{}
	for _, name := range VendorFiles {
		s, err := readSnapshot(filepath.Join(r.InstallDir, name))
		if errors.Is(err, os.ErrNotExist) {
			continue
		}
		if err != nil {
			return fail(err, "读取 %s 失败", name)
		}
		j.vendor[name] = s
	}
	j.from = r.installedVersion(j.env.data)
	r.update(func(st *Status) { st.Job.From = j.from })
	r.saveRunningJob()
	if !ValidVersion(j.from) {
		return fail(nil, "当前安装的版本号 %q 不是正式版本，无法一键升级", j.from)
	}
	if !release.Newer(j.req.Version, j.from) {
		return fail(nil, "目标版本 %s 不比当前版本 %s 新，不支持降级或重装", j.req.Version, j.from)
	}
	clearDir(j.work)
	if err := os.MkdirAll(j.work, 0o700); err != nil {
		return err
	}

	if err := r.step(StepVerify, func(detail func(string)) error { return r.verify(ctx, j, detail) }); err != nil {
		return err
	}
	if err := r.step(StepDownload, func(detail func(string)) error { return r.download(ctx, j, detail) }); err != nil {
		return err
	}
	if err := r.step(StepLoad, func(detail func(string)) error { return r.load(ctx, j, detail) }); err != nil {
		return err
	}
	if err := r.step(StepBackup, func(detail func(string)) error { return r.backupState(ctx, j, detail) }); err != nil {
		return err
	}
	if err := r.step(StepSwitch, func(detail func(string)) error { return r.switchVersion(ctx, j, detail) }); err != nil {
		return err
	}
	return r.step(StepHealth, func(detail func(string)) error {
		return r.waitHealthy(ctx, j.req.Version, true, detail)
	})
}

func (r *Runner) verify(ctx context.Context, j *job, detail func(string)) error {
	switch j.req.Source {
	case SourceOnline:
		raw, set := EnvLookup(j.env.data, release.UpdateURLEnv)
		if !set {
			raw = release.DefaultUpdateURL
		}
		raw = strings.TrimSpace(raw)
		if raw == "" {
			return fail(nil, "在线更新已关闭（.env 中 %s 为空），请使用离线升级包", release.UpdateURLEnv)
		}
		base, err := url.Parse(raw)
		if err != nil || (base.Scheme != "https" && base.Scheme != "http") || base.Host == "" {
			return fail(err, "%s 不是有效的 http(s) 地址", release.UpdateURLEnv)
		}
		fctx, cancel := context.WithTimeout(ctx, 60*time.Second)
		defer cancel()
		m, err := release.FetchManifest(fctx, r.HTTP, r.verifier(), raw, release.UserAgent("updater", r.Version))
		if err != nil {
			return fail(err, "获取或校验版本信息失败")
		}
		if m.Version != j.req.Version {
			return fail(nil, "发布站当前的最新版本是 %s，不是请求的 %s，请重新检查更新", m.Version, j.req.Version)
		}
		if !m.DirectUpgrade(j.from) {
			return fail(nil, "%s 不能直接升级到 %s，需先升级到 %s 或更高版本", j.from, m.Version, m.MinUpgradeFrom)
		}
		imgs := m.Images("linux", r.Arch)
		hasGateway := false
		j.expectID = map[string]string{}
		local := map[string]string{}
		for _, a := range imgs {
			if a.Name == GatewayImage && a.Tag == m.Version {
				hasGateway = true
			}
			j.expectID[a.ImageRef()] = a.RootFS
			if id, err := r.imageRootFS(ctx, a.ImageRef()); err == nil {
				local[a.ImageRef()] = id
			}
		}
		if !hasGateway {
			return fail(nil, "版本 %s 没有 linux/%s 的网关镜像", m.Version, r.Arch)
		}
		j.manifest, j.base = m, base
		j.fetch = release.ImagesToFetch(m, "linux", r.Arch, local)
		detail(fmt.Sprintf("版本信息签名有效：%s，需下载 %d 个镜像", m.Version, len(j.fetch)))
	case SourceOffline:
		d := r.Shared()
		sig, err := readLimited(d.Path(SigFile), release.MaxSignatureSize)
		if err != nil {
			return fail(err, "读取离线升级包签名失败")
		}
		dst := filepath.Join(j.work, "package.tar.gz")
		n, err := CopyVerified(r.verifier(), d.Path(PackageFile), dst, sig, MaxPackageSize)
		if err != nil {
			return fail(err, "离线升级包签名校验失败")
		}
		detail(fmt.Sprintf("离线升级包签名有效（%s）", humanBytes(n)))
	}
	return nil
}

func (r *Runner) download(ctx context.Context, j *job, detail func(string)) error {
	if j.req.Source == SourceOffline {
		return r.unpackOffline(j, detail)
	}
	if len(j.fetch) == 0 {
		detail("所需镜像本机都已存在，无需下载")
		return nil
	}
	var total int64
	for _, a := range j.fetch {
		total += a.Size
	}
	if err := r.checkSpace(j.work, total*2); err != nil {
		return err
	}
	var skipped []string
	for ref := range j.expectID {
		found := false
		for _, a := range j.fetch {
			if a.ImageRef() == ref {
				found = true
			}
		}
		if !found {
			skipped = append(skipped, ref)
		}
	}
	sort.Strings(skipped)
	var done int64
	for i, a := range j.fetch {
		u, err := release.ResolveURL(j.base, a.URL)
		if err != nil {
			return fail(err, "镜像地址无效")
		}
		dst := filepath.Join(j.work, fmt.Sprintf("image-%d.tar.gz", i))
		f, err := os.OpenFile(dst, os.O_WRONLY|os.O_CREATE|os.O_TRUNC, 0o600)
		if err != nil {
			return err
		}
		pw := &progress{every: time.Second, now: r.now, report: func(n int64) {
			msg := fmt.Sprintf("正在下载 %s：%s / %s", a.ImageRef(), humanBytes(done+n), humanBytes(total))
			if len(skipped) > 0 {
				msg += "（跳过未变化的 " + strings.Join(skipped, "、") + "）"
			}
			detail(msg)
		}}
		dctx, cancel := context.WithTimeout(ctx, 2*time.Hour)
		sum, err := release.Download(dctx, r.HTTP, u, release.UserAgent("updater", r.Version), io.MultiWriter(f, pw), a.Size, a.SHA256)
		cancel()
		if cerr := f.Close(); err == nil {
			err = cerr
		}
		if err != nil {
			return fail(err, "下载 %s 失败", a.ImageRef())
		}
		sctx, cancel := context.WithTimeout(ctx, 30*time.Second)
		sig, err := release.Fetch(sctx, r.HTTP, u+".sig", release.UserAgent("updater", r.Version), release.MaxSignatureSize)
		cancel()
		if err != nil {
			return fail(err, "下载 %s 的签名失败", a.ImageRef())
		}
		if err := r.verifier().VerifyDigest(release.PurposeFile, sum, sig); err != nil {
			return fail(err, "%s 签名校验失败", a.ImageRef())
		}
		done += a.Size
		j.images = append(j.images, dst)
		r.update(func(st *Status) { st.Job.Downloaded = done })
	}
	msg := fmt.Sprintf("已下载并校验 %d 个镜像，共 %s", len(j.fetch), humanBytes(done))
	if len(skipped) > 0 {
		msg += "；未变化、已跳过：" + strings.Join(skipped, "、")
	}
	detail(msg)
	return nil
}

// unpackOffline extracts the image tar from the verified delivery bundle and
// reads the identity of every image in it (checked again after docker load).
func (r *Runner) unpackOffline(j *job, detail func(string)) error {
	pkg := filepath.Join(j.work, "package.tar.gz")
	dst := filepath.Join(j.work, "images.tar")
	info, err := ScanPackage(pkg, func(size int64, src io.Reader) error {
		if err := r.checkSpace(j.work, size); err != nil {
			return err
		}
		f, err := os.OpenFile(dst, os.O_WRONLY|os.O_CREATE|os.O_TRUNC, 0o600)
		if err != nil {
			return err
		}
		_, err = io.Copy(f, src)
		if cerr := f.Close(); err == nil {
			err = cerr
		}
		return err
	})
	if err != nil {
		var f *failure
		if errors.As(err, &f) {
			return err
		}
		return fail(err, "解开离线升级包失败")
	}
	if info.Version != j.req.Version {
		return fail(nil, "离线升级包版本是 %s，不是请求的 %s", info.Version, j.req.Version)
	}
	os.Remove(pkg)
	imgs, err := release.TarballImages(dst)
	if err != nil {
		return fail(err, "离线升级包中的镜像文件无效")
	}
	gwRef := GatewayImage + ":" + j.req.Version
	j.expectID = map[string]string{}
	var gw *release.SavedImage
	for i, img := range imgs {
		if img.HasTag(gwRef) {
			gw = &imgs[i]
		}
		for _, t := range img.RepoTags {
			j.expectID[t] = img.RootFS
		}
	}
	if gw == nil {
		return fail(nil, "离线升级包中没有网关镜像 %s", gwRef)
	}
	if gw.Arch != r.Arch {
		return fail(nil, "离线升级包是 linux/%s 的，本机是 linux/%s", gw.Arch, r.Arch)
	}
	j.images = append(j.images, dst)
	detail(fmt.Sprintf("已解出 %d 个镜像（离线包，无需下载）", len(imgs)))
	return nil
}

func (r *Runner) load(ctx context.Context, j *job, detail func(string)) error {
	for _, img := range j.images {
		detail("正在导入镜像…")
		if err := r.cmd().Run(ctx, r.InstallDir, nil, io.Discard, "docker", "load", "-i", img); err != nil {
			return fail(err, "导入镜像失败")
		}
		os.Remove(img)
	}
	ref := GatewayImage + ":" + j.req.Version
	id, err := r.imageID(ctx, ref)
	if err != nil {
		return fail(err, "导入后找不到镜像 %s", ref)
	}
	refs := make([]string, 0, len(j.expectID))
	for want := range j.expectID {
		refs = append(refs, want)
	}
	sort.Strings(refs)
	for _, want := range refs {
		got, err := r.imageRootFS(ctx, want)
		if err != nil || !strings.EqualFold(got, j.expectID[want]) {
			return fail(err, "镜像 %s 的内容与已签名的版本信息不一致", want)
		}
	}
	// Deploy files of the new release, from the (verified) image itself.
	name := "rst-zabbix-upgrade-" + j.req.ID
	j.deploy = filepath.Join(j.work, "deploy")
	if err := os.MkdirAll(j.deploy, 0o700); err != nil {
		return err
	}
	_ = r.cmd().Run(ctx, r.InstallDir, nil, io.Discard, "docker", "rm", "-f", name)
	if err := r.cmd().Run(ctx, r.InstallDir, nil, io.Discard, "docker", "create", "--name", name, id); err != nil {
		return fail(err, "读取新版本部署文件失败")
	}
	cpErr := r.cmd().Run(ctx, r.InstallDir, nil, io.Discard, "docker", "cp", name+":"+DeployDirInImage+"/.", j.deploy)
	_ = r.cmd().Run(context.WithoutCancel(ctx), r.InstallDir, nil, io.Discard, "docker", "rm", "-f", name)
	if cpErr != nil {
		return fail(cpErr, "新版本镜像中没有部署文件，不能一键升级，请用离线交付包手动升级")
	}
	if _, err := os.Stat(filepath.Join(j.deploy, DefaultComposeFile)); err != nil {
		return fail(err, "新版本镜像中缺少 %s", DefaultComposeFile)
	}
	detail("镜像已导入：" + ref)
	return nil
}

// backupState stops the gateway and saves its state volume (/app/state) as
// a tar.gz under <install>/backups, using the current (old) image.
func (r *Runner) backupState(ctx context.Context, j *job, detail func(string)) error {
	var du bytes.Buffer
	var size int64
	if err := r.compose(ctx, nil, &du, "exec", "-T", GatewayService, "du", "-sk", StateParent+"/"+StateName); err == nil {
		if f := strings.Fields(du.String()); len(f) > 0 {
			if kb, err := strconv.ParseInt(f[0], 10, 64); err == nil {
				size = kb << 10
			}
		}
	}
	if err := r.checkSpace(r.backupDir(), size); err != nil {
		return err
	}
	if err := os.MkdirAll(r.backupDir(), 0o700); err != nil {
		return err
	}
	name := fmt.Sprintf("%s%s-to-%s-%s%s", backupPrefix, j.from, j.req.Version, r.now().Format("20060102-150405"), backupSuffix)
	path := filepath.Join(r.backupDir(), name)
	detail("正在停止网关…")
	j.stopped = true
	if err := r.compose(ctx, nil, io.Discard, "stop", GatewayService); err != nil {
		return fail(err, "停止网关失败")
	}
	f, err := os.OpenFile(path, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0o600)
	if err != nil {
		return err
	}
	detail("正在备份网关数据（" + humanBytes(size) + "）…")
	cw := &countWriter{w: f}
	err = r.compose(ctx, nil, cw, "run", "--rm", "--no-deps", "-T", "--entrypoint", "tar", GatewayService,
		"czf", "-", "-C", StateParent, StateName)
	if cerr := f.Close(); err == nil {
		err = cerr
	}
	if err == nil && cw.n == 0 {
		err = errors.New("empty backup")
	}
	if err != nil {
		os.Remove(path)
		return fail(err, "网关数据备份失败")
	}
	j.backup = path
	r.update(func(st *Status) { st.Job.Backup = name })
	r.pruneBackups()
	detail(fmt.Sprintf("已备份到 backups/%s（%s）", name, humanBytes(cw.n)))
	return nil
}

func (r *Runner) switchVersion(ctx context.Context, j *job, detail func(string)) error {
	// Copies for manual recovery (kept when a rollback fails or the updater
	// is interrupted).
	rb := filepath.Join(j.work, "rollback")
	if err := os.MkdirAll(rb, 0o700); err != nil {
		return err
	}
	if err := os.WriteFile(filepath.Join(rb, ".env"), j.env.data, 0o600); err != nil {
		return err
	}
	for name, s := range j.vendor {
		if err := os.WriteFile(filepath.Join(rb, name), s.data, 0o600); err != nil {
			return err
		}
	}
	j.switched = true // from here on a failure restores the previous files and data
	names := make([]string, 0, len(j.vendor))
	for name := range j.vendor {
		names = append(names, name)
	}
	sort.Strings(names)
	for _, name := range names {
		old := j.vendor[name]
		nb, err := os.ReadFile(filepath.Join(j.deploy, name))
		if err != nil || bytes.Equal(nb, old.data) {
			continue // not shipped by this release, or unchanged
		}
		dst := filepath.Join(r.InstallDir, name)
		if err := writeAs(dst+".bak", old.data, old.fi); err != nil {
			return fail(err, "备份 %s 失败", name)
		}
		j.changed = append(j.changed, name)
		if strings.HasPrefix(name, "Caddyfile") {
			j.proxy = true
		}
		if err := writeAs(dst, nb, old.fi); err != nil {
			return fail(err, "写入 %s 失败", name)
		}
	}
	env := SetEnv(j.env.data, TagEnv, j.req.Version)
	if _, ok := EnvLookup(env, AppVersionEnv); ok {
		env = SetEnv(env, AppVersionEnv, j.req.Version)
	}
	if err := writeAs(r.envPath()+".bak", j.env.data, j.env.fi); err != nil {
		return fail(err, "备份 .env 失败")
	}
	if err := writeAs(r.envPath(), env, j.env.fi); err != nil {
		return fail(err, "写入 .env 失败")
	}
	detail("正在启动 " + j.req.Version + "…")
	if err := r.compose(ctx, nil, io.Discard, "up", "-d"); err != nil {
		return fail(err, "启动新版本失败")
	}
	if j.proxy {
		// Caddyfile is a bind-mounted file, invisible to compose's config hash.
		if err := r.compose(ctx, nil, io.Discard, "up", "-d", "--no-deps", "--force-recreate", ProxyService); err != nil {
			return fail(err, "重新创建 %s 失败", ProxyService)
		}
	}
	msg := "已切换到 " + j.req.Version
	if len(j.changed) > 0 {
		msg += "，已更新 " + strings.Join(j.changed, "、") + "（原文件保存为 .bak）"
	}
	detail(msg)
	return nil
}

func (r *Runner) rollback(ctx context.Context, j *job) error {
	return r.step(StepRollback, func(detail func(string)) error {
		detail("正在停止新版本…")
		_ = r.compose(ctx, nil, io.Discard, "stop", GatewayService)
		for _, name := range j.changed {
			s := j.vendor[name]
			if err := writeAs(filepath.Join(r.InstallDir, name), s.data, s.fi); err != nil {
				return fail(err, "恢复 %s 失败", name)
			}
		}
		if err := writeAs(r.envPath(), j.env.data, j.env.fi); err != nil {
			return fail(err, "恢复 .env 失败")
		}
		if j.backup != "" {
			detail("正在恢复网关数据备份…")
			f, err := os.Open(j.backup)
			if err != nil {
				return err
			}
			script := "find " + StateParent + "/" + StateName + " -mindepth 1 -delete && tar xzf - -C " + StateParent
			err = r.compose(ctx, f, io.Discard, "run", "--rm", "--no-deps", "-T", "--entrypoint", "sh", GatewayService, "-c", script)
			f.Close()
			if err != nil {
				return fail(err, "恢复网关数据失败，备份文件 %s", j.backup)
			}
		}
		detail("正在启动 " + j.from + "…")
		if err := r.compose(ctx, nil, io.Discard, "up", "-d"); err != nil {
			return fail(err, "启动原版本失败")
		}
		if j.proxy {
			if err := r.compose(ctx, nil, io.Discard, "up", "-d", "--no-deps", "--force-recreate", ProxyService); err != nil {
				return fail(err, "重新创建 %s 失败", ProxyService)
			}
		}
		if err := r.waitHealthy(ctx, j.from, false, detail); err != nil {
			return err
		}
		detail("已恢复到 " + j.from + "，网关数据已恢复到升级前的备份")
		return nil
	})
}

// waitHealthy polls /healthz until it answers 200 three times in a row
// (with the expected version when strict; old releases send no header).
func (r *Runner) waitHealthy(ctx context.Context, version string, strict bool, detail func(string)) error {
	timeout := r.HealthTimeout
	if timeout == 0 {
		timeout = 5 * time.Minute
	}
	poll := r.Poll
	if poll == 0 {
		poll = 2 * time.Second
	}
	deadline := r.now().Add(timeout)
	ok, last := 0, ""
	detail("等待 " + version + " 就绪…")
	for {
		code, v, err := r.probe(ctx)
		switch {
		case err != nil:
			ok, last = 0, err.Error()
		case code != http.StatusOK:
			ok, last = 0, fmt.Sprintf("HTTP %d", code)
		case v != version && (strict || v != ""):
			ok, last = 0, fmt.Sprintf("运行的是 %q", v)
		default:
			ok++
		}
		if ok >= 3 {
			detail(version + " 运行正常")
			return nil
		}
		if r.now().After(deadline) {
			err := fail(nil, "%s 在 %s 内没有正常启动（最后一次检查：%s）", version, timeout, last)
			detail(err.Error())
			return err
		}
		select {
		case <-ctx.Done():
			return ctx.Err()
		case <-time.After(poll):
		}
	}
}

// probe asks the gateway for /healthz from inside its container (the
// gateway publishes no host port; Caddy fronts it).
func (r *Runner) probe(ctx context.Context) (int, string, error) {
	if r.Health != nil {
		return r.Health(ctx)
	}
	ctx, cancel := context.WithTimeout(ctx, 20*time.Second)
	defer cancel()
	var out bytes.Buffer
	if err := r.compose(ctx, nil, &out, "exec", "-T", GatewayService, "python", "-c", healthScript); err != nil {
		return 0, "", err
	}
	return parseProbe(out.String())
}

// parseProbe reads healthScript's output: its last line is
// "<status> <version>" (version empty for releases without the header).
func parseProbe(out string) (int, string, error) {
	lines := strings.Split(strings.TrimSpace(out), "\n")
	f := strings.Fields(lines[len(lines)-1])
	if len(f) == 0 || len(f) > 2 {
		return 0, "", fmt.Errorf("unexpected health probe output %q", strings.TrimSpace(out))
	}
	code, err := strconv.Atoi(f[0])
	if err != nil {
		return 0, "", fmt.Errorf("unexpected health probe output %q", strings.TrimSpace(out))
	}
	version := ""
	if len(f) == 2 {
		version = f[1]
	}
	return code, version, nil
}

// compose runs docker compose for the install: always with the configured
// compose file(s) and the install's .env, from the install directory.
func (r *Runner) compose(ctx context.Context, stdin io.Reader, stdout io.Writer, args ...string) error {
	full := []string{"compose"}
	for _, f := range r.composeFiles() {
		full = append(full, "-f", f)
	}
	full = append(full, "--env-file", r.envPath())
	return r.cmd().Run(ctx, r.InstallDir, stdin, stdout, "docker", append(full, args...)...)
}

func (r *Runner) imageID(ctx context.Context, ref string) (string, error) {
	var out bytes.Buffer
	if err := r.cmd().Run(ctx, r.InstallDir, nil, &out, "docker", "image", "inspect", "--format", "{{.Id}}", ref); err != nil {
		return "", err
	}
	return strings.TrimSpace(out.String()), nil
}

// imageRootFS returns the store-independent identity of a local image
// (release.RootFSDigest of its layer diff IDs).
func (r *Runner) imageRootFS(ctx context.Context, ref string) (string, error) {
	var out bytes.Buffer
	if err := r.cmd().Run(ctx, r.InstallDir, nil, &out, "docker", "image", "inspect", "--format",
		"{{range .RootFS.Layers}}{{println .}}{{end}}", ref); err != nil {
		return "", err
	}
	return release.RootFSFromInspect(out.String())
}

func (r *Runner) checkSpace(dir string, need int64) error {
	free, ok := freeBytes(dir)
	if !ok {
		return nil
	}
	const reserve = 1 << 30
	if need < 0 {
		need = 0
	}
	if free < uint64(need)+reserve {
		return fail(nil, "%s 所在磁盘剩余 %s，至少需要 %s", dir, humanBytes(int64(free)), humanBytes(need+reserve))
	}
	return nil
}

// pruneBackups keeps the newest KeepBackups upgrade backups.
func (r *Runner) pruneBackups() {
	keep := r.KeepBackups
	if keep <= 0 {
		keep = 3
	}
	entries, err := os.ReadDir(r.backupDir())
	if err != nil {
		return
	}
	type f struct {
		name string
		mod  time.Time
	}
	var files []f
	for _, e := range entries {
		if e.Type().IsRegular() && strings.HasPrefix(e.Name(), backupPrefix) && strings.HasSuffix(e.Name(), backupSuffix) {
			if fi, err := e.Info(); err == nil {
				files = append(files, f{e.Name(), fi.ModTime()})
			}
		}
	}
	sort.Slice(files, func(a, b int) bool { return files[a].mod.After(files[b].mod) })
	for i := keep; i < len(files); i++ {
		os.Remove(filepath.Join(r.backupDir(), files[i].name))
	}
}

// selfUpdate replaces the updater binary with the one shipped in the new
// release (it came from the signature-verified image).
func (r *Runner) selfUpdate(j *job) {
	if r.ExePath == "" || j.deploy == "" {
		return
	}
	nb, err := os.ReadFile(filepath.Join(j.deploy, UpdaterBinary))
	if err != nil || len(nb) == 0 {
		return
	}
	cur, _ := os.ReadFile(r.ExePath)
	if bytes.Equal(nb, cur) {
		return
	}
	tmp := r.ExePath + ".new"
	if err := os.WriteFile(tmp, nb, 0o755); err != nil {
		slog.Warn("self-update: write", "err", err)
		return
	}
	if err := os.Chmod(tmp, 0o755); err != nil {
		os.Remove(tmp)
		slog.Warn("self-update: chmod", "err", err)
		return
	}
	if err := os.Rename(tmp, r.ExePath); err != nil {
		os.Remove(tmp)
		slog.Warn("self-update: rename", "err", err)
		return
	}
	slog.Info("updater binary replaced; restarting")
	r.Restart = true
}

func clearDir(dir string) {
	if dir != "" {
		_ = os.RemoveAll(dir)
	}
}

type countWriter struct {
	w io.Writer
	n int64
}

func (c *countWriter) Write(p []byte) (int, error) {
	n, err := c.w.Write(p)
	c.n += int64(n)
	return n, err
}

// progress reports bytes written at most once per interval.
type progress struct {
	n      int64
	last   time.Time
	every  time.Duration
	now    func() time.Time
	report func(int64)
}

func (p *progress) Write(b []byte) (int, error) {
	p.n += int64(len(b))
	if t := p.now(); t.Sub(p.last) >= p.every {
		p.last = t
		p.report(p.n)
	}
	return len(b), nil
}

func humanBytes(n int64) string {
	switch {
	case n >= 1<<30:
		return fmt.Sprintf("%.1f GB", float64(n)/(1<<30))
	case n >= 1<<20:
		return fmt.Sprintf("%.1f MB", float64(n)/(1<<20))
	case n >= 1<<10:
		return fmt.Sprintf("%.0f KB", float64(n)/(1<<10))
	default:
		return fmt.Sprintf("%d B", n)
	}
}
