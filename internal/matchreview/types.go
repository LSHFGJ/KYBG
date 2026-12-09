package matchreview

import (
	"errors"
	"time"
)

// ImportSource identifies either a downloaded telemetry file or a Steam match.
type ImportSource struct {
	MatchID string
	Path    string
	Player  string
}

// Anchor pairs a selected telemetry event with a visible position in the original video.
type Anchor struct {
	EventID  string
	Position time.Duration
}

// Event is a phase or player action from the official match data.
type Event struct {
	ID        string
	Label     string
	GameTime  time.Duration
	VideoTime time.Duration
	Seekable  bool
}

// Review contains the original duration, event candidates and confirmed alignment.
type Review struct {
	MatchID   string
	Player    string
	Events    []Event
	Anchors   []Anchor
	Duration  time.Duration
	Automatic bool
	// AutomaticAvailable reports a saved recording clock that still aligns the events.
	AutomaticAvailable bool
}

// Seek targets the original recording without writing to it.
type Seek struct {
	Path     string
	Position time.Duration
}

var (
	ErrNotImported = errors.New("no match data has been imported for this recording")
	ErrSource      = errors.New("enter one local telemetry file or one Steam match ID")
	ErrTelemetry   = errors.New("the match telemetry could not be read")
	ErrMatch       = errors.New("the official match disagrees with this recording")
	ErrPlayer      = errors.New("the player name must identify one player in the match data")
	ErrMedia       = errors.New("the recording duration could not be read")
	ErrAutomatic   = errors.New("this recording has no trustworthy clock origin for automatic alignment")
	ErrAnchor      = errors.New("use two different visible events and their exact video times")
	ErrPosition    = errors.New("this event has no confirmed position in the recording")
	ErrLimit       = errors.New("there are too many events to save this review")
)
