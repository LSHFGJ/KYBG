package matchreview

import (
	"errors"
	"slices"
	"time"

	"github.com/LSHFGJ/KYBG/internal/timelinealign"
)

// Align saves two independently identified frame positions for an imported match.
func (s *Service) Align(id string, anchors [2]Anchor) (Review, error) {
	lib, err := s.open()
	if err != nil {
		return Review{}, err
	}
	defer func() { _ = lib.Close() }()
	saved, previous, err := load(lib, id)
	if err != nil {
		return Review{}, err
	}
	if _, err := saved.mapping(anchors[:]); err != nil {
		return Review{}, err
	}
	saved.Anchors = anchors[:]
	return save(lib, id, reviewChange{previous: previous, data: saved})
}

// Position resolves an aligned event against a currently owned recording.
func (s *Service) Position(id, eventID string) (Seek, error) {
	lib, err := s.open()
	if err != nil {
		return Seek{}, err
	}
	defer func() { _ = lib.Close() }()
	saved, _, err := load(lib, id)
	if err != nil {
		return Seek{}, err
	}
	pos, err := saved.position(eventID)
	if err != nil {
		return Seek{}, err
	}
	recording, err := lib.Recording(id)
	if err != nil {
		return Seek{}, err
	}
	return Seek{Path: recording.Path, Position: pos}, nil
}

func (s savedReview) view() Review {
	view := Review{MatchID: s.MatchID, Player: s.Player, Duration: s.Duration, Anchors: slices.Clone(s.Anchors)}
	mapping, err := s.mapping(s.Anchors)
	for _, event := range s.Events {
		pos, ok := mapping.Position(event.At)
		view.Events = append(view.Events, Event{
			ID: event.ID, Label: event.Label, GameTime: event.At.Sub(s.Start),
			VideoTime: pos, Seekable: err == nil && ok && pos < s.Duration,
		})
	}
	return view
}

func (s savedReview) position(id string) (time.Duration, error) {
	event, found := s.event(id)
	if !found {
		return 0, ErrPosition
	}
	mapping, err := s.mapping(s.Anchors)
	if err != nil {
		return 0, ErrPosition
	}
	pos, ok := mapping.Position(event.At)
	if !ok || pos >= s.Duration {
		return 0, ErrPosition
	}
	return pos, nil
}

func (s savedReview) mapping(anchors []Anchor) (timelinealign.Alignment, error) {
	if len(anchors) != 2 || anchors[0].EventID == anchors[1].EventID {
		return timelinealign.Alignment{}, ErrAnchor
	}
	first, err := s.timedAnchor(anchors[0])
	if err != nil {
		return timelinealign.Alignment{}, err
	}
	second, err := s.timedAnchor(anchors[1])
	if err != nil {
		return timelinealign.Alignment{}, err
	}
	if second.Event.Before(first.Event) {
		first, second = second, first
	}
	mapping, err := timelinealign.Align(first, second, s.Duration)
	if err != nil {
		return timelinealign.Alignment{}, errors.Join(ErrAnchor, err)
	}
	return mapping, nil
}

func (s savedReview) timedAnchor(anchor Anchor) (timelinealign.Anchor, error) {
	event, found := s.event(anchor.EventID)
	if !found || anchor.Position >= s.Duration {
		return timelinealign.Anchor{}, ErrAnchor
	}
	return timelinealign.Anchor{Event: event.At, Position: anchor.Position}, nil
}

func (s savedReview) event(id string) (savedEvent, bool) {
	for _, event := range s.Events {
		if event.ID == id {
			return event, true
		}
	}
	return savedEvent{}, false
}
