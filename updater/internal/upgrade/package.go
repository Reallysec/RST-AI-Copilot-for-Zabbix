// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.

package upgrade

import (
	"archive/tar"
	"bufio"
	"bytes"
	"compress/gzip"
	"crypto/sha256"
	"errors"
	"fmt"
	"io"
	"os"
	"regexp"
	"strings"

	"rstzabbix/updater/internal/release"
)

// Offline delivery bundle layout (scripts/build-release.sh):
//
//	RST-AI-Copilot-for-Zabbix-<v>.tar.gz
//	  RST-AI-Copilot-for-Zabbix-<v>/
//	    RST-AI-Copilot-for-Zabbix-images-<v>.tar   `docker save` of every image (gateway + caddy)
//	    docker-compose.prod.yml                    image: ...:${GATEWAY_IMAGE_TAG:-<v>}
//	    ... (other compose files, Caddyfiles, deploy.sh, docs)
const BundlePrefix = "RST-AI-Copilot-for-Zabbix"

// BundleName is the delivery bundle's file name for version v.
func BundleName(v string) string { return BundlePrefix + "-" + v + ".tar.gz" }

// BundleImagesName is the image tar's name inside the bundle directory.
func BundleImagesName(v string) string { return BundlePrefix + "-images-" + v + ".tar" }

// PackageInfo describes an offline delivery bundle. The architecture is not
// part of the bundle's name; it is read from the gateway image's config.
type PackageInfo struct {
	Version string `json:"version"`
}

var (
	bundleDirRE   = regexp.MustCompile(`^` + regexp.QuoteMeta(BundlePrefix) + `-(.+)$`)
	composeTagRE  = regexp.MustCompile(`GATEWAY_IMAGE_TAG:-([0-9][^}\s]*)\}`)
	maxComposeLen = int64(256 << 10)
)

// ErrNotPackage means the file is not an offline delivery bundle.
var ErrNotPackage = errors.New("not an RST AI Copilot for Zabbix delivery bundle")

// ComposeDefaultTag returns the gateway image tag a compose file starts when
// .env sets no GATEWAY_IMAGE_TAG (the ${GATEWAY_IMAGE_TAG:-X} default).
func ComposeDefaultTag(compose []byte) string {
	if m := composeTagRE.FindSubmatch(compose); m != nil {
		return string(m[1])
	}
	return ""
}

// CopyVerified copies src to dst (created 0600, replaced if present) while
// hashing it, then checks the detached release signature in sig over what
// was written. The copy is what the caller must use afterwards: src may be
// in a directory a less privileged process can change.
func CopyVerified(v *release.Verifier, src, dst string, sig []byte, limit int64) (int64, error) {
	in, err := os.Open(src)
	if err != nil {
		return 0, err
	}
	defer in.Close()
	fi, err := in.Stat()
	if err != nil {
		return 0, err
	}
	if !fi.Mode().IsRegular() {
		return 0, fmt.Errorf("%s is not a regular file", src)
	}
	os.Remove(dst)
	out, err := os.OpenFile(dst, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0o600)
	if err != nil {
		return 0, err
	}
	h := sha256.New()
	n, err := io.Copy(io.MultiWriter(out, h), io.LimitReader(in, limit+1))
	if cerr := out.Close(); err == nil {
		err = cerr
	}
	if err == nil && n > limit {
		err = fmt.Errorf("package larger than %d bytes", limit)
	}
	if err == nil {
		err = v.VerifyDigest(release.PurposeFile, h.Sum(nil), sig)
	}
	if err != nil {
		os.Remove(dst)
		return 0, err
	}
	return n, nil
}

// ScanPackage reads an offline delivery bundle: its version (from the top
// directory name, cross-checked with the docker-compose.prod.yml default
// tag and the image tar's name) and, when images is not nil, hands it the
// bundled image tar (its size first, so the caller can check disk space).
// Call it only on a signature-verified file.
func ScanPackage(path string, images func(size int64, r io.Reader) error) (PackageInfo, error) {
	var info PackageInfo
	f, err := os.Open(path)
	if err != nil {
		return info, err
	}
	defer f.Close()
	gz, err := gzip.NewReader(bufio.NewReaderSize(f, 1<<20))
	if err != nil {
		return info, fmt.Errorf("%w: %v", ErrNotPackage, err)
	}
	defer gz.Close()
	tr := tar.NewReader(gz)
	var top, version, composeTag string
	haveImages, haveCompose := false, false
	for {
		h, err := tr.Next()
		if errors.Is(err, io.EOF) {
			break
		}
		if err != nil {
			return info, fmt.Errorf("%w: %v", ErrNotPackage, err)
		}
		name := strings.TrimPrefix(h.Name, "./")
		dir, rest, _ := strings.Cut(name, "/")
		if top == "" {
			top = dir
			m := bundleDirRE.FindStringSubmatch(top)
			if m == nil || !ValidVersion(m[1]) {
				return info, fmt.Errorf("%w: unexpected top directory %q", ErrNotPackage, top)
			}
			version = m[1]
		} else if dir != top {
			return info, fmt.Errorf("%w: more than one top directory", ErrNotPackage)
		}
		if h.Typeflag != tar.TypeReg {
			continue
		}
		switch rest {
		case "docker-compose.prod.yml":
			b, err := io.ReadAll(io.LimitReader(tr, maxComposeLen))
			if err != nil {
				return info, err
			}
			haveCompose, composeTag = true, ComposeDefaultTag(b)
		case BundleImagesName(version):
			haveImages = true
			if images != nil {
				if err := images(h.Size, tr); err != nil {
					return info, err
				}
			}
		}
	}
	if top == "" {
		return info, fmt.Errorf("%w: empty archive", ErrNotPackage)
	}
	info.Version = version
	if !haveCompose {
		return info, fmt.Errorf("%w: docker-compose.prod.yml missing", ErrNotPackage)
	}
	if composeTag != version {
		return info, fmt.Errorf("%w: docker-compose.prod.yml starts version %q, not %q", ErrNotPackage, composeTag, version)
	}
	if !haveImages {
		return info, fmt.Errorf("%w: %s missing", ErrNotPackage, BundleImagesName(version))
	}
	return info, nil
}

// EnvValue returns KEY's value from a .env file (last assignment wins;
// surrounding quotes are removed). Missing keys return "".
func EnvValue(env []byte, key string) string {
	v, _ := EnvLookup(env, key)
	return v
}

// EnvLookup is EnvValue that also reports whether KEY is assigned at all.
func EnvLookup(env []byte, key string) (string, bool) {
	var val string
	found := false
	for _, line := range bytes.Split(env, []byte("\n")) {
		s := strings.TrimSpace(strings.TrimSuffix(string(line), "\r"))
		if s == "" || s[0] == '#' {
			continue
		}
		s = strings.TrimPrefix(s, "export ")
		k, v, ok := strings.Cut(s, "=")
		if !ok || strings.TrimSpace(k) != key {
			continue
		}
		v = strings.TrimSpace(v)
		if len(v) >= 2 && (v[0] == '"' && v[len(v)-1] == '"' || v[0] == '\'' && v[len(v)-1] == '\'') {
			v = v[1 : len(v)-1]
		}
		val, found = v, true
	}
	return val, found
}

// SetEnv returns env with KEY set to value: every existing assignment is
// rewritten in place, or a line is appended. Other lines are kept verbatim.
func SetEnv(env []byte, key, value string) []byte {
	lines := strings.Split(string(env), "\n")
	done := false
	for i, line := range lines {
		s := strings.TrimSpace(strings.TrimSuffix(line, "\r"))
		s = strings.TrimPrefix(s, "export ")
		if k, _, ok := strings.Cut(s, "="); ok && strings.TrimSpace(k) == key && !strings.HasPrefix(s, "#") {
			cr := ""
			if strings.HasSuffix(line, "\r") {
				cr = "\r"
			}
			lines[i] = key + "=" + value + cr
			done = true
		}
	}
	out := strings.Join(lines, "\n")
	if !done {
		if out != "" && !strings.HasSuffix(out, "\n") {
			out += "\n"
		}
		out += key + "=" + value + "\n"
	}
	return []byte(out)
}
