// Package schemas embeds versioned artifact contracts for offline validation.
// It is infrastructure; the reusable routing package does not depend on it.
package schemas

import (
	"bytes"
	"embed"
	"fmt"
	"sync"

	"github.com/santhosh-tekuri/jsonschema/v6"
)

//go:embed v1/*.schema.json
var documents embed.FS

var cache sync.Map

type offlineLoader struct{}

func (offlineLoader) Load(url string) (any, error) {
	return nil, fmt.Errorf("external schema unavailable: %s", url)
}

// Validate checks a JSON value (numbers may be json.Number), without network or
// filesystem schema lookup. Each compiled schema is safe for concurrent reuse.
func Validate(name string, value any) error {
	if name != "config" && name != "load-plan" {
		return fmt.Errorf("unsupported embedded schema: %s", name)
	}
	compiled, ok := cache.Load(name)
	if !ok {
		data, err := documents.ReadFile("v1/" + name + ".schema.json")
		if err != nil {
			return err
		}
		doc, err := jsonschema.UnmarshalJSON(bytes.NewReader(data))
		if err != nil {
			return err
		}
		c := jsonschema.NewCompiler()
		c.UseLoader(offlineLoader{})
		url := "urn:adaptive-request-routing:schema:1:" + name
		if err := c.AddResource(url, doc); err != nil {
			return err
		}
		s, err := c.Compile(url)
		if err != nil {
			return err
		}
		compiled, _ = cache.LoadOrStore(name, s)
	}
	return compiled.(*jsonschema.Schema).Validate(value)
}
