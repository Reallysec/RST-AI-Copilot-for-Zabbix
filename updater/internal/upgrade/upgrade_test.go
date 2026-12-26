// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.

package upgrade

import (
	"archive/tar"
	"bytes"
	"compress/gzip"
	"context"
	"crypto/ed25519"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"rstzabbix/updater/internal/release"
)

// fakeDocker simulates the docker CLI against an install directory. An
// online "image tarball" is gzipped text, one "ref diffid" pair per line; an
// offline bundle carries a real (tiny) `docker save` tar.
type fakeDocker struct {
	mu          sync.Mutex
	dir         string
	images      map[string]string // ref -> the single layer diff ID
	running     string            // version of the running gateway ("" = stopped)
	calls       []string          // compose calls without the -f/--env-file prefix
	composeArgs []string          // the prefix of the last compose call
	restored    []byte
	recreated   int    // caddy force-recreates
	failUp      string // version whose `up -d` fails
	failBackup  bool
	noDeploy    bool // image has no deploy files
	sameCaddy   bool // the release ships an unchanged Caddyfile
}

func newFakeDocker(dir string) *fakeDocker {
	return &fakeDocker{dir: dir, images: map[string]string{}}
}

func (f *fakeDocker) envVersion() string {
	b, _ := os.ReadFile(filepath.Join(f.dir, ".env"))
	return EnvValue(b, TagEnv)
}

// stripCompose turns "compose -f a -f b --env-file e REST" into "compose REST".
func (f *fakeDocker) stripCompose(args []string) []string {
	if len(args) == 0 || args[0] != "compose" {
		return args
	}
	i := 1
	for i+1 < len(args) && (args[i] == "-f" || args[i] == "--env-file") {
		i += 2
	}
	f.composeArgs = append([]string(nil), args[1:i]...)
	return append([]string{"compose"}, args[i:]...)
}

func (f *fakeDocker) Run(ctx context.Context, dir string, stdin io.Reader, stdout io.Writer, name string, args ...string) error {
	f.mu.Lock()
	defer f.mu.Unlock()
	if dir != f.dir {
		return fmt.Errorf("docker run from %q, want the install dir", dir)
	}
	args = f.stripCompose(args)
	line := strings.Join(args, " ")
	f.calls = append(f.calls, line)
	switch {
	case strings.HasPrefix(line, "image inspect"):
		ref := args[len(args)-1]
		id, ok := f.images[ref]
		if !ok {
			return errors.New("no such image")
		}
		fmt.Fprintln(stdout, id)
	case strings.HasPrefix(line, "load -i "):
		return f.load(args[2])
	case strings.HasPrefix(line, "create "), strings.HasPrefix(line, "rm -f"):
	case strings.HasPrefix(line, "cp "):
		if f.noDeploy {
			return errors.New("no such path")
		}
		if !strings.HasSuffix(args[1], ":"+DeployDirInImage+"/.") {
			return fmt.Errorf("cp from %q", args[1])
		}
		dst := args[len(args)-1]
		var ver string
		for ref := range f.images {
			if v, ok := strings.CutPrefix(ref, GatewayImage+":"); ok && release.Newer(v, ver) {
				ver = v
			}
		}
		os.WriteFile(filepath.Join(dst, "docker-compose.prod.yml"), []byte("compose ${GATEWAY_IMAGE_TAG:-"+ver+"}\n"), 0o644)
		os.WriteFile(filepath.Join(dst, "docker-compose.sso.yml"), []byte("sso "+ver+"\n"), 0o644)
		caddy := "caddy " + ver + "\n"
		if f.sameCaddy {
			caddy = "caddy 1.2.0\n"
		}
		os.WriteFile(filepath.Join(dst, "Caddyfile"), []byte(caddy), 0o644)
		os.WriteFile(filepath.Join(dst, UpdaterBinary), []byte("updater "+ver), 0o755)
	case line == "compose exec -T gateway du -sk /app/state":
		if f.running == "" {
			return errors.New("service not running")
		}
		fmt.Fprint(stdout, "12\t/app/state\n")
	case strings.HasPrefix(line, "compose exec -T gateway python -c "):
		if f.running == "" {
			return errors.New("service not running")
		}
		if !strings.Contains(args[len(args)-1], HealthURL) || !strings.Contains(args[len(args)-1], VersionHeader) {
			return fmt.Errorf("bad health script %q", args[len(args)-1])
		}
		fmt.Fprintf(stdout, "200 %s\n", f.running)
	case line == "compose stop gateway":
		f.running = ""
	case line == "compose run --rm --no-deps -T --entrypoint tar gateway czf - -C /app state":
		if f.failBackup {
			return errors.New("tar: disk full")
		}
		fmt.Fprintf(stdout, "STATE-OF-%s", f.envVersion())
	case strings.HasPrefix(line, "compose run --rm --no-deps -T --entrypoint sh gateway -c "):
		if s := args[len(args)-1]; s != "find /app/state -mindepth 1 -delete && tar xzf - -C /app" {
			return fmt.Errorf("restore script %q", s)
		}
		f.restored, _ = io.ReadAll(stdin)
	case line == "compose up -d", line == "compose up -d gateway":
		v := f.envVersion()
		if v == f.failUp {
			return errors.New("container failed to start")
		}
		f.running = v
	case line == "compose up -d --no-deps --force-recreate caddy":
		f.recreated++
	default:
		return fmt.Errorf("unexpected docker %s", line)
	}
	return nil
}

// load reads a fake online image (gzipped "ref diffid" lines) or a docker
// save tar (offline bundle).
func (f *fakeDocker) load(file string) error {
	b, err := os.ReadFile(file)
	if err != nil {
		return err
	}
	if zr, err := gzip.NewReader(bytes.NewReader(b)); err == nil {
		txt, _ := io.ReadAll(zr)
		for _, l := range strings.Split(strings.TrimSpace(string(txt)), "\n") {
			ref, id, _ := strings.Cut(l, " ")
			f.images[ref] = id
		}
		return nil
	}
	files := map[string][]byte{}
	tr := tar.NewReader(bytes.NewReader(b))
	for {
		h, err := tr.Next()
		if err == io.EOF {
			break
		}
		if err != nil {
			return err
		}
		files[h.Name], _ = io.ReadAll(tr)
	}
	var man []struct {
		Config   string
		RepoTags []string
	}
	if err := json.Unmarshal(files["manifest.json"], &man); err != nil {
		return err
	}
	for _, m := range man {
		var cfg struct {
			RootFS struct {
				DiffIDs []string `json:"diff_ids"`
			} `json:"rootfs"`
		}
		json.Unmarshal(files[m.Config], &cfg)
		for _, t := range m.RepoTags {
			f.images[t] = cfg.RootFS.DiffIDs[0]
		}
	}
	return nil
}

func (f *fakeDocker) called(prefix string) bool {
	f.mu.Lock()
	defer f.mu.Unlock()
	for _, c := range f.calls {
		if strings.HasPrefix(c, prefix) {
			return true
		}
	}
	return false
}

type keypair struct {
	priv ed25519.PrivateKey
	v    *release.Verifier
}

func newKeypair(t *testing.T) keypair {
	t.Helper()
	pub, privPEM, err := release.GenerateKey()
	if err != nil {
		t.Fatal(err)
	}
	priv, err := release.ParsePrivateKey(privPEM)
	if err != nil {
		t.Fatal(err)
	}
	v, err := release.NewVerifier(pub)
	if err != nil {
		t.Fatal(err)
	}
	return keypair{priv, v}
}

func (k keypair) sign(b []byte, purpose string) []byte {
	d := sha256.Sum256(b)
	return release.SignDigest(k.priv, purpose, d[:])
}

func gz(t *testing.T, b []byte) []byte {
	t.Helper()
	var buf bytes.Buffer
	w := gzip.NewWriter(&buf)
	w.Write(b)
	w.Close()
	return buf.Bytes()
}

const (
	caddyRef = "caddy:2"
	caddyID  = "sha256:1111111111111111111111111111111111111111111111111111111111111111"
	oldID    = "sha256:2222222222222222222222222222222222222222222222222222222222222222"
	newID    = "sha256:3333333333333333333333333333333333333333333333333333333333333333"
	baseEnv  = "ZABBIX_URL=http://zbx/api_jsonrpc.php\nRST_ADMIN_TOKEN=secret\nGATEWAY_IMAGE_TAG=1.2.0\n"
)

// setup creates an install dir at version 1.2.0 with the old images loaded.
func setup(t *testing.T) (*Runner, *fakeDocker, string) {
	t.Helper()
	dir := t.TempDir()
	os.WriteFile(filepath.Join(dir, ".env"), []byte(baseEnv), 0o600)
	os.WriteFile(filepath.Join(dir, "docker-compose.prod.yml"), []byte("compose ${GATEWAY_IMAGE_TAG:-1.2.0}\n"), 0o644)
	os.WriteFile(filepath.Join(dir, "Caddyfile"), []byte("caddy 1.2.0\n"), 0o644)
	fd := newFakeDocker(dir)
	fd.images[caddyRef] = caddyID
	fd.images[GatewayImage+":1.2.0"] = oldID
	fd.running = "1.2.0"
	exe := filepath.Join(dir, "bin-updater")
	os.WriteFile(exe, []byte("updater 1.2.0"), 0o755)
	clock := time.Date(2026, 11, 13, 10, 0, 0, 0, time.UTC)
	var cmu sync.Mutex
	r := &Runner{
		InstallDir: dir, Arch: "amd64", Version: "1.2.0", Cmd: fd, ExePath: exe,
		Poll: time.Millisecond, HealthTimeout: 50 * time.Millisecond,
		Now: func() time.Time {
			cmu.Lock()
			defer cmu.Unlock()
			clock = clock.Add(10 * time.Millisecond)
			return clock
		},
		Health: func(context.Context) (int, string, error) {
			fd.mu.Lock()
			defer fd.mu.Unlock()
			if fd.running == "" {
				return 0, "", errors.New("connection refused")
			}
			return 200, fd.running, nil
		},
	}
	if err := r.Prepare(-1); err != nil {
		t.Fatal(err)
	}
	return r, fd, dir
}

// releaseSite serves a signed manifest for 1.3.0 with the gateway image and
// the (unchanged) caddy image.
type releaseSite struct {
	*httptest.Server
	hits     map[string]int
	mu       sync.Mutex
	badImage bool
}

func newReleaseSite(t *testing.T, k keypair) *releaseSite {
	t.Helper()
	gwImg := gz(t, []byte(GatewayImage+":1.3.0 "+newID+"\n"))
	cdImg := gz(t, []byte(caddyRef+" "+caddyID+"\n"))
	hexsum := func(b []byte) string { s := sha256.Sum256(b); return hex.EncodeToString(s[:]) }
	m := release.Manifest{
		Schema: 1, Product: release.Product, Version: "1.3.0", PublishedAt: time.Now().UTC(),
		Packages: []release.Artifact{
			{Kind: "image", OS: "linux", Arch: "amd64", URL: "1.3.0/gateway.image.tar.gz", Size: int64(len(gwImg)), SHA256: hexsum(gwImg), Name: GatewayImage, Tag: "1.3.0", RootFS: release.RootFSDigest([]string{newID})},
			{Kind: "image", OS: "linux", Arch: "amd64", URL: "images/caddy.image.tar.gz", Size: int64(len(cdImg)), SHA256: hexsum(cdImg), Name: "caddy", Tag: "2", RootFS: release.RootFSDigest([]string{caddyID})},
		},
	}
	mb, _ := json.Marshal(m)
	files := map[string][]byte{
		"/releases/latest.json":                    mb,
		"/releases/latest.json.sig":                k.sign(mb, release.PurposeManifest),
		"/releases/1.3.0/gateway.image.tar.gz":     gwImg,
		"/releases/1.3.0/gateway.image.tar.gz.sig": k.sign(gwImg, release.PurposeFile),
		"/releases/images/caddy.image.tar.gz":      cdImg,
		"/releases/images/caddy.image.tar.gz.sig":  k.sign(cdImg, release.PurposeFile),
	}
	s := &releaseSite{hits: map[string]int{}}
	s.Server = httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		s.mu.Lock()
		s.hits[r.URL.Path]++
		bad := s.badImage
		s.mu.Unlock()
		b, ok := files[r.URL.Path]
		if !ok {
			http.NotFound(w, r)
			return
		}
		if bad && strings.HasSuffix(r.URL.Path, "gateway.image.tar.gz.sig") {
			b = k.sign([]byte("something else"), release.PurposeFile)
		}
		w.Write(b)
	}))
	t.Cleanup(s.Close)
	return s
}

func useSite(t *testing.T, r *Runner, site *releaseSite) {
	envPath := filepath.Join(r.InstallDir, ".env")
	b, _ := os.ReadFile(envPath)
	os.WriteFile(envPath, SetEnv(b, release.UpdateURLEnv, site.URL+"/releases/latest.json"), 0o600)
}

func req(source, version string) *Request {
	return &Request{ID: NewID(), Source: source, Version: version, RequestedBy: "admin", RequestedAt: time.Now()}
}

func stepState(j Job, key string) string {
	for _, s := range j.Steps {
		if s.Key == key {
			return s.State
		}
	}
	return ""
}

func readFile(t *testing.T, p string) string {
	t.Helper()
	b, _ := os.ReadFile(p)
	return string(b)
}

func TestOnlineUpgradeSkipsUnchangedCaddy(t *testing.T) {
	k := newKeypair(t)
	r, fd, dir := setup(t)
	r.Verifier = k.v
	site := newReleaseSite(t, k)
	useSite(t, r, site)
	envBefore := readFile(t, filepath.Join(dir, ".env"))

	j := r.Execute(context.Background(), req(SourceOnline, "1.3.0"))
	if j.State != StateSucceeded {
		t.Fatalf("state %s: %s", j.State, j.Error)
	}
	if site.hits["/releases/images/caddy.image.tar.gz"] != 0 {
		t.Error("unchanged caddy image was downloaded")
	}
	if site.hits["/releases/1.3.0/gateway.image.tar.gz"] != 1 {
		t.Error("gateway image not downloaded")
	}
	if j.From != "1.2.0" || j.To != "1.3.0" || j.Downloaded == 0 {
		t.Errorf("job = %+v", j)
	}
	env := []byte(readFile(t, filepath.Join(dir, ".env")))
	if EnvValue(env, TagEnv) != "1.3.0" || EnvValue(env, "RST_ADMIN_TOKEN") != "secret" {
		t.Errorf(".env = %s", env)
	}
	if _, ok := EnvLookup(env, AppVersionEnv); ok {
		t.Error("APP_VERSION added although .env had none")
	}
	if got := readFile(t, filepath.Join(dir, ".env.bak")); got != envBefore {
		t.Errorf(".env.bak = %q", got)
	}
	if got := readFile(t, filepath.Join(dir, "docker-compose.prod.yml")); got != "compose ${GATEWAY_IMAGE_TAG:-1.3.0}\n" {
		t.Errorf("compose = %q", got)
	}
	if got := readFile(t, filepath.Join(dir, "docker-compose.prod.yml.bak")); got != "compose ${GATEWAY_IMAGE_TAG:-1.2.0}\n" {
		t.Errorf("compose.bak = %q", got)
	}
	if got := readFile(t, filepath.Join(dir, "Caddyfile")); got != "caddy 1.3.0\n" || fd.recreated != 1 {
		t.Errorf("Caddyfile = %q, caddy recreated %d times", got, fd.recreated)
	}
	// Vendor files the customer does not use are not created.
	if _, err := os.Stat(filepath.Join(dir, "docker-compose.sso.yml")); !os.IsNotExist(err) {
		t.Error("docker-compose.sso.yml created")
	}
	if !strings.HasPrefix(j.Backup, "upgrade-1.2.0-to-1.3.0-") || !strings.HasSuffix(j.Backup, ".tar.gz") {
		t.Errorf("backup name %q", j.Backup)
	}
	if got := readFile(t, filepath.Join(dir, "backups", j.Backup)); got != "STATE-OF-1.2.0" {
		t.Errorf("backup = %q", got)
	}
	if want := []string{"-f", "docker-compose.prod.yml", "--env-file", filepath.Join(dir, ".env")}; strings.Join(fd.composeArgs, " ") != strings.Join(want, " ") {
		t.Errorf("compose args %q", fd.composeArgs)
	}
	if fd.running != "1.3.0" {
		t.Errorf("running %q", fd.running)
	}
	exe, _ := os.ReadFile(r.ExePath)
	if string(exe) != "updater 1.3.0" || !r.Restart {
		t.Errorf("updater not self-updated: %q restart=%v", exe, r.Restart)
	}
	if _, err := os.Stat(filepath.Join(dir, ".upgrade")); !os.IsNotExist(err) {
		t.Error("work dir not cleaned")
	}
	st, _ := r.Shared().ReadStatus()
	if st == nil || st.Job == nil || st.Job.State != StateSucceeded {
		t.Fatalf("status.json = %+v", st)
	}
	for _, s := range st.Job.Steps {
		if s.State != StepDone {
			t.Errorf("step %s = %s", s.Key, s.State)
		}
	}
}

func TestOnlineUpgradeRollsBackWhenUnhealthy(t *testing.T) {
	k := newKeypair(t)
	r, fd, dir := setup(t)
	r.Verifier = k.v
	useSite(t, r, newReleaseSite(t, k))
	health := r.Health
	r.Health = func(ctx context.Context) (int, string, error) {
		code, v, err := health(ctx)
		if v == "1.3.0" {
			return 500, v, nil // new version starts but never becomes healthy
		}
		return code, v, err
	}
	envBefore := readFile(t, filepath.Join(dir, ".env"))

	j := r.Execute(context.Background(), req(SourceOnline, "1.3.0"))
	if j.State != StateRolledBack {
		t.Fatalf("state %s: %s", j.State, j.Error)
	}
	if stepState(j, StepHealth) != StepFailed || stepState(j, StepRollback) != StepDone {
		t.Errorf("steps = %+v", j.Steps)
	}
	if got := readFile(t, filepath.Join(dir, ".env")); got != envBefore {
		t.Errorf(".env not restored: %s", got)
	}
	if got := readFile(t, filepath.Join(dir, "docker-compose.prod.yml")); got != "compose ${GATEWAY_IMAGE_TAG:-1.2.0}\n" {
		t.Errorf("compose not restored: %q", got)
	}
	if got := readFile(t, filepath.Join(dir, "Caddyfile")); got != "caddy 1.2.0\n" || fd.recreated != 2 {
		t.Errorf("Caddyfile not restored: %q (recreated %d)", got, fd.recreated)
	}
	if string(fd.restored) != "STATE-OF-1.2.0" {
		t.Errorf("state restored from %q", fd.restored)
	}
	if fd.running != "1.2.0" {
		t.Errorf("running %q", fd.running)
	}
	if r.Restart {
		t.Error("updater must not self-update after a failed upgrade")
	}
	if !strings.Contains(j.Error, "没有正常启动") {
		t.Errorf("error = %q", j.Error)
	}

	r.Health = health // the next attempt works, a minute later
	now := r.Now
	r.Now = func() time.Time { return now().Add(time.Minute) }
	if j := r.Execute(context.Background(), req(SourceOnline, "1.3.0")); j.State != StateSucceeded {
		t.Fatalf("second attempt %s: %s", j.State, j.Error)
	}
	var got []historyRecord
	for _, l := range strings.Split(strings.TrimSpace(readFile(t, filepath.Join(dir, HistoryDir, HistoryFile))), "\n") {
		var h historyRecord
		if err := json.Unmarshal([]byte(l), &h); err != nil {
			t.Fatal(err)
		}
		got = append(got, h)
	}
	if len(got) != 2 || got[0].State != StateRolledBack || got[0].Running != "1.2.0" || got[0].Error == "" ||
		got[1].State != StateSucceeded || got[1].Running != "1.3.0" || got[1].From != "1.2.0" || got[1].FinishedAt == "" {
		t.Errorf("history = %+v", got)
	}
}

func TestOnlineUpgradeRejectsBadImageSignature(t *testing.T) {
	k := newKeypair(t)
	r, fd, dir := setup(t)
	r.Verifier = k.v
	site := newReleaseSite(t, k)
	site.badImage = true
	useSite(t, r, site)

	j := r.Execute(context.Background(), req(SourceOnline, "1.3.0"))
	if j.State != StateFailed || stepState(j, StepDownload) != StepFailed {
		t.Fatalf("state %s steps %+v", j.State, j.Steps)
	}
	if fd.called("load") || fd.called("compose up") || fd.called("compose stop") || fd.called("compose run") {
		t.Errorf("acted on an unverified image: %v", fd.calls)
	}
	if EnvValue([]byte(readFile(t, filepath.Join(dir, ".env"))), TagEnv) != "1.2.0" {
		t.Error("version changed")
	}
}

func TestOnlineUpgradeRejectsVersionMismatchAndDowngrade(t *testing.T) {
	k := newKeypair(t)
	r, fd, _ := setup(t)
	r.Verifier = k.v
	useSite(t, r, newReleaseSite(t, k))

	if j := r.Execute(context.Background(), req(SourceOnline, "1.4.0")); j.State != StateFailed || !strings.Contains(j.Error, "1.3.0") {
		t.Errorf("mismatch: %s %s", j.State, j.Error)
	}
	if j := r.Execute(context.Background(), req(SourceOnline, "1.1.0")); j.State != StateFailed || !strings.Contains(j.Error, "降级") {
		t.Errorf("downgrade: %s %s", j.State, j.Error)
	}
	if j := r.Execute(context.Background(), req(SourceOnline, "1.2.0")); j.State != StateFailed || !strings.Contains(j.Error, "降级") {
		t.Errorf("reinstall: %s %s", j.State, j.Error)
	}
	if fd.called("load") {
		t.Error("loaded images")
	}
}

func TestOnlineUpgradeHonoursMinUpgradeFromAndDisabledURL(t *testing.T) {
	k := newKeypair(t)
	r, fd, dir := setup(t)
	r.Verifier = k.v
	envPath := filepath.Join(dir, ".env")
	b, _ := os.ReadFile(envPath)
	os.WriteFile(envPath, SetEnv(b, release.UpdateURLEnv, ""), 0o600)
	if j := r.Execute(context.Background(), req(SourceOnline, "1.3.0")); j.State != StateFailed || !strings.Contains(j.Error, "在线更新已关闭") {
		t.Errorf("disabled: %s %s", j.State, j.Error)
	}

	// A manifest that requires 1.2.5 first.
	m := release.Manifest{Schema: 1, Product: release.Product, Version: "1.3.0", MinUpgradeFrom: "1.2.5", Packages: []release.Artifact{}}
	mb, _ := json.Marshal(m)
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
		if strings.HasSuffix(req.URL.Path, ".sig") {
			w.Write(k.sign(mb, release.PurposeManifest))
			return
		}
		w.Write(mb)
	}))
	defer srv.Close()
	os.WriteFile(envPath, SetEnv(b, release.UpdateURLEnv, srv.URL+"/latest.json"), 0o600)
	if j := r.Execute(context.Background(), req(SourceOnline, "1.3.0")); j.State != StateFailed || !strings.Contains(j.Error, "1.2.5") {
		t.Errorf("min_upgrade_from: %s %s", j.State, j.Error)
	}
	if fd.called("load") {
		t.Error("loaded images")
	}
}

func TestUpgradeFailsCleanlyWithoutDeployFiles(t *testing.T) {
	k := newKeypair(t)
	r, fd, _ := setup(t)
	r.Verifier = k.v
	fd.noDeploy = true
	useSite(t, r, newReleaseSite(t, k))
	j := r.Execute(context.Background(), req(SourceOnline, "1.3.0"))
	if j.State != StateFailed || stepState(j, StepLoad) != StepFailed || fd.called("compose up") || fd.called("compose stop") {
		t.Fatalf("state %s steps %+v", j.State, j.Steps)
	}
}

func TestRollbackWhenNewVersionDoesNotStart(t *testing.T) {
	k := newKeypair(t)
	r, fd, _ := setup(t)
	r.Verifier = k.v
	fd.failUp = "1.3.0"
	fd.sameCaddy = true
	useSite(t, r, newReleaseSite(t, k))
	j := r.Execute(context.Background(), req(SourceOnline, "1.3.0"))
	if j.State != StateRolledBack || stepState(j, StepSwitch) != StepFailed || fd.running != "1.2.0" {
		t.Fatalf("state %s running %q steps %+v", j.State, fd.running, j.Steps)
	}
	if fd.recreated != 0 {
		t.Errorf("caddy recreated %d times although its Caddyfile did not change", fd.recreated)
	}
}

func TestFailedBackupRestartsCurrentVersion(t *testing.T) {
	k := newKeypair(t)
	r, fd, dir := setup(t)
	r.Verifier = k.v
	fd.failBackup = true
	useSite(t, r, newReleaseSite(t, k))
	j := r.Execute(context.Background(), req(SourceOnline, "1.3.0"))
	if j.State != StateFailed || stepState(j, StepBackup) != StepFailed {
		t.Fatalf("state %s steps %+v", j.State, j.Steps)
	}
	if fd.running != "1.2.0" || !fd.called("compose up -d gateway") {
		t.Errorf("gateway not restarted: running %q calls %v", fd.running, fd.calls)
	}
	entries, _ := os.ReadDir(filepath.Join(dir, "backups"))
	if len(entries) != 0 {
		t.Errorf("partial backup left: %v", entries)
	}
}

func TestUpgradeMovesAppVersionAndUsesComposeDefault(t *testing.T) {
	k := newKeypair(t)
	r, fd, dir := setup(t)
	r.Verifier = k.v
	r.Health = nil // the real in-container probe (through the fake docker)
	// .env without GATEWAY_IMAGE_TAG (compose default 1.2.0 applies) but with APP_VERSION.
	os.WriteFile(filepath.Join(dir, ".env"), []byte("ZABBIX_URL=x\nAPP_VERSION=1.2.0\n"), 0o600)
	useSite(t, r, newReleaseSite(t, k))
	j := r.Execute(context.Background(), req(SourceOnline, "1.3.0"))
	if j.State != StateSucceeded || j.From != "1.2.0" {
		t.Fatalf("state %s from %q: %s", j.State, j.From, j.Error)
	}
	env := []byte(readFile(t, filepath.Join(dir, ".env")))
	if EnvValue(env, TagEnv) != "1.3.0" || EnvValue(env, AppVersionEnv) != "1.3.0" {
		t.Errorf(".env = %s", env)
	}
	if !fd.called("compose exec -T gateway python -c ") {
		t.Error("health not probed inside the container")
	}
}

func TestComposeFileList(t *testing.T) {
	k := newKeypair(t)
	r, fd, dir := setup(t)
	r.Verifier = k.v
	r.ComposeFile = "docker-compose.prod.yml:overlay.yml"
	useSite(t, r, newReleaseSite(t, k))
	if j := r.Execute(context.Background(), req(SourceOnline, "1.3.0")); j.State != StateFailed || !strings.Contains(j.Error, "overlay.yml") {
		t.Fatalf("missing overlay: %s %s", j.State, j.Error)
	}
	os.WriteFile(filepath.Join(dir, "overlay.yml"), []byte("services: {}\n"), 0o644)
	if j := r.Execute(context.Background(), req(SourceOnline, "1.3.0")); j.State != StateSucceeded {
		t.Fatalf("state %s: %s", j.State, j.Error)
	}
	want := "-f docker-compose.prod.yml -f overlay.yml --env-file " + filepath.Join(dir, ".env")
	if got := strings.Join(fd.composeArgs, " "); got != want {
		t.Errorf("compose args %q, want %q", got, want)
	}
}

func TestParseProbe(t *testing.T) {
	for _, c := range []struct {
		out     string
		code    int
		version string
		ok      bool
	}{
		{"200 1.3.0\n", 200, "1.3.0", true},
		{"200 \n", 200, "", true},
		{"warning: x\n503 1.3.0\n", 503, "1.3.0", true},
		{"", 0, "", false},
		{"Traceback ...\n", 0, "", false},
	} {
		code, v, err := parseProbe(c.out)
		if (err == nil) != c.ok || code != c.code || v != c.version {
			t.Errorf("parseProbe(%q) = %d %q %v", c.out, code, v, err)
		}
	}
}

// imagesTar is a tiny `docker save` of the gateway and caddy images.
func imagesTar(t *testing.T, version, arch string) []byte {
	t.Helper()
	cfg := func(diffID string) []byte {
		b, _ := json.Marshal(map[string]any{"architecture": arch, "os": "linux", "rootfs": map[string]any{"type": "layers", "diff_ids": []string{diffID}}})
		return b
	}
	man, _ := json.Marshal([]map[string]any{
		{"Config": "blobs/sha256/gw", "RepoTags": []string{GatewayImage + ":" + version}, "Layers": []string{"blobs/sha256/l1"}},
		{"Config": "blobs/sha256/cd", "RepoTags": []string{caddyRef}, "Layers": []string{"blobs/sha256/l2"}},
	})
	var buf bytes.Buffer
	tw := tar.NewWriter(&buf)
	for _, e := range []struct {
		name string
		body []byte
	}{{"blobs/sha256/l1", []byte("l1")}, {"blobs/sha256/l2", []byte("l2")}, {"blobs/sha256/gw", cfg(newID)}, {"blobs/sha256/cd", cfg(caddyID)}, {"manifest.json", man}} {
		tw.WriteHeader(&tar.Header{Name: e.name, Mode: 0o644, Size: int64(len(e.body)), Typeflag: tar.TypeReg})
		tw.Write(e.body)
	}
	tw.Close()
	return buf.Bytes()
}

// offlineBundle builds RST-AI-Copilot-for-Zabbix-<v>.tar.gz as scripts/build-release.sh does.
func offlineBundle(t *testing.T, version, composeTag string, images []byte) []byte {
	t.Helper()
	var buf bytes.Buffer
	zw := gzip.NewWriter(&buf)
	tw := tar.NewWriter(zw)
	top := BundlePrefix + "-" + version
	add := func(name string, b []byte) {
		tw.WriteHeader(&tar.Header{Name: top + "/" + name, Mode: 0o644, Size: int64(len(b)), Typeflag: tar.TypeReg})
		tw.Write(b)
	}
	tw.WriteHeader(&tar.Header{Name: top + "/", Mode: 0o755, Typeflag: tar.TypeDir})
	add(BundleImagesName(version), images)
	add("docker-compose.prod.yml", []byte("    image: rst-ai-copilot-for-zabbix-gateway:${GATEWAY_IMAGE_TAG:-"+composeTag+"}\n"))
	add("Caddyfile", []byte("caddy\n"))
	add(".env.example", []byte("LLM_API_KEY=\n"))
	add("deploy.sh", []byte("#!/bin/sh\n"))
	tw.Close()
	zw.Close()
	return buf.Bytes()
}

func placePackage(t *testing.T, r *Runner, pkg, sig []byte) {
	t.Helper()
	d := r.Shared()
	os.WriteFile(d.Path(PackageFile), pkg, 0o600)
	os.WriteFile(d.Path(SigFile), sig, 0o600)
}

func TestOfflineUpgrade(t *testing.T) {
	k := newKeypair(t)
	r, fd, dir := setup(t)
	r.Verifier = k.v
	pkg := offlineBundle(t, "1.3.0", "1.3.0", imagesTar(t, "1.3.0", "amd64"))
	placePackage(t, r, pkg, k.sign(pkg, release.PurposeFile))

	info, err := ScanPackage(r.Shared().Path(PackageFile), nil)
	if err != nil || info.Version != "1.3.0" {
		t.Fatalf("ScanPackage = %+v, %v", info, err)
	}

	j := r.Execute(context.Background(), req(SourceOffline, "1.3.0"))
	if j.State != StateSucceeded {
		t.Fatalf("state %s: %s", j.State, j.Error)
	}
	if fd.running != "1.3.0" || j.Downloaded != 0 {
		t.Errorf("running %q downloaded %d", fd.running, j.Downloaded)
	}
	if _, err := os.Stat(r.Shared().Path(PackageFile)); !os.IsNotExist(err) {
		t.Error("uploaded package not removed after success")
	}
	if EnvValue([]byte(readFile(t, filepath.Join(dir, ".env"))), TagEnv) != "1.3.0" {
		t.Error("version not switched")
	}
}

func TestOfflineUpgradeRejectsTamperedOrForeignPackage(t *testing.T) {
	k := newKeypair(t)
	r, fd, _ := setup(t)
	r.Verifier = k.v
	images := imagesTar(t, "1.3.0", "amd64")

	pkg := offlineBundle(t, "1.3.0", "1.3.0", images)
	sig := k.sign(pkg, release.PurposeFile)
	pkg[len(pkg)/2] ^= 0xff
	placePackage(t, r, pkg, sig)
	if j := r.Execute(context.Background(), req(SourceOffline, "1.3.0")); j.State != StateFailed || stepState(j, StepVerify) != StepFailed {
		t.Errorf("tampered: %s %+v", j.State, j.Steps)
	}

	arm := offlineBundle(t, "1.3.0", "1.3.0", imagesTar(t, "1.3.0", "arm64"))
	placePackage(t, r, arm, k.sign(arm, release.PurposeFile))
	if j := r.Execute(context.Background(), req(SourceOffline, "1.3.0")); j.State != StateFailed || !strings.Contains(j.Error, "arm64") {
		t.Errorf("foreign arch: %s %s", j.State, j.Error)
	}

	stale := offlineBundle(t, "1.3.0", "1.2.0", images)
	placePackage(t, r, stale, k.sign(stale, release.PurposeFile))
	if j := r.Execute(context.Background(), req(SourceOffline, "1.3.0")); j.State != StateFailed || !strings.Contains(j.Error, "docker-compose.prod.yml") {
		t.Errorf("compose tag mismatch: %s %s", j.State, j.Error)
	}

	other := newKeypair(t)
	pkg = offlineBundle(t, "1.3.0", "1.3.0", images)
	placePackage(t, r, pkg, other.sign(pkg, release.PurposeFile))
	if j := r.Execute(context.Background(), req(SourceOffline, "1.3.0")); j.State != StateFailed {
		t.Errorf("foreign key: %s", j.State)
	}

	wrongVer := offlineBundle(t, "1.4.0", "1.4.0", imagesTar(t, "1.4.0", "amd64"))
	placePackage(t, r, wrongVer, k.sign(wrongVer, release.PurposeFile))
	if j := r.Execute(context.Background(), req(SourceOffline, "1.3.0")); j.State != StateFailed || !strings.Contains(j.Error, "1.4.0") {
		t.Errorf("version mismatch: %s %s", j.State, j.Error)
	}
	if fd.called("load") {
		t.Error("loaded images from a rejected package")
	}
}

func TestLoadMarksInterruptedJob(t *testing.T) {
	r, _, dir := setup(t)
	// Only our own copy counts: the gateway can write status.json.
	r.Shared().WriteStatus(&Status{Job: &Job{ID: "forged", State: StateRunning}})
	r.Load()
	if _, err := os.Stat(filepath.Join(dir, HistoryDir, HistoryFile)); err == nil {
		t.Error("a job only status.json knows about was recorded")
	}
	r.update(func(st *Status) { st.Job = &Job{ID: "abc", From: "1.2.0", To: "1.3.0", State: StateRunning} })
	r.saveRunningJob()
	r.Shared().WriteStatus(&Status{Job: &Job{ID: "abc", State: StateRunning, Steps: []Step{{Key: StepBackup, State: StepActive}}}})
	r.Load()
	st, _ := r.Shared().ReadStatus()
	if st.Job.State != StateInterrupted || st.Job.Steps[0].State != StepFailed || !st.Fresh(r.now()) || st.Job.FinishedAt == nil {
		t.Errorf("status = %+v", st.Job)
	}
	r.Load() // a second restart must not record it again
	if h := readFile(t, filepath.Join(dir, HistoryDir, HistoryFile)); strings.Count(h, "\n") != 1 || !strings.Contains(h, `"state":"interrupted"`) {
		t.Errorf("history = %q", h)
	}
}

func TestRequestRoundTrip(t *testing.T) {
	d := Dir(t.TempDir())
	os.MkdirAll(d.Path(SpoolDir), 0o700)
	if r, err := d.TakeRequest(); r != nil || err != nil {
		t.Fatalf("empty spool: %v %v", r, err)
	}
	in := req(SourceOnline, "1.3.0")
	if err := d.WriteRequest(in); err != nil {
		t.Fatal(err)
	}
	if err := d.WriteRequest(in); err == nil {
		t.Error("second pending request accepted")
	}
	out, err := d.TakeRequest()
	if err != nil || out.ID != in.ID || out.Version != "1.3.0" {
		t.Fatalf("took %+v, %v", out, err)
	}
	if d.PendingRequest() {
		t.Error("request not removed")
	}

	for _, bad := range []string{
		`{"id":"x","source":"online","version":"1.3.0"}`,
		`{"id":"0123456789abcdef","source":"shell","version":"1.3.0"}`,
		`{"id":"0123456789abcdef","source":"online","version":"1.3.0+$(reboot)"}`,
		`not json`,
	} {
		os.WriteFile(d.Path(RequestFile), []byte(bad), 0o600)
		if r, err := d.TakeRequest(); err == nil {
			t.Errorf("accepted %s: %+v", bad, r)
		}
		if d.PendingRequest() {
			t.Errorf("invalid request %s left behind", bad)
		}
	}
}

func TestEnvHelpers(t *testing.T) {
	env := []byte("# GATEWAY_IMAGE_TAG=old\nA=1\r\nGATEWAY_IMAGE_TAG=\"1.2.0\"\nRST_ZABBIX_UPDATE_URL=\n")
	if v := EnvValue(env, TagEnv); v != "1.2.0" {
		t.Errorf("version %q", v)
	}
	if v, ok := EnvLookup(env, release.UpdateURLEnv); !ok || v != "" {
		t.Errorf("empty value: %q %v", v, ok)
	}
	if _, ok := EnvLookup(env, "MISSING"); ok {
		t.Error("missing key found")
	}
	out := string(SetEnv(env, TagEnv, "1.3.0"))
	if !strings.Contains(out, "# GATEWAY_IMAGE_TAG=old\n") || !strings.Contains(out, "\nGATEWAY_IMAGE_TAG=1.3.0\n") || !strings.Contains(out, "A=1\r\n") {
		t.Errorf("SetEnv = %q", out)
	}
	if out := string(SetEnv([]byte("A=1"), "B", "2")); out != "A=1\nB=2\n" {
		t.Errorf("append = %q", out)
	}
	if v := ComposeDefaultTag([]byte("image: rst-ai-copilot-for-zabbix-gateway:${GATEWAY_IMAGE_TAG:-2.0.4}\n")); v != "2.0.4" {
		t.Errorf("compose default %q", v)
	}
}

func TestPruneBackups(t *testing.T) {
	r, _, dir := setup(t)
	r.KeepBackups = 2
	b := filepath.Join(dir, "backups")
	for i, n := range []string{"upgrade-a.tar.gz", "upgrade-b.tar.gz", "upgrade-c.tar.gz", "rst-backup-daily.tar.gz"} {
		p := filepath.Join(b, n)
		os.WriteFile(p, []byte("x"), 0o600)
		ts := time.Now().Add(time.Duration(i) * time.Hour)
		os.Chtimes(p, ts, ts)
	}
	r.pruneBackups()
	left, _ := os.ReadDir(b)
	var names []string
	for _, e := range left {
		names = append(names, e.Name())
	}
	if strings.Join(names, ",") != "rst-backup-daily.tar.gz,upgrade-b.tar.gz,upgrade-c.tar.gz" {
		t.Errorf("left %v", names)
	}
}

func TestDetectComposeFile(t *testing.T) {
	dir := t.TempDir()
	if got := DetectComposeFile(dir); got != DefaultComposeFile {
		t.Errorf("empty dir: %s", got)
	}
	os.WriteFile(filepath.Join(dir, SSOComposeFile), []byte("x"), 0o644)
	if got := DetectComposeFile(dir); got != SSOComposeFile {
		t.Errorf("sso only: %s", got)
	}
	os.WriteFile(filepath.Join(dir, DefaultComposeFile), []byte("x"), 0o644)
	if got := DetectComposeFile(dir); got != DefaultComposeFile {
		t.Errorf("both: %s", got)
	}
}
