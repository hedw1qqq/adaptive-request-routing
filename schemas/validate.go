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
	if name != "config" && name != "load-plan" && name != "job-resolution" && name != "timeline" && name != "admin-response" && name != "producer-anchor" && name != "client-event" && name != "generator-summary" && name != "compose-execution" && name != "runtime-observation" && name != "resource-sample" && name != "batch-inputs" && name != "producer-monotonic-probe" && name != "producer-monotonic-ack" && name != "producer-monotonic-bound-anchor" && name != "producer-monotonic-binding" && name != "monotonic-generator-summary" && name != "producer-monotonic-reference" && name != "compose-monotonic-execution" && name != "batch-monotonic-execution" {
		return fmt.Errorf("unsupported embedded schema: %s", name)
	}
	compiled, ok := cache.Load(name)
	if !ok {
		c := jsonschema.NewCompiler()
		c.UseLoader(offlineLoader{})
		url := "urn:adaptive-request-routing:schema:1:" + name
		for _, resource := range []string{"config", "load-plan", "plan-registration", "job-resolution", "timeline", "admin-response", "producer-anchor", "client-event", "generator-summary", "compose-execution", "runtime-observation", "resource-sample", "batch-inputs", "producer-monotonic-probe", "producer-monotonic-ack", "producer-monotonic-bound-anchor", "producer-monotonic-binding", "monotonic-generator-summary", "producer-monotonic-reference", "compose-monotonic-execution", "batch-monotonic-execution"} {
			data, err := documents.ReadFile("v1/" + resource + ".schema.json")
			if err != nil {
				return err
			}
			doc, err := jsonschema.UnmarshalJSON(bytes.NewReader(data))
			if err != nil {
				return err
			}
			if err := c.AddResource("urn:adaptive-request-routing:schema:1:"+resource, doc); err != nil {
				return err
			}
		}
		s, err := c.Compile(url)
		if err != nil {
			return err
		}
		compiled, _ = cache.LoadOrStore(name, s)
	}
	return compiled.(*jsonschema.Schema).Validate(value)
}
