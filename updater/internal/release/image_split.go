// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.

package release

import (
	"archive/tar"
	"bufio"
	"compress/gzip"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path"
	"strings"
	"time"
)

// The delivery bundle carries ONE `docker save` tar holding every image of
// the release. The online layout serves each image as its own gzipped
// tarball (so an upgrade downloads only what changed); TarballImages and
// WriteImageTarball derive those from the bundle's tar.

// SavedImage is one image inside a `docker save` tarball.
type SavedImage struct {
	RepoTags []string // "name:tag" references the image loads as
	Config   string   // tar path of the image config
	Layers   []string // tar paths of the layer tarballs, in order
	OS       string   // from the config
	Arch     string   // from the config ("amd64", "arm64", ...)
	RootFS   string   // image identity (RootFSDigest of the config's diff IDs)
}

// FamiliarRef shortens a Docker Hub reference the way the docker CLI shows
// it ("docker.io/library/caddy:2" -> "caddy:2"); the containerd image store
// may write the long form into manifest.json.
func FamiliarRef(ref string) string {
	if r, ok := strings.CutPrefix(ref, "docker.io/library/"); ok && !strings.Contains(r, "/") {
		return r
	}
	if r, ok := strings.CutPrefix(ref, "docker.io/"); ok && strings.Contains(r, "/") {
		return r
	}
	return ref
}

// SplitRef splits "name:tag" (the tag follows the last ':' after the last '/').
func SplitRef(ref string) (name, tag string, ok bool) {
	i := strings.LastIndex(ref, ":")
	if i <= 0 || strings.Contains(ref[i:], "/") {
		return "", "", false
	}
	return ref[:i], ref[i+1:], ref[i+1:] != ""
}

// HasTag reports whether the image loads as ref ("name:tag").
func (s SavedImage) HasTag(ref string) bool {
	for _, t := range s.RepoTags {
		if t == ref {
			return true
		}
	}
	return false
}

// tarIndex is what one pass over a docker save tarball collects: the links
// (docker >= 25 writes legacy paths as symlinks into blobs/), the small
// regular files (configs, manifest.json) and the names of all regular files.
type tarIndex struct {
	links   map[string]string // cleaned name -> cleaned target name
	small   map[string][]byte
	regular map[string]bool
}

const (
	smallEntry = 1 << 20  // cache regular entries up to this size...
	smallTotal = 64 << 20 // ...up to this total
)

// cleanTarName normalizes an archive path; ok is false for absolute paths
// and paths with ".." elements.
func cleanTarName(name string) (string, bool) {
	if strings.HasPrefix(name, "/") || strings.Contains("/"+name+"/", "/../") {
		return "", false
	}
	n := path.Clean(strings.TrimPrefix(name, "./"))
	if n == "" || n == "." {
		return "", false
	}
	return n, true
}

func indexTarball(file string) (*tarIndex, error) {
	ix := &tarIndex{links: map[string]string{}, small: map[string][]byte{}, regular: map[string]bool{}}
	total := 0
	err := walkTar(file, func(h *tar.Header, r io.Reader) error {
		name, ok := cleanTarName(h.Name)
		if !ok {
			return nil
		}
		switch h.Typeflag {
		case tar.TypeSymlink:
			if !strings.HasPrefix(h.Linkname, "/") {
				ix.links[name] = path.Clean(path.Join(path.Dir(name), h.Linkname))
			}
		case tar.TypeLink:
			if t, ok := cleanTarName(h.Linkname); ok {
				ix.links[name] = t
			}
		case tar.TypeReg:
			ix.regular[name] = true
			if h.Size <= smallEntry && total+int(h.Size) <= smallTotal {
				b, err := io.ReadAll(io.LimitReader(r, smallEntry+1))
				if err != nil {
					return err
				}
				ix.small[name] = b
				total += len(b)
			}
		}
		return nil
	})
	return ix, err
}

// resolve follows links to the regular file holding name's content.
func (ix *tarIndex) resolve(name string) (string, error) {
	n, ok := cleanTarName(name)
	if !ok {
		return "", fmt.Errorf("unsafe path %q", name)
	}
	for range 16 {
		if ix.regular[n] {
			return n, nil
		}
		t, ok := ix.links[n]
		if !ok {
			return "", fmt.Errorf("%s: not in the tarball", name)
		}
		n = t
	}
	return "", fmt.Errorf("%s: too many links", name)
}

// TarballImages lists the images of a `docker save` tarball (optionally
// gzipped; one or more images; legacy or OCI layout, both carry manifest.json).
func TarballImages(file string) ([]SavedImage, error) {
	ix, err := indexTarball(file)
	if err != nil {
		return nil, fmt.Errorf("%s: %w", file, err)
	}
	raw, ok := ix.small["manifest.json"]
	if !ok {
		return nil, fmt.Errorf("%s: no manifest.json (not a docker save tarball)", file)
	}
	var entries []struct {
		Config   string
		RepoTags []string
		Layers   []string
	}
	if err := json.Unmarshal(raw, &entries); err != nil {
		return nil, fmt.Errorf("%s: manifest.json: %w", file, err)
	}
	if len(entries) == 0 {
		return nil, fmt.Errorf("%s: manifest.json lists no image", file)
	}
	var out []SavedImage
	for _, e := range entries {
		cfgName, err := ix.resolve(e.Config)
		if err != nil {
			return nil, fmt.Errorf("%s: config: %w", file, err)
		}
		cfgRaw, ok := ix.small[cfgName]
		if !ok {
			if err := readTarEntry(file, func(n string) bool { return n == cfgName }, func(r io.Reader) error {
				var rerr error
				cfgRaw, rerr = io.ReadAll(io.LimitReader(r, 16<<20))
				return rerr
			}); err != nil {
				return nil, fmt.Errorf("%s: image config: %w", file, err)
			}
		}
		var cfg struct {
			OS     string `json:"os"`
			Arch   string `json:"architecture"`
			RootFS struct {
				DiffIDs []string `json:"diff_ids"`
			} `json:"rootfs"`
		}
		if err := json.Unmarshal(cfgRaw, &cfg); err != nil {
			return nil, fmt.Errorf("%s: image config: %w", file, err)
		}
		if len(cfg.RootFS.DiffIDs) == 0 {
			return nil, fmt.Errorf("%s: image config has no layers", file)
		}
		img := SavedImage{OS: cfg.OS, Arch: cfg.Arch, RootFS: RootFSDigest(cfg.RootFS.DiffIDs)}
		for _, t := range e.RepoTags {
			img.RepoTags = append(img.RepoTags, FamiliarRef(t))
		}
		img.Config, _ = cleanTarName(e.Config)
		for _, l := range e.Layers {
			if _, err := ix.resolve(l); err != nil {
				return nil, fmt.Errorf("%s: layer: %w", file, err)
			}
			n, _ := cleanTarName(l)
			img.Layers = append(img.Layers, n)
		}
		out = append(out, img)
	}
	return out, nil
}

// WriteImageTarball extracts img (from TarballImages(src)) into w as a
// gzipped single-image docker save tarball: the config and layers under
// their original names (links resolved to regular files), then manifest.json.
// `docker load` accepts it with both the classic and the containerd image
// store. The output is deterministic for a given input.
func WriteImageTarball(src string, img SavedImage, w io.Writer) error {
	ix, err := indexTarball(src)
	if err != nil {
		return err
	}
	// resolved source name -> output names (deduplicated).
	want := map[string][]string{}
	outSeen := map[string]bool{}
	add := func(name string) error {
		res, err := ix.resolve(name)
		if err != nil {
			return err
		}
		out, _ := cleanTarName(name)
		if !outSeen[out] {
			outSeen[out] = true
			want[res] = append(want[res], out)
		}
		return nil
	}
	if err := add(img.Config); err != nil {
		return err
	}
	for _, l := range img.Layers {
		if err := add(l); err != nil {
			return err
		}
	}
	zw, _ := gzip.NewWriterLevel(w, gzip.BestSpeed)
	tw := tar.NewWriter(zw)
	hdr := func(name string, size int64) *tar.Header {
		return &tar.Header{Name: name, Mode: 0o644, Size: size, Typeflag: tar.TypeReg,
			ModTime: time.Unix(0, 0), Format: tar.FormatPAX}
	}
	writeFrom := func(name string, size int64, r io.Reader) error {
		if err := tw.WriteHeader(hdr(name, size)); err != nil {
			return err
		}
		_, err := io.Copy(tw, r)
		return err
	}
	err = walkTar(src, func(h *tar.Header, r io.Reader) error {
		name, ok := cleanTarName(h.Name)
		outs := want[name]
		if !ok || h.Typeflag != tar.TypeReg || len(outs) == 0 {
			return nil
		}
		delete(want, name)
		if len(outs) == 1 {
			return writeFrom(outs[0], h.Size, r)
		}
		// The same content under several names: buffer it once.
		tmp, err := os.CreateTemp("", "relsign-blob-*")
		if err != nil {
			return err
		}
		defer os.Remove(tmp.Name())
		defer tmp.Close()
		if _, err := io.Copy(tmp, r); err != nil {
			return err
		}
		for _, o := range outs {
			if _, err := tmp.Seek(0, io.SeekStart); err != nil {
				return err
			}
			if err := writeFrom(o, h.Size, tmp); err != nil {
				return err
			}
		}
		return nil
	})
	if err != nil {
		return err
	}
	if len(want) != 0 {
		return fmt.Errorf("%s: %d image files missing", src, len(want))
	}
	cfgOut, _ := cleanTarName(img.Config)
	man, err := json.Marshal([]map[string]any{{"Config": cfgOut, "RepoTags": img.RepoTags, "Layers": img.Layers}})
	if err != nil {
		return err
	}
	if err := writeFrom("manifest.json", int64(len(man)), strings.NewReader(string(man))); err != nil {
		return err
	}
	if err := tw.Close(); err != nil {
		return err
	}
	return zw.Close()
}

// walkTar calls fn for every entry of a (optionally gzipped) tarball.
func walkTar(file string, fn func(*tar.Header, io.Reader) error) error {
	f, err := os.Open(file)
	if err != nil {
		return err
	}
	defer f.Close()
	br := bufio.NewReaderSize(f, 1<<20)
	var r io.Reader = br
	if magic, _ := br.Peek(2); len(magic) == 2 && magic[0] == 0x1f && magic[1] == 0x8b {
		gz, err := gzip.NewReader(br)
		if err != nil {
			return err
		}
		defer gz.Close()
		r = gz
	}
	tr := tar.NewReader(r)
	for {
		h, err := tr.Next()
		if errors.Is(err, io.EOF) {
			return nil
		}
		if err != nil {
			return err
		}
		if err := fn(h, tr); err != nil {
			return err
		}
	}
}
