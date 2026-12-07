package mp4timeline

import (
	"bytes"
	"encoding/binary"
	"errors"
	"io"
	"math"
	"os"
	"path/filepath"
	"testing"
	"time"
)

type boxSpec struct {
	boxType  [4]byte
	payload  []byte
	sizeZero bool
	extended bool
	uuidType [16]byte
}

func makeBox(spec boxSpec) []byte {
	body := spec.payload
	if spec.boxType == boxTypeUUID {
		body = append(append([]byte(nil), spec.uuidType[:]...), spec.payload...)
	}

	var out []byte
	switch {
	case spec.sizeZero:
		var hdr [8]byte
		copy(hdr[4:8], spec.boxType[:])
		out = append(out, hdr[:]...)
	case spec.extended:
		var hdr [16]byte
		binary.BigEndian.PutUint32(hdr[0:4], 1)
		copy(hdr[4:8], spec.boxType[:])
		binary.BigEndian.PutUint64(hdr[8:16], uint64(16+len(body)))
		out = append(out, hdr[:]...)
	default:
		var hdr [8]byte
		binary.BigEndian.PutUint32(hdr[0:4], uint32(8+len(body)))
		copy(hdr[4:8], spec.boxType[:])
		out = append(out, hdr[:]...)
	}
	return append(out, body...)
}

func makeMvhdPayloadV0(timescale, duration uint32) []byte {
	payload := make([]byte, mvhdV0MinPayloadSize)
	payload[0] = 0
	binary.BigEndian.PutUint32(payload[12:16], timescale)
	binary.BigEndian.PutUint32(payload[16:20], duration)
	return payload
}

func makeMvhdPayloadV1(timescale uint32, duration uint64) []byte {
	payload := make([]byte, mvhdV1MinPayloadSize)
	payload[0] = 1
	binary.BigEndian.PutUint32(payload[20:24], timescale)
	binary.BigEndian.PutUint64(payload[24:32], duration)
	return payload
}

func concatBoxes(boxes ...[]byte) []byte {
	var out []byte
	for _, b := range boxes {
		out = append(out, b...)
	}
	return out
}

type region struct {
	offset int64
	data   []byte
}

type sparseReaderAt struct {
	t           *testing.T
	size        int64
	regions     []region
	forbidStart int64
	forbidEnd   int64
	maxReadLen  int
}

func (s *sparseReaderAt) assertAllowedRead(readLen int, off int64) {
	if s.maxReadLen > 0 && readLen > s.maxReadLen {
		s.t.Fatalf("unexpected bulk read of %d bytes at offset %d", readLen, off)
	}
	readEnd := off + int64(readLen)
	if s.forbidEnd > s.forbidStart && off < s.forbidEnd && readEnd > s.forbidStart {
		s.t.Fatalf("unexpected media read [%d, %d) overlapping [%d, %d)", off, readEnd, s.forbidStart, s.forbidEnd)
	}
}

func copyRegion(p []byte, off int64, r region) {
	readEnd := off + int64(len(p))
	rEnd := r.offset + int64(len(r.data))
	if off >= rEnd || readEnd <= r.offset {
		return
	}
	start := max(off, r.offset)
	end := min(readEnd, rEnd)
	copy(p[start-off:end-off], r.data[start-r.offset:end-r.offset])
}

func (s *sparseReaderAt) ReadAt(p []byte, off int64) (int, error) {
	s.assertAllowedRead(len(p), off)
	if off < 0 || off >= s.size {
		return 0, io.EOF
	}
	clear(p)
	for _, r := range s.regions {
		copyRegion(p, off, r)
	}
	avail := int(min(int64(len(p)), s.size-off))
	if off+int64(avail) == s.size {
		return avail, io.EOF
	}
	return avail, nil
}

type eofAtEndReaderAt struct {
	data []byte
}

func (e eofAtEndReaderAt) ReadAt(p []byte, off int64) (int, error) {
	if off < 0 || off >= int64(len(e.data)) {
		return 0, io.EOF
	}
	n := copy(p, e.data[off:])
	if off+int64(n) == int64(len(e.data)) {
		return n, io.EOF
	}
	return n, nil
}

type failingReaderAt struct {
	err error
}

func (f failingReaderAt) ReadAt(_ []byte, _ int64) (int, error) {
	return 0, f.err
}

type validLayoutCase struct {
	name string
	data []byte
	want time.Duration
}

func validStandardLayoutCases(ftyp, mdat, trak []byte) []validLayoutCase {
	uuidBox := makeBox(boxSpec{boxType: boxTypeUUID, payload: []byte("meta")})
	return []validLayoutCase{
		{
			name: "v0_moov_before_mdat",
			data: concatBoxes(ftyp, makeBox(boxSpec{boxType: boxTypeMoov, payload: concatBoxes(
				makeBox(boxSpec{boxType: boxTypeMvhd, payload: makeMvhdPayloadV0(1000, 12345)}), trak,
			)}), mdat),
			want: 12345 * time.Millisecond,
		},
		{
			name: "v0_moov_after_mdat",
			data: concatBoxes(ftyp, mdat, makeBox(boxSpec{boxType: boxTypeMoov, payload: concatBoxes(
				trak, makeBox(boxSpec{boxType: boxTypeMvhd, payload: makeMvhdPayloadV0(90000, 900000)}),
			)})),
			want: 10 * time.Second,
		},
		{
			name: "v1_extended_boxes_and_uuid",
			data: concatBoxes(
				ftyp, uuidBox,
				makeBox(boxSpec{boxType: [4]byte{'m', 'd', 'a', 't'}, payload: make([]byte, 32), extended: true}),
				makeBox(boxSpec{boxType: boxTypeMoov, extended: true, payload: concatBoxes(
					uuidBox,
					makeBox(boxSpec{boxType: boxTypeMvhd, extended: true, payload: makeMvhdPayloadV1(10_000_000, 10_000_000_000)}),
				)}),
			),
			want: 1000 * time.Second,
		},
	}
}

func validEdgeLayoutCases(ftyp, mdat []byte) []validLayoutCase {
	return []validLayoutCase{
		{
			name: "v1_uint32_max_is_valid_duration",
			data: makeBox(boxSpec{boxType: boxTypeMoov, payload: makeBox(boxSpec{
				boxType: boxTypeMvhd, payload: makeMvhdPayloadV1(1000, math.MaxUint32),
			})}),
			want: time.Duration(math.MaxUint32) * time.Millisecond,
		},
		{
			name: "size_zero_mdat_at_eof",
			data: concatBoxes(
				ftyp,
				makeBox(boxSpec{boxType: boxTypeMoov, payload: makeBox(boxSpec{
					boxType: boxTypeMvhd, payload: makeMvhdPayloadV0(1000, 5000),
				})}),
				makeBox(boxSpec{boxType: [4]byte{'m', 'd', 'a', 't'}, payload: make([]byte, 128), sizeZero: true}),
			),
			want: 5 * time.Second,
		},
		{
			name: "size_zero_moov_and_mvhd_at_eof",
			data: concatBoxes(ftyp, mdat, makeBox(boxSpec{
				boxType: boxTypeMoov, sizeZero: true,
				payload: makeBox(boxSpec{boxType: boxTypeMvhd, sizeZero: true, payload: makeMvhdPayloadV0(600, 1800)}),
			})),
			want: 3 * time.Second,
		},
	}
}

func validLayoutCases() []validLayoutCase {
	ftyp := makeBox(boxSpec{boxType: [4]byte{'f', 't', 'y', 'p'}, payload: []byte("isom\x00\x00\x02\x00isom")})
	mdat := makeBox(boxSpec{boxType: [4]byte{'m', 'd', 'a', 't'}, payload: make([]byte, 256)})
	trak := makeBox(boxSpec{boxType: [4]byte{'t', 'r', 'a', 'k'}, payload: make([]byte, 64)})
	return append(validStandardLayoutCases(ftyp, mdat, trak), validEdgeLayoutCases(ftyp, mdat)...)
}

func TestDurationValidLayouts(t *testing.T) {
	for _, tc := range validLayoutCases() {
		t.Run(tc.name, func(t *testing.T) {
			got, err := Duration(bytes.NewReader(tc.data), int64(len(tc.data)))
			if err != nil {
				t.Fatalf("Duration() unexpected error: %v", err)
			}
			if got != tc.want {
				t.Fatalf("Duration() = %v, want %v", got, tc.want)
			}
		})
	}
}

func TestDurationHugeMdatAfterNoMediaRead(t *testing.T) {
	const mdatSize int64 = 16 << 30 // 16 GiB

	ftyp := makeBox(boxSpec{boxType: [4]byte{'f', 't', 'y', 'p'}, payload: []byte("isom\x00\x00\x02\x00isom")})
	moov := makeBox(boxSpec{
		boxType: boxTypeMoov,
		payload: makeBox(boxSpec{boxType: boxTypeMvhd, payload: makeMvhdPayloadV1(10_000_000, 36_000_000_000)}),
	})

	mdatOffset := int64(len(ftyp))
	var mdatHdr [16]byte
	binary.BigEndian.PutUint32(mdatHdr[0:4], 1)
	copy(mdatHdr[4:8], "mdat")
	binary.BigEndian.PutUint64(mdatHdr[8:16], uint64(mdatSize))

	moovOffset := mdatOffset + mdatSize
	totalSize := moovOffset + int64(len(moov))

	r := &sparseReaderAt{
		t: t, size: totalSize, forbidStart: mdatOffset + 16, forbidEnd: moovOffset, maxReadLen: 64,
		regions: []region{
			{offset: 0, data: ftyp},
			{offset: mdatOffset, data: mdatHdr[:]},
			{offset: moovOffset, data: moov},
		},
	}

	got, err := Duration(r, totalSize)
	if err != nil {
		t.Fatalf("Duration() unexpected error: %v", err)
	}
	if want := 3600 * time.Second; got != want {
		t.Fatalf("Duration() = %v, want %v", got, want)
	}
}

func TestDurationConstantAllocsAcrossManyBoxes(t *testing.T) {
	var boxes [][]byte
	for range 500 {
		boxes = append(boxes, makeBox(boxSpec{boxType: [4]byte{'f', 'r', 'e', 'e'}, payload: make([]byte, 16)}))
	}
	boxes = append(boxes, makeBox(boxSpec{
		boxType: boxTypeMoov,
		payload: concatBoxes(
			makeBox(boxSpec{boxType: [4]byte{'t', 'r', 'a', 'k'}, payload: make([]byte, 128)}),
			makeBox(boxSpec{boxType: boxTypeMvhd, payload: makeMvhdPayloadV1(10_000_000, 50_000_000)}),
		),
	}))
	data := concatBoxes(boxes...)
	r := bytes.NewReader(data)
	size := int64(len(data))

	allocs := testing.AllocsPerRun(50, func() {
		d, err := Duration(r, size)
		if err != nil || d != 5*time.Second {
			t.Fatalf("Duration() = (%v, %v), want (5s, nil)", d, err)
		}
	})
	if allocs > 1 {
		t.Fatalf("AllocsPerRun = %v, want <= 1", allocs)
	}
}

type errorCase struct {
	name    string
	r       io.ReaderAt
	size    int64
	data    []byte
	wantErr error
}

func mvhdErrorCase(name string, payload []byte, wantErr error) errorCase {
	return errorCase{
		name:    name,
		data:    makeBox(boxSpec{boxType: boxTypeMoov, payload: makeBox(boxSpec{boxType: boxTypeMvhd, payload: payload})}),
		wantErr: wantErr,
	}
}

func semanticErrorCases() []errorCase {
	badVersion := makeMvhdPayloadV1(1000, 5000)
	badVersion[0] = 2

	return []errorCase{
		{name: "nil_reader", r: nil, size: 100, wantErr: ErrInvalidInput},
		{name: "zero_size", r: bytes.NewReader(nil), size: 0, wantErr: ErrInvalidInput},
		{name: "negative_size", r: bytes.NewReader(nil), size: -5, wantErr: ErrInvalidInput},
		{name: "missing_moov", data: makeBox(boxSpec{boxType: [4]byte{'f', 't', 'y', 'p'}, payload: []byte("isom")}), wantErr: ErrMissingMoov},
		{name: "top_level_mvhd_without_moov", data: makeBox(boxSpec{boxType: boxTypeMvhd, payload: makeMvhdPayloadV0(1000, 5000)}), wantErr: ErrMissingMoov},
		{
			name: "duplicate_moov",
			data: concatBoxes(
				makeBox(boxSpec{boxType: boxTypeMoov, payload: makeBox(boxSpec{boxType: boxTypeMvhd, payload: makeMvhdPayloadV0(1000, 1000)})}),
				makeBox(boxSpec{boxType: boxTypeMoov, payload: makeBox(boxSpec{boxType: boxTypeMvhd, payload: makeMvhdPayloadV0(1000, 2000)})}),
			),
			wantErr: ErrDuplicateMoov,
		},
		{name: "empty_moov_missing_mvhd", data: makeBox(boxSpec{boxType: boxTypeMoov}), wantErr: ErrMissingMvhd},
		{
			name: "duplicate_mvhd",
			data: makeBox(boxSpec{boxType: boxTypeMoov, payload: concatBoxes(
				makeBox(boxSpec{boxType: boxTypeMvhd, payload: makeMvhdPayloadV0(1000, 1000)}),
				makeBox(boxSpec{boxType: boxTypeMvhd, payload: makeMvhdPayloadV0(1000, 2000)}),
			)}),
			wantErr: ErrDuplicateMvhd,
		},
		mvhdErrorCase("unsupported_mvhd_version", badVersion, ErrUnsupportedMvhdVersion),
		mvhdErrorCase("zero_timescale_v0", makeMvhdPayloadV0(0, 1000), ErrZeroTimescale),
		mvhdErrorCase("zero_timescale_v1", makeMvhdPayloadV1(0, 1000), ErrZeroTimescale),
		mvhdErrorCase("zero_duration_v0", makeMvhdPayloadV0(1000, 0), ErrInvalidDuration),
		mvhdErrorCase("zero_duration_v1", makeMvhdPayloadV1(1000, 0), ErrInvalidDuration),
		mvhdErrorCase("unknown_duration_v0", makeMvhdPayloadV0(1000, math.MaxUint32), ErrInvalidDuration),
		mvhdErrorCase("unknown_duration_v1", makeMvhdPayloadV1(1000, math.MaxUint64), ErrInvalidDuration),
		mvhdErrorCase("overflow_hi_ge_timescale", makeMvhdPayloadV1(1, math.MaxInt64), ErrDurationOverflow),
		mvhdErrorCase("overflow_ns_gt_max_int64", makeMvhdPayloadV1(1_000_000_000, uint64(math.MaxInt64)+1), ErrDurationOverflow),
	}
}

func TestDurationSemanticErrors(t *testing.T) {
	for _, tc := range semanticErrorCases() {
		t.Run(tc.name, func(t *testing.T) {
			r, sz := tc.r, tc.size
			if tc.data != nil {
				r = bytes.NewReader(tc.data)
				sz = int64(len(tc.data))
			}
			if _, err := Duration(r, sz); !errors.Is(err, tc.wantErr) {
				t.Fatalf("Duration() error = %v, want %v", err, tc.wantErr)
			}
		})
	}
}

func boundaryErrorCases() []errorCase {
	validMoov := makeBox(boxSpec{
		boxType: boxTypeMoov,
		payload: makeBox(boxSpec{boxType: boxTypeMvhd, payload: makeMvhdPayloadV0(1000, 1000)}),
	})

	extTooSmall := make([]byte, 16)
	binary.BigEndian.PutUint32(extTooSmall[0:4], 1)
	copy(extTooSmall[4:8], "free")
	binary.BigEndian.PutUint64(extTooSmall[8:16], 15)

	extOverflowInt64 := make([]byte, 16)
	binary.BigEndian.PutUint32(extOverflowInt64[0:4], 1)
	copy(extOverflowInt64[4:8], "mdat")
	binary.BigEndian.PutUint64(extOverflowInt64[8:16], uint64(math.MaxInt64)+1)

	sizeOutOfBounds := []byte{0, 0, 0, 64, 'm', 'o', 'o', 'v'}
	return []errorCase{
		{name: "shorter_than_box_header", data: []byte{0, 0, 0, 8, 'm', 'o', 'o'}, size: 7},
		{name: "trailing_bytes_top_level", data: append(append([]byte(nil), validMoov...), 1, 2, 3), size: int64(len(validMoov) + 3)},
		{name: "box_size_less_than_8", data: []byte{0, 0, 0, 7, 'f', 'r', 'e', 'e'}, size: 8},
		{name: "box_size_exceeds_file", data: sizeOutOfBounds, size: 8},
		{name: "extended_header_truncated", data: []byte{0, 0, 0, 1, 'f', 'r', 'e', 'e', 0, 0, 0, 0}, size: 12},
		{name: "extended_size_less_than_16", data: extTooSmall, size: 16},
		{name: "extended_size_int64_overflow", data: extOverflowInt64, size: 16},
		{name: "child_box_exceeds_moov", data: makeBox(boxSpec{boxType: boxTypeMoov, payload: sizeOutOfBounds})},
		{
			name: "trailing_bytes_inside_moov",
			data: makeBox(boxSpec{boxType: boxTypeMoov, payload: append(
				makeBox(boxSpec{boxType: boxTypeMvhd, payload: makeMvhdPayloadV0(1000, 1000)}), 0xaa, 0xbb,
			)}),
		},
		{name: "truncated_uuid_box", data: makeBox(boxSpec{boxType: boxTypeUUID})[:16]},
		mvhdErrorCase("truncated_mvhd_header", []byte{0, 0, 0}, ErrMalformedBox),
		mvhdErrorCase("truncated_mvhd_v0", make([]byte, mvhdV0MinPayloadSize-1), ErrMalformedBox),
		mvhdErrorCase("truncated_mvhd_v1", append([]byte{1}, make([]byte, mvhdV1MinPayloadSize-2)...), ErrMalformedBox),
		{name: "declared_size_larger_than_backing_data", data: validMoov[:24], size: int64(len(validMoov))},
	}
}

func TestDurationStructuralBoundaryErrors(t *testing.T) {
	for _, tc := range boundaryErrorCases() {
		t.Run(tc.name, func(t *testing.T) {
			sz := tc.size
			if sz == 0 {
				sz = int64(len(tc.data))
			}
			if _, err := Duration(bytes.NewReader(tc.data), sz); !errors.Is(err, ErrMalformedBox) {
				t.Fatalf("Duration() error = %v, want %v", err, ErrMalformedBox)
			}
		})
	}
}

func TestDurationBoxBudgetLimit(t *testing.T) {
	data := concatBoxes(
		makeBox(boxSpec{boxType: [4]byte{'f', 'r', 'e', 'e'}}),
		makeBox(boxSpec{boxType: [4]byte{'f', 'r', 'e', 'e'}}),
		makeBox(boxSpec{
			boxType: boxTypeMoov,
			payload: makeBox(boxSpec{boxType: boxTypeMvhd, payload: makeMvhdPayloadV0(1000, 1000)}),
		}),
	)
	w := boxWalker{r: bytes.NewReader(data), budget: 2}
	_, _, err := w.findSingleBox(0, int64(len(data)), boxTypeMoov, ErrMissingMoov, ErrDuplicateMoov)
	if !errors.Is(err, ErrMalformedBox) {
		t.Fatalf("findSingleBox() error = %v, want %v", err, ErrMalformedBox)
	}
}

func TestDurationReaderContractAndRealFile(t *testing.T) {
	data := concatBoxes(
		makeBox(boxSpec{boxType: [4]byte{'f', 't', 'y', 'p'}, payload: []byte("isom\x00\x00\x02\x00isom")}),
		makeBox(boxSpec{boxType: [4]byte{'m', 'd', 'a', 't'}, payload: make([]byte, 512)}),
		makeBox(boxSpec{
			boxType: boxTypeMoov,
			payload: makeBox(boxSpec{boxType: boxTypeMvhd, payload: makeMvhdPayloadV1(1_000_000_000, math.MaxInt64)}),
		}),
	)

	got, err := Duration(eofAtEndReaderAt{data: data}, int64(len(data)))
	if err != nil || got != time.Duration(math.MaxInt64) {
		t.Fatalf("Duration(eofAtEndReaderAt) = (%v, %v), want (%v, nil)", got, err, time.Duration(math.MaxInt64))
	}

	ioErr := errors.New("disk read failure")
	if _, err := Duration(failingReaderAt{err: ioErr}, 128); !errors.Is(err, ioErr) {
		t.Fatalf("Duration(failingReaderAt) error = %v, want %v", err, ioErr)
	}

	path := filepath.Join(t.TempDir(), "recording.mp4")
	if err := os.WriteFile(path, data, 0o600); err != nil {
		t.Fatalf("WriteFile() error = %v", err)
	}
	f, err := os.Open(path)
	if err != nil {
		t.Fatalf("Open() error = %v", err)
	}
	defer func() { _ = f.Close() }()

	info, err := f.Stat()
	if err != nil {
		t.Fatalf("Stat() error = %v", err)
	}
	got, err = Duration(f, info.Size())
	if err != nil || got != time.Duration(math.MaxInt64) {
		t.Fatalf("Duration(os.File) = (%v, %v), want (%v, nil)", got, err, time.Duration(math.MaxInt64))
	}
}
