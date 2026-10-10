package experiment

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"math"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"unicode/utf8"

	"github.com/hedw1qqq/adaptive-request-routing/schemas"
	"gopkg.in/yaml.v3"
)

const MaxConfigBytes = 1 << 20

func LoadConfig(path string) (Config, error) {
	f, err := os.Open(path)
	if err != nil {
		return Config{}, err
	}
	defer f.Close()
	s, err := f.Stat()
	if err != nil {
		return Config{}, err
	}
	if !s.Mode().IsRegular() || s.Size() > MaxConfigBytes {
		return Config{}, errors.New("config must be a regular file <=1 MiB")
	}
	b, err := io.ReadAll(io.LimitReader(f, MaxConfigBytes+1))
	if err != nil {
		return Config{}, err
	}
	return DecodeConfig(b, filepath.Ext(path))
}

// DecodeConfig accepts one explicit JSON/YAML document. Validation happens
// before typed decoding, so absent and null fields cannot become silent zeros.
func DecodeConfig(b []byte, suffix string) (Config, error) {
	if len(b) == 0 || len(b) > MaxConfigBytes {
		return Config{}, errors.New("empty or oversized config")
	}
	if !utf8.Valid(b) {
		return Config{}, errors.New("config must be valid UTF-8")
	}
	var value any
	var err error
	switch strings.ToLower(suffix) {
	case ".json":
		value, err = strictJSON(b)
	case ".yaml", ".yml":
		value, err = strictYAML(b)
	default:
		return Config{}, errors.New("config extension must be .json, .yaml or .yml")
	}
	if err != nil {
		return Config{}, fmt.Errorf("config syntax: %w", err)
	}
	if err := schemas.Validate("config", value); err != nil {
		return Config{}, fmt.Errorf("config schema: %w", err)
	}
	canonical, err := json.Marshal(value)
	if err != nil {
		return Config{}, err
	}
	var c Config
	if err := json.Unmarshal(canonical, &c); err != nil {
		return Config{}, err
	}
	if c.InitialStates == nil {
		c.InitialStates = make([]InitialState, len(c.Replicas.Endpoints))
		for i, e := range c.Replicas.Endpoints {
			c.InitialStates[i] = InitialState{ReplicaID: e.ID, State: FaultState{ServiceMultiplier: 1, Available: true}}
		}
	}
	if c.Arrivals.StartRateRPS == nil {
		rate := c.Arrivals.Stages[0].RateRPS
		c.Arrivals.StartRateRPS = &rate
	}
	for i := range c.Arrivals.Stages {
		if c.Arrivals.Stages[i].Transition == "" {
			c.Arrivals.Stages[i].Transition = "hold"
		}
	}
	return c, c.Validate()
}

func strictJSON(b []byte) (any, error) {
	d := json.NewDecoder(bytes.NewReader(b))
	d.UseNumber()
	v, err := jsonValue(d, 0)
	if err != nil {
		return nil, err
	}
	if _, err := d.Token(); err != io.EOF {
		return nil, errors.New("trailing JSON data")
	}
	return v, nil
}
func jsonValue(d *json.Decoder, depth int) (any, error) {
	if depth > 64 {
		return nil, errors.New("config nesting exceeds64")
	}
	t, err := d.Token()
	if err != nil {
		return nil, err
	}
	delim, ok := t.(json.Delim)
	if !ok {
		return t, nil
	}
	switch delim {
	case '{':
		m := map[string]any{}
		for d.More() {
			t, err := d.Token()
			if err != nil {
				return nil, err
			}
			k, ok := t.(string)
			if !ok {
				return nil, errors.New("nonstring key")
			}
			if _, ok := m[k]; ok {
				return nil, fmt.Errorf("duplicate key %q", k)
			}
			v, err := jsonValue(d, depth+1)
			if err != nil {
				return nil, err
			}
			m[k] = v
		}
		_, err = d.Token()
		return m, err
	case '[':
		a := []any{}
		for d.More() {
			v, err := jsonValue(d, depth+1)
			if err != nil {
				return nil, err
			}
			a = append(a, v)
		}
		_, err = d.Token()
		return a, err
	default:
		return nil, errors.New("unexpected JSON delimiter")
	}
}

func strictYAML(b []byte) (any, error) {
	d := yaml.NewDecoder(bytes.NewReader(b))
	var doc yaml.Node
	if err := d.Decode(&doc); err != nil {
		return nil, err
	}
	var extra yaml.Node
	if err := d.Decode(&extra); err != io.EOF {
		return nil, errors.New("YAML must contain one document")
	}
	return yamlValue(&doc, 0)
}
func yamlValue(n *yaml.Node, depth int) (any, error) {
	if depth > 64 {
		return nil, errors.New("config nesting exceeds64")
	}
	if n.Anchor != "" || n.Kind == yaml.AliasNode || n.Tag == "!!merge" {
		return nil, errors.New("YAML anchors/aliases/merges forbidden")
	}
	switch n.Kind {
	case yaml.DocumentNode:
		if len(n.Content) != 1 {
			return nil, errors.New("empty YAML")
		}
		return yamlValue(n.Content[0], depth)
	case yaml.MappingNode:
		m := map[string]any{}
		for i := 0; i < len(n.Content); i += 2 {
			k := n.Content[i]
			if k.Kind != yaml.ScalarNode || k.Tag != "!!str" || k.Anchor != "" {
				return nil, errors.New("YAML requires string keys without anchors")
			}
			if _, ok := m[k.Value]; ok {
				return nil, fmt.Errorf("duplicate key %q", k.Value)
			}
			v, err := yamlValue(n.Content[i+1], depth+1)
			if err != nil {
				return nil, err
			}
			m[k.Value] = v
		}
		return m, nil
	case yaml.SequenceNode:
		a := []any{}
		for _, node := range n.Content {
			v, err := yamlValue(node, depth+1)
			if err != nil {
				return nil, err
			}
			a = append(a, v)
		}
		return a, nil
	case yaml.ScalarNode:
		if n.Tag != "!!str" && n.Tag != "!!bool" && n.Tag != "!!null" && n.Tag != "!!int" && n.Tag != "!!float" {
			return nil, fmt.Errorf("unsupported YAML tag %s", n.Tag)
		}
		var v any
		if err := n.Decode(&v); err != nil {
			return nil, err
		}
		switch x := v.(type) {
		case nil, bool, string:
			return x, nil
		case int:
			return json.Number(strconv.Itoa(x)), nil
		case int64:
			return json.Number(strconv.FormatInt(x, 10)), nil
		case uint64:
			return json.Number(strconv.FormatUint(x, 10)), nil
		case float64:
			if math.IsNaN(x) || math.IsInf(x, 0) {
				return nil, errors.New("nonfinite YAML number")
			}
			return json.Number(strconv.FormatFloat(x, 'g', -1, 64)), nil
		}
	}
	return nil, errors.New("unsupported YAML value")
}
