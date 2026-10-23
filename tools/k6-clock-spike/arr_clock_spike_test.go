//go:build arrclock_spike

package main

import (
	"testing"
	"time"
)

func TestARRClockOffsetSafeMonotonicUnits(t *testing.T) {
	base := time.Now()
	if !arrHasMonotonic(base) || arrHasMonotonic(base.Round(0)) {
		t.Fatal("unexpected monotonic clock fixture")
	}
	for _, test := range []struct {
		name           string
		origin, sample time.Time
		want           int64
		bad            bool
	}{
		{"zero", base, base, 0, false},
		{"ns units", base, base.Add(125 * time.Nanosecond), 125, false},
		{"safe edge", base, base.Add(time.Duration(arrMaxSafeNS)), arrMaxSafeNS, false},
		{"unsafe edge", base, base.Add(time.Duration(arrMaxSafeNS) + 1), 0, true},
		{"backwards monotonic", base, base.Add(-1), 0, true},
		{"wall only origin", base.Round(0), base.Add(1), 0, true},
		{"wall only sample", base, base.Add(1).Round(0), 0, true},
		{"zero time", time.Time{}, base, 0, true},
	} {
		t.Run(test.name, func(t *testing.T) {
			got, err := arrOffset(test.origin, test.sample)
			if (err != nil) != test.bad || got != test.want {
				t.Fatalf("offset=%d error=%v; want=%d bad=%v", got, err, test.want, test.bad)
			}
		})
	}
}
