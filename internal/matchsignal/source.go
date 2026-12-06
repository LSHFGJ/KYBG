package matchsignal

import (
	"errors"
	"os"
	"path/filepath"
	"time"
)

type Kind uint8

const (
	Started Kind = iota + 1
	Ended
)

type Event struct {
	Kind Kind
	Key  string
	Mode string
	Map  string
}

type Source struct {
	root        string
	initialized bool
	seenRoot    bool
	entries     map[string]*entry
}

type entry struct {
	baseline bool
	started  bool
	ended    bool
	valid    bool
	size     int64
	modified time.Time
}

func New(root string) *Source {
	return &Source{root: root, entries: make(map[string]*entry)}
}

// Poll observes replay metadata. Callers should treat errors as optional-signal failures.
func (s *Source) Poll() ([]Event, error) {
	if !filepath.IsAbs(s.root) {
		return nil, errors.New("replay root must be absolute")
	}
	dirs, err := os.ReadDir(s.root)
	if errors.Is(err, os.ErrNotExist) {
		s.initialized = !s.seenRoot
		clear(s.entries)
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	s.seenRoot = true
	var events []Event
	current := make(map[string]*entry)
	for _, dir := range dirs {
		if !dir.IsDir() {
			continue
		}
		key := dir.Name()
		state := s.entries[key]
		if state == nil {
			state = &entry{baseline: !s.initialized}
			current[key] = state
			if s.initialized {
				state.started = true
				events = append(events, Event{Kind: Started, Key: key})
				continue
			}
		}
		current[key] = state
		if event := s.observe(key, state); event != nil {
			events = append(events, *event)
		}
	}
	s.entries = current
	s.initialized = true
	return events, nil
}

func (s *Source) observe(key string, state *entry) *Event {
	if state.ended {
		return nil
	}
	path := filepath.Join(s.root, key, "PUBG.replayinfo")
	info, err := os.Stat(path)
	if err != nil || !info.Mode().IsRegular() || info.Size() > maxMetadataSize {
		return nil
	}
	if state.valid && state.size == info.Size() && state.modified.Equal(info.ModTime()) {
		return nil
	}
	meta, ok := readMetadata(path, info)
	if !ok {
		state.valid = false
		return nil
	}
	state.valid, state.size, state.modified = true, info.Size(), info.ModTime()
	return state.event(key, meta)
}

func (state *entry) event(key string, meta metadata) *Event {
	if *meta.live && !state.started {
		state.started = true
		return &Event{Kind: Started, Key: key, Mode: meta.mode, Map: meta.mapName}
	}
	if state.canEnd(meta) {
		state.ended = true
		return &Event{Kind: Ended, Key: key, Mode: meta.mode, Map: meta.mapName}
	}
	return nil
}

func (state *entry) canEnd(meta metadata) bool {
	return !*meta.live && meta.length > 0 &&
		(meta.incomplete == nil || !*meta.incomplete) && (state.started || !state.baseline)
}
