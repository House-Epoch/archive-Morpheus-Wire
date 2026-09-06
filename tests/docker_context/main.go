// Test-only context packaging with Docker's own ignore parser and matcher.
package main

import (
	"fmt"
	"os"
	"path/filepath"

	"github.com/moby/patternmatcher"
	"github.com/moby/patternmatcher/ignorefile"
)

func main() {
	if len(os.Args) != 3 {
		panic("repository and disposable destination required")
	}
	root, destination := os.Args[1], os.Args[2]
	file, err := os.Open(filepath.Join(root, ".dockerignore"))
	if err != nil {
		panic(err)
	}
	patterns, readErr := ignorefile.ReadAll(file)
	closeErr := file.Close()
	if readErr != nil {
		panic(readErr)
	}
	if closeErr != nil {
		panic(closeErr)
	}
	matcher, err := patternmatcher.New(patterns)
	if err != nil {
		panic(err)
	}
	for _, name := range []string{"pipeline/directing/av_profiles.py",
		"docs/01-architecture/ms-full-av-primary-evidence.json",
		"docs/01-architecture/Media Layer.md", ".env.operator-test"} {
		excluded, err := matcher.MatchesOrParentMatches(name)
		if err != nil {
			panic(err)
		}
		if excluded {
			continue
		}
		data, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(name)))
		if err != nil {
			panic(err)
		}
		path := filepath.Join(destination, filepath.FromSlash(name))
		if err := os.MkdirAll(filepath.Dir(path), 0700); err != nil {
			panic(err)
		}
		if err := os.WriteFile(path, data, 0600); err != nil {
			panic(err)
		}
		fmt.Println(name)
	}
}
