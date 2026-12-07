// Package mp4timeline reads bounded presentation timing metadata from regular local ISO-BMFF (MP4) recordings.
package mp4timeline

import (
	"encoding/binary"
	"errors"
	"fmt"
	"io"
	"math"
	"math/bits"
	"time"
)

const (
	boxHeaderSize         int64 = 8
	extendedBoxHeaderSize int64 = 16
	uuidTypeSize          int64 = 16

	mvhdFullBoxHeaderSize int64 = 4
	mvhdV0TimingSize      int64 = 16
	mvhdV1TimingSize      int64 = 28
	mvhdV0MinPayloadSize  int64 = 100
	mvhdV1MinPayloadSize  int64 = 112

	// maxWalkedBoxes bounds total box header reads so adversarial inputs cannot stall the walker.
	maxWalkedBoxes = 1 << 20
)

var (
	boxTypeMoov = [4]byte{'m', 'o', 'o', 'v'}
	boxTypeMvhd = [4]byte{'m', 'v', 'h', 'd'}
	boxTypeUUID = [4]byte{'u', 'u', 'i', 'd'}

	// ErrInvalidInput reports a nil ReaderAt or non-positive file size.
	ErrInvalidInput = errors.New("mp4timeline: invalid input")
	// ErrMalformedBox reports a truncated, out-of-bounds, or structurally invalid ISO-BMFF box.
	ErrMalformedBox = errors.New("mp4timeline: malformed ISO-BMFF box")
	// ErrMissingMoov reports that no top-level moov box was found.
	ErrMissingMoov = errors.New("mp4timeline: missing moov box")
	// ErrDuplicateMoov reports that more than one top-level moov box was found.
	ErrDuplicateMoov = errors.New("mp4timeline: duplicate moov box")
	// ErrMissingMvhd reports that no mvhd box was found inside moov.
	ErrMissingMvhd = errors.New("mp4timeline: missing mvhd box")
	// ErrDuplicateMvhd reports that more than one mvhd box was found inside moov.
	ErrDuplicateMvhd = errors.New("mp4timeline: duplicate mvhd box")
	// ErrUnsupportedMvhdVersion reports an mvhd FullBox version other than 0 or 1.
	ErrUnsupportedMvhdVersion = errors.New("mp4timeline: unsupported mvhd version")
	// ErrZeroTimescale reports an mvhd timescale of zero.
	ErrZeroTimescale = errors.New("mp4timeline: mvhd timescale is zero")
	// ErrInvalidDuration reports a zero or indeterminate (all-ones) mvhd duration.
	ErrInvalidDuration = errors.New("mp4timeline: mvhd duration is zero or unknown")
	// ErrDurationOverflow reports that the scaled duration overflows time.Duration.
	ErrDurationOverflow = errors.New("mp4timeline: mvhd duration overflows time.Duration")
)

type boxHeader struct {
	boxType      [4]byte
	payloadStart int64
	end          int64
}

type boxWalker struct {
	r       io.ReaderAt
	budget  int
	scratch [mvhdV1TimingSize]byte
}

// Duration extracts the presentation duration from a regular local MP4 recording by walking
// top-level ISO-BMFF boxes up to size and reading the single version 0 or 1 mvhd box within moov.
// It reads only box headers and the mvhd header fields, skipping media payloads without bulk allocation.
func Duration(r io.ReaderAt, size int64) (time.Duration, error) {
	if r == nil || size <= 0 {
		return 0, ErrInvalidInput
	}

	w := boxWalker{
		r:      r,
		budget: maxWalkedBoxes,
	}

	moovStart, moovEnd, err := w.findSingleBox(0, size, boxTypeMoov, ErrMissingMoov, ErrDuplicateMoov)
	if err != nil {
		return 0, err
	}

	mvhdStart, mvhdEnd, err := w.findSingleBox(moovStart, moovEnd, boxTypeMvhd, ErrMissingMvhd, ErrDuplicateMvhd)
	if err != nil {
		return 0, err
	}

	return w.parseMvhdDuration(mvhdStart, mvhdEnd)
}

func (w *boxWalker) findSingleBox(start, end int64, target [4]byte, missingErr, duplicateErr error) (int64, int64, error) {
	var found bool
	var targetStart, targetEnd int64

	for offset := start; offset < end; {
		if w.budget <= 0 {
			return 0, 0, fmt.Errorf("%w: box count limit exceeded", ErrMalformedBox)
		}
		w.budget--

		hdr, err := w.readBoxHeader(offset, end)
		if err != nil {
			return 0, 0, err
		}
		if hdr.boxType == target {
			if found {
				return 0, 0, duplicateErr
			}
			found = true
			targetStart = hdr.payloadStart
			targetEnd = hdr.end
		}
		offset = hdr.end
	}

	if !found {
		return 0, 0, missingErr
	}
	return targetStart, targetEnd, nil
}

func (w *boxWalker) readBoxHeader(offset, containerEnd int64) (boxHeader, error) {
	remaining := containerEnd - offset
	if remaining < boxHeaderSize {
		return boxHeader{}, fmt.Errorf("%w: truncated box header", ErrMalformedBox)
	}

	if err := w.readExactAt(w.scratch[:boxHeaderSize], offset); err != nil {
		return boxHeader{}, err
	}

	rawSize := binary.BigEndian.Uint32(w.scratch[0:4])
	var boxType [4]byte
	copy(boxType[:], w.scratch[4:8])

	headerSize, boxEnd, err := w.resolveBoxBounds(offset, containerEnd, remaining, rawSize)
	if err != nil {
		return boxHeader{}, err
	}

	payloadStart := offset + headerSize
	if boxType == boxTypeUUID {
		if boxEnd-payloadStart < uuidTypeSize {
			return boxHeader{}, fmt.Errorf("%w: truncated uuid box header", ErrMalformedBox)
		}
		payloadStart += uuidTypeSize
	}

	return boxHeader{
		boxType:      boxType,
		payloadStart: payloadStart,
		end:          boxEnd,
	}, nil
}

func (w *boxWalker) resolveBoxBounds(offset, containerEnd, remaining int64, rawSize uint32) (int64, int64, error) {
	switch rawSize {
	case 0:
		return boxHeaderSize, containerEnd, nil
	case 1:
		if remaining < extendedBoxHeaderSize {
			return 0, 0, fmt.Errorf("%w: truncated extended box header", ErrMalformedBox)
		}
		if err := w.readExactAt(w.scratch[:8], offset+boxHeaderSize); err != nil {
			return 0, 0, err
		}
		largeSize := binary.BigEndian.Uint64(w.scratch[:8])
		if largeSize < uint64(extendedBoxHeaderSize) || largeSize > uint64(remaining) {
			return 0, 0, fmt.Errorf("%w: extended box size out of bounds", ErrMalformedBox)
		}
		return extendedBoxHeaderSize, offset + int64(largeSize), nil
	default:
		if int64(rawSize) < boxHeaderSize || uint64(rawSize) > uint64(remaining) {
			return 0, 0, fmt.Errorf("%w: box size out of bounds", ErrMalformedBox)
		}
		return boxHeaderSize, offset + int64(rawSize), nil
	}
}

func (w *boxWalker) parseMvhdDuration(start, end int64) (time.Duration, error) {
	payloadSize := end - start
	if payloadSize < mvhdFullBoxHeaderSize {
		return 0, fmt.Errorf("%w: truncated mvhd header", ErrMalformedBox)
	}

	if err := w.readExactAt(w.scratch[:mvhdFullBoxHeaderSize], start); err != nil {
		return 0, err
	}

	version := w.scratch[0]
	timescale, rawDuration, err := w.readMvhdTiming(start+mvhdFullBoxHeaderSize, version, payloadSize)
	if err != nil {
		return 0, err
	}

	if timescale == 0 {
		return 0, ErrZeroTimescale
	}
	if rawDuration == 0 {
		return 0, ErrInvalidDuration
	}
	if (version == 0 && rawDuration == math.MaxUint32) || (version == 1 && rawDuration == math.MaxUint64) {
		return 0, ErrInvalidDuration
	}

	return scaleDuration(rawDuration, timescale)
}

func (w *boxWalker) readMvhdTiming(offset int64, version byte, payloadSize int64) (uint32, uint64, error) {
	switch version {
	case 0:
		if payloadSize < mvhdV0MinPayloadSize {
			return 0, 0, fmt.Errorf("%w: truncated mvhd v0 payload", ErrMalformedBox)
		}
		if err := w.readExactAt(w.scratch[:mvhdV0TimingSize], offset); err != nil {
			return 0, 0, err
		}
		timescale := binary.BigEndian.Uint32(w.scratch[8:12])
		rawDuration := uint64(binary.BigEndian.Uint32(w.scratch[12:16]))
		return timescale, rawDuration, nil
	case 1:
		if payloadSize < mvhdV1MinPayloadSize {
			return 0, 0, fmt.Errorf("%w: truncated mvhd v1 payload", ErrMalformedBox)
		}
		if err := w.readExactAt(w.scratch[:mvhdV1TimingSize], offset); err != nil {
			return 0, 0, err
		}
		timescale := binary.BigEndian.Uint32(w.scratch[16:20])
		rawDuration := binary.BigEndian.Uint64(w.scratch[20:28])
		return timescale, rawDuration, nil
	default:
		return 0, 0, fmt.Errorf("%w: %d", ErrUnsupportedMvhdVersion, version)
	}
}

func (w *boxWalker) readExactAt(buf []byte, offset int64) error {
	n, err := w.r.ReadAt(buf, offset)
	if n == len(buf) && (err == nil || errors.Is(err, io.EOF)) {
		return nil
	}
	if err == nil || errors.Is(err, io.EOF) {
		return fmt.Errorf("%w: %w", ErrMalformedBox, io.ErrUnexpectedEOF)
	}
	return err
}

func scaleDuration(rawDuration uint64, timescale uint32) (time.Duration, error) {
	hi, lo := bits.Mul64(rawDuration, uint64(time.Second))
	if hi >= uint64(timescale) {
		return 0, ErrDurationOverflow
	}
	ns, _ := bits.Div64(hi, lo, uint64(timescale))
	if ns > math.MaxInt64 {
		return 0, ErrDurationOverflow
	}
	return time.Duration(ns), nil
}
