// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.

package release

import (
	"archive/tar"
	"bytes"
	"compress/gzip"
	"encoding/json"
	"io"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

type tarEntry struct {
	name, link string
	body       []byte
	symlink    bool
}

func writeTar(t *testing.T, file string, entries []tarEntry) {
	t.Helper()
	var buf bytes.Buffer
	tw := tar.NewWriter(&buf)
	for _, e := range entries {
		h := &tar.Header{Name: e.name, Mode: 0o644, Size: int64(len(e.body)), Typeflag: tar.TypeReg}
		if e.symlink {
			h = &tar.Header{Name: e.name, Linkname: e.link, Mode: 0o777, Typeflag: tar.TypeSymlink}
		}
		if err := tw.WriteHeader(h); err != nil {
			t.Fatal(err)
		}
		tw.Write(e.body)
	}
	tw.Close()
	if err := os.WriteFile(file, buf.Bytes(), 0o644); err != nil {
		t.Fatal(err)
	}
}

func imageConfig(arch string, diffIDs ...string) []byte {
	b, _ := json.Marshal(map[string]any{"architecture": arch, "os": "linux", "rootfs": map[string]any{"type": "layers", "diff_ids": diffIDs}})
	return b
}

// bundleImagesTar mimics `docker save gateway:1.3.0 caddy:2` from docker 25+
// (OCI blobs plus legacy symlinks; a layer shared by both images).
func bundleImagesTar(t *testing.T, file string) {
	gwCfg := imageConfig("amd64", "sha256:aa", "sha256:bb")
	cdCfg := imageConfig("amd64", "sha256:aa", "sha256:cc")
	man, _ := json.Marshal([]map[string]any{
		{"Config": "blobs/sha256/gwcfg", "RepoTags": []string{"rst-ai-copilot-for-zabbix-gateway:1.3.0"}, "Layers": []string{"blobs/sha256/aa", "legacy/bb/layer.tar"}},
		{"Config": "blobs/sha256/cdcfg", "RepoTags": []string{"caddy:2"}, "Layers": []string{"blobs/sha256/aa", "blobs/sha256/cc"}},
	})
	writeTar(t, file, []tarEntry{
		{name: "blobs/sha256/aa", body: []byte("shared layer")},
		{name: "blobs/sha256/bb", body: []byte("gateway layer")},
		{name: "blobs/sha256/cc", body: []byte("caddy layer")},
		{name: "blobs/sha256/gwcfg", body: gwCfg},
		{name: "blobs/sha256/cdcfg", body: cdCfg},
		{name: "legacy/bb/layer.tar", link: "../../blobs/sha256/bb", symlink: true},
		{name: "index.json", body: []byte(`{}`)},
		{name: "manifest.json", body: man},
	})
}

func readGzTar(t *testing.T, b []byte) map[string]string {
	t.Helper()
	zr, err := gzip.NewReader(bytes.NewReader(b))
	if err != nil {
		t.Fatal(err)
	}
	tr := tar.NewReader(zr)
	out := map[string]string{}
	for {
		h, err := tr.Next()
		if err == io.EOF {
			return out
		}
		if err != nil {
			t.Fatal(err)
		}
		if h.Typeflag != tar.TypeReg {
			t.Fatalf("%s is not a regular file", h.Name)
		}
		body, _ := io.ReadAll(tr)
		out[h.Name] = string(body)
	}
}

func TestTarballImagesAndSplit(t *testing.T) {
	dir := t.TempDir()
	src := filepath.Join(dir, "images.tar")
	bundleImagesTar(t, src)
	imgs, err := TarballImages(src)
	if err != nil {
		t.Fatal(err)
	}
	if len(imgs) != 2 || !imgs[0].HasTag("rst-ai-copilot-for-zabbix-gateway:1.3.0") || !imgs[1].HasTag("caddy:2") || imgs[0].Arch != "amd64" {
		t.Fatalf("images %+v", imgs)
	}
	if imgs[0].RootFS != RootFSDigest([]string{"sha256:aa", "sha256:bb"}) || imgs[1].RootFS != RootFSDigest([]string{"sha256:aa", "sha256:cc"}) {
		t.Fatalf("rootfs %+v", imgs)
	}
	for _, img := range imgs {
		var a, b bytes.Buffer
		if err := WriteImageTarball(src, img, &a); err != nil {
			t.Fatal(err)
		}
		if err := WriteImageTarball(src, img, &b); err != nil {
			t.Fatal(err)
		}
		if !bytes.Equal(a.Bytes(), b.Bytes()) {
			t.Error("split output is not deterministic")
		}
		out := filepath.Join(dir, img.RepoTags[0][:5]+".image.tar.gz")
		os.WriteFile(out, a.Bytes(), 0o644)
		// A single-image tarball whose identity matches the source.
		if id, err := TarballRootFS(out); err != nil || id != img.RootFS {
			t.Fatalf("split %s: %s %v", img.RepoTags[0], id, err)
		}
		got := readGzTar(t, a.Bytes())
		if len(got) != 2+len(img.Layers) {
			t.Errorf("%s entries %v", img.RepoTags[0], got)
		}
		if _, ok := got["index.json"]; ok {
			t.Error("unrelated entry copied")
		}
	}
	// The symlinked legacy layer is materialized under its manifest name.
	var gw bytes.Buffer
	WriteImageTarball(src, imgs[0], &gw)
	if got := readGzTar(t, gw.Bytes()); got["legacy/bb/layer.tar"] != "gateway layer" || got["blobs/sha256/aa"] != "shared layer" {
		t.Fatalf("gateway tarball %v", got)
	}
}

func TestTarballImagesRejectsBadInput(t *testing.T) {
	dir := t.TempDir()
	noManifest := filepath.Join(dir, "a.tar")
	writeTar(t, noManifest, []tarEntry{{name: "x", body: []byte("x")}})
	if _, err := TarballImages(noManifest); err == nil {
		t.Error("tarball without manifest.json accepted")
	}
	missingLayer := filepath.Join(dir, "b.tar")
	man, _ := json.Marshal([]map[string]any{{"Config": "cfg", "RepoTags": []string{"x:1"}, "Layers": []string{"../../etc/passwd"}}})
	writeTar(t, missingLayer, []tarEntry{{name: "cfg", body: imageConfig("amd64", "sha256:aa")}, {name: "manifest.json", body: man}})
	if _, err := TarballImages(missingLayer); err == nil || !strings.Contains(err.Error(), "unsafe") {
		t.Errorf("unsafe layer path: %v", err)
	}
}
