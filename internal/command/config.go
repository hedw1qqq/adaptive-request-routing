package command

import (
	"errors"
	"flag"
)

// ConfigMode distinguishes an explicitly supplied empty config from manual mode.
// No experiment parameter may override a saved config, even with an equal value.
func ConfigMode(f *flag.FlagSet, allowed, required []string) (bool, error) {
	provided := map[string]bool{}
	f.Visit(func(v *flag.Flag) { provided[v.Name] = true })
	if !provided["config"] {
		return false, nil
	}
	valid := map[string]bool{}
	for _, name := range allowed {
		valid[name] = true
	}
	for name := range provided {
		if !valid[name] {
			return true, errors.New("config mode rejects parameter overrides")
		}
	}
	for _, name := range required {
		value := f.Lookup(name)
		if !provided[name] || value == nil || value.Value.String() == "" {
			return true, errors.New("config mode requires explicit deployment identity and paths")
		}
	}
	return true, nil
}
